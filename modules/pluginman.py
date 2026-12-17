from collections import deque
import json
import math
import os
import re
import subprocess
import time
from PyQt6.QtCore import (
    QEasingCurve, QEvent, QObject, QParallelAnimationGroup, QPoint,
    QPropertyAnimation, QRect, QRectF, QSize, QTime, QTimer, Qt
)
from PyQt6.QtGui import QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QButtonGroup, QComboBox, QFileDialog, QFrame, QHBoxLayout,
    QLabel, QLayout, QLineEdit, QProgressBar, QPushButton, QScrollArea, QSizePolicy,
    QStackedWidget, QTextBrowser, QVBoxLayout, QWidget
)
from modules.initiator import BASE_DIR, PLUGINS_DIR
from modules.dependencyman import (
    core_deps, get_installed_distributions, is_system_package,
    normalize_name, resolve_transitive_dependencies
)
from modules.hotkeyman import format_display_hotkey
from modules.logman import perf_now, perf_log
from modules.macosnative import apply_liquid_glass
from modules.repositoryman import ImageCache, ImageDownloadWorker, RepositoryManager
from modules.securityman import SafeArchiveExtractor, SecurityValidator, SemVer
from modules.thememan import get_is_dark_mode, get_manager_extra_styles, get_theme
from modules.windowman import OverlayWindow


def _lowercase_markdown(md_text):
    if not md_text:
        return ""
    parts = re.split(r"(https?://[^\s\)]+)", md_text)
    for i in range(0, len(parts), 2):
        parts[i] = parts[i].lower()
    return "".join(parts)


def _repolish_widget(widget):
    if widget is None:
        return
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


def _apply_version_badge(badge, local_ver, update_item=None):
    if update_item:
        badge.setText(f"v{local_ver} -> v{update_item.get('version')} [update available]".lower())
        badge.setProperty("hasUpdate", True)
    else:
        badge.setText(f"v{local_ver}".lower())
        badge.setProperty("hasUpdate", False)
    badge.show()
    _repolish_widget(badge)


def _normalize_title_token(text):
    cleaned = re.sub(r"\bv?\d+(?:\.\d+)*\b", "", text.lower())
    return re.sub(r"[\s_\-]+", "", cleaned)


def _strip_redundant_readme_title(readme_text, plugin_name, item_id=""):
    if not readme_text:
        return ""
    lines = readme_text.splitlines()
    idx = 0
    while idx < len(lines) and not lines[idx].strip():
        idx += 1
    if idx < len(lines):
        first = lines[idx].strip()
        heading_match = re.match(r"^#{1,2}\s+(.+)$", first)
        if heading_match:
            head_tok = _normalize_title_token(heading_match.group(1))
            candidates = {
                _normalize_title_token(plugin_name or ""),
                _normalize_title_token(item_id or ""),
            }
            candidates.discard("")
            if head_tok and head_tok in candidates:
                rest = "\n".join(lines[idx + 1:]).lstrip("\n")
                if rest.strip():
                    return rest
    return readme_text


def _sync_text_browser_height(browser, width):
    avail_w = max(240, int(width))
    doc = browser.document()
    doc.setTextWidth(avail_w)
    doc_h = int(math.ceil(doc.size().height())) + 6
    browser.setFixedHeight(max(24, doc_h))


def _sync_flow_container_height(container, flow_layout, width):
    if flow_layout.count() == 0:
        container.setFixedHeight(0)
        return
    h = flow_layout.heightForWidth(max(200, int(width)))
    container.setFixedHeight(max(1, h))
    container.updateGeometry()


class FlowLayout(QLayout):
    def __init__(self, parent=None, margin=0, spacing=8):
        super().__init__(parent)
        self._items = []
        self._spacing = spacing
        self.setContentsMargins(margin, margin, margin, margin)

    def __del__(self):
        item = self.takeAt(0)
        while item is not None:
            item = self.takeAt(0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        size += QSize(m.left() + m.right(), m.top() + m.bottom())
        return size

    def _do_layout(self, rect, test_only):
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = eff.x()
        y = eff.y()
        line_h = 0
        space = self._spacing
        for item in self._items:
            sz = item.sizeHint()
            next_x = x + sz.width() + space
            if next_x - space > eff.right() + 1 and line_h > 0:
                x = eff.x()
                y = y + line_h + space
                next_x = x + sz.width() + space
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), sz))
            x = next_x
            line_h = max(line_h, sz.height())
        return y + line_h - rect.y() + m.bottom()


class ScreenshotThumb(QLabel):
    def __init__(self, image_source, max_h=95, parent=None):
        super().__init__(parent)
        self._image_source = image_source
        self.setObjectName("ScreenshotThumb")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("click to open in preview")
        self.loaded = self.load_preview(max_h)

    def load_preview(self, max_h):
        pix = ImageCache.get_instance().get_pixmap(self._image_source, max_h=max_h * 2)
        if pix and not pix.isNull():
            pw = pix.width()
            ph = pix.height()
            rounded = QPixmap(pw, ph)
            rounded.fill(Qt.GlobalColor.transparent)
            painter = QPainter(rounded)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            path = QPainterPath()
            path.addRoundedRect(QRectF(0, 0, pw, ph), 14.0, 14.0)
            painter.setClipPath(path)
            painter.drawPixmap(0, 0, pix)
            painter.end()
            rounded.setDevicePixelRatio(2.0)
            self.setPixmap(rounded)
            self.setFixedSize(
                int(math.ceil(pw / 2.0)) + 2,
                int(math.ceil(ph / 2.0)) + 2,
            )
            return True
        return False

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            local_path = ImageCache.get_instance().get_local_path(self._image_source)
            if local_path and os.path.isfile(local_path):
                subprocess.Popen(["open", local_path])
        super().mousePressEvent(event)


class DetailsStackedWidget(QStackedWidget):
    def sizeHint(self):
        cur = self.currentWidget()
        if cur is not None:
            return cur.sizeHint()
        return super().sizeHint()

    def minimumSizeHint(self):
        cur = self.currentWidget()
        if cur is not None:
            return cur.minimumSizeHint()
        return super().minimumSizeHint()


class PluginCard(QPushButton):
    def __init__(self, name, is_active=False, has_update=False):
        display_name = name.lower()
        if has_update:
            display_name = f"{display_name} •"
        super().__init__(display_name)
        self.raw_name = name
        self.has_update = has_update
        self.setObjectName("PluginTabBtn")
        self.setCheckable(True)
        self.setChecked(is_active)
        self.setCursor(Qt.CursorShape.PointingHandCursor)


class RepoPluginCardWidget(QFrame):
    def __init__(self, item_id, item_data, manager, parent=None):
        super().__init__(parent)
        self.item_id = item_id
        self.item_data = item_data
        self.manager = manager
        self.setObjectName("RepoPluginCard")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(10)
        top_row.setAlignment(Qt.AlignmentFlag.AlignTop)

        installed_ver = item_data.get("current_version")
        is_installed = (installed_ver is not None)
        remote_ver = item_data.get("version", "1.0.0")
        has_update = item_data.get("update_available", False)

        is_dark = get_is_dark_mode()
        title_fg = "#ffffff" if is_dark else "#000000"
        muted_fg = "rgba(255, 255, 255, 130)" if is_dark else "rgba(0, 0, 0, 145)"
        dim_fg = "rgba(255, 255, 255, 95)" if is_dark else "rgba(0, 0, 0, 115)"
        disabled_border = "rgba(255, 255, 255, 25)" if is_dark else "rgba(0, 0, 0, 25)"
        update_fg = "#729fcf" if is_dark else "#204a87"

        status_dot = QLabel("●" if is_installed else "○")
        if is_installed:
            status_dot.setStyleSheet("color: #73d216; font-size: 14px;" if is_dark else "color: #4e9a06; font-size: 14px;")
        else:
            status_dot.setStyleSheet(f"color: {dim_fg}; font-size: 14px;")
        top_row.addWidget(status_dot)

        title_layout = QVBoxLayout()
        title_layout.setSpacing(3)

        name_row = QHBoxLayout()
        name_row.setSpacing(8)

        name_lbl = QLabel(item_data.get("name", item_id).lower())
        name_lbl.setStyleSheet(f"color: {title_fg}; font-family: 'Menlo'; font-size: 13px; font-weight: bold;")
        name_row.addWidget(name_lbl)

        ver_lbl = QLabel(f"v{remote_ver}")
        ver_lbl.setStyleSheet(f"color: {muted_fg}; font-family: 'Menlo'; font-size: 11px;")
        name_row.addWidget(ver_lbl)

        if is_installed:
            if has_update:
                status_text = f"[installed: v{installed_ver} -> v{remote_ver}]"
                st_color = update_fg
            else:
                status_text = f"[installed: v{installed_ver}]"
                st_color = muted_fg
        else:
            status_text = "[not installed]"
            st_color = dim_fg

        status_lbl = QLabel(status_text)
        status_lbl.setStyleSheet(f"color: {st_color}; font-family: 'Menlo'; font-size: 11px;")
        name_row.addWidget(status_lbl)
        name_row.addStretch()

        title_layout.addLayout(name_row)

        self.desc_lbl = QLabel(str(item_data.get("description", "no description")).lower())
        self.desc_lbl.setStyleSheet(f"color: {muted_fg}; font-family: 'Menlo'; font-size: 11px;")
        self.desc_lbl.setWordWrap(True)
        self.desc_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        title_layout.addWidget(self.desc_lbl)

        top_row.addLayout(title_layout, stretch=1)

        self.info_btn = QPushButton("info")
        self.info_btn.setObjectName("ActionBtn")
        self.info_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.info_btn.clicked.connect(self.toggle_expanded)
        top_row.addWidget(self.info_btn)

        self.action_btn = QPushButton()
        self.action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        if not is_installed:
            self.action_btn.setText("install")
            self.action_btn.setObjectName("InstallBtn")
            self.action_btn.clicked.connect(lambda: self.manager.handle_install_or_update_plugin(self.item_data, self.action_btn, is_install=True))
        elif has_update:
            self.action_btn.setText("update")
            self.action_btn.setObjectName("UpdateBtn")
            self.action_btn.clicked.connect(lambda: self.manager.handle_install_or_update_plugin(self.item_data, self.action_btn, is_install=False))
        else:
            self.action_btn.setText("installed")
            self.action_btn.setObjectName("ActionBtn")
            self.action_btn.setEnabled(False)
            self.action_btn.setStyleSheet(f"color: {dim_fg}; border-color: {disabled_border};")

        top_row.addWidget(self.action_btn)
        layout.addLayout(top_row)

        self.expanded_box = QWidget()
        self.expanded_layout = QVBoxLayout(self.expanded_box)
        self.expanded_layout.setContentsMargins(36, 4, 0, 4)
        self.expanded_layout.setSpacing(6)
        self._expanded_built = False

        self.expanded_box.hide()
        layout.addWidget(self.expanded_box)
        self._sync_header_geometry()

    def _sync_header_geometry(self):
        desc_w = self.desc_lbl.width() if self.desc_lbl.width() >= 200 else 440
        h = self.desc_lbl.heightForWidth(desc_w)
        if h > 0:
            self.desc_lbl.setMinimumHeight(h)

    def _card_content_width(self):
        base_w = self.width() if self.width() >= 200 else 700
        return max(480, base_w - 60)

    def _sync_expanded_geometry(self):
        if not self._expanded_built:
            return
        w = self._card_content_width()
        if hasattr(self, "readme_browser"):
            _sync_text_browser_height(self.readme_browser, w)
        if hasattr(self, "screenshots_container") and hasattr(self, "screenshots_layout"):
            _sync_flow_container_height(self.screenshots_container, self.screenshots_layout, w)
            if self.screenshots_layout.count() > 0:
                self.screenshots_container.show()
            else:
                self.screenshots_container.hide()
        self.expanded_box.updateGeometry()
        self.updateGeometry()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_header_geometry()
        if self._expanded_built and self.expanded_box.isVisible():
            self._sync_expanded_geometry()

    def _build_expanded_content(self):
        if self._expanded_built:
            return
        self._expanded_built = True

        self.readme_browser = QTextBrowser()
        self.readme_browser.setObjectName("PluginReadme")
        self.readme_browser.setOpenExternalLinks(True)
        self.readme_browser.setFrameShape(QFrame.Shape.NoFrame)
        self.readme_browser.setStyleSheet("background: transparent; border: none;")
        self.readme_browser.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.readme_browser.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.readme_browser.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.readme_browser.document().setDocumentMargin(2)

        raw_readme = self.item_data.get("readme")
        if raw_readme:
            clean_md = _strip_redundant_readme_title(
                raw_readme,
                self.item_data.get("name", self.item_id),
                self.item_id,
            )
            self.readme_browser.setMarkdown(_lowercase_markdown(clean_md))
        else:
            desc_low = str(self.item_data.get("description", "no description")).lower()
            self.readme_browser.setMarkdown(f"**description:**\n\n{desc_low}")
        self.expanded_layout.addWidget(self.readme_browser)

        screenshots = self.item_data.get("screenshots", [])
        if screenshots:
            self.screenshots_container = QWidget()
            self.screenshots_scroll = self.screenshots_container
            self.screenshots_layout = FlowLayout(self.screenshots_container, margin=0, spacing=6)
            self.expanded_layout.addWidget(self.screenshots_container)

            img_urls = []
            for s in screenshots:
                s_url = s
                if not s_url.startswith("http") and self.item_data.get("raw_root"):
                    s_url = f"{self.item_data['raw_root']}/{self.item_id}/{s_url}"
                thumb = ScreenshotThumb(s_url, max_h=90)
                if thumb.loaded:
                    self.screenshots_layout.addWidget(thumb)
                else:
                    thumb.deleteLater()
                    img_urls.append(s_url)
            if img_urls:
                self.scr_worker = ImageDownloadWorker(img_urls)

                def on_scr_img(u, p):
                    try:
                        thumb = ScreenshotThumb(u, max_h=90)
                        if thumb.loaded:
                            self.screenshots_layout.addWidget(thumb)
                            self._sync_expanded_geometry()
                        else:
                            thumb.deleteLater()
                    except RuntimeError:
                        pass

                self.scr_worker.image_loaded.connect(on_scr_img)
                self.scr_worker.finished.connect(self.scr_worker.deleteLater)
                self.scr_worker.start()

        self._sync_expanded_geometry()

    def toggle_expanded(self):
        if self.expanded_box.isVisible():
            self.expanded_box.hide()
            self.info_btn.setText("info")
        else:
            self._build_expanded_content()
            self.expanded_box.show()
            self._sync_expanded_geometry()
            self.info_btn.setText("hide")


class PluginManager(OverlayWindow):
    def __init__(self, ktools_instance):
        super().__init__(ktools_instance, width=780, height=520)
        self.auto_hide = True
        self._prevent_deactivate = False

        self.repo_mgr = getattr(ktools_instance, "repo_mgr", None)
        if self.repo_mgr is None:
            self.repo_mgr = RepositoryManager(ktools_instance)

        self.active_repo_name = "official"
        self.is_repo_editing = False

        self._repo_dirty = True
        self._deps_dirty = True
        self._updates_dirty = True
        self._hotkeys_dirty = True
        self._log_dirty = False
        self._current_detail_key = None
        self._last_theme_dark = None

        self._log_lines = deque(maxlen=100)
        self._log_flush_timer = QTimer(self)
        self._log_flush_timer.setSingleShot(True)
        self._log_flush_timer.timeout.connect(self._flush_logs)

        self._main_slide_token = 0
        self._main_slide_pending_old = None
        self._main_slide_pending_cb = None
        self._main_slide_group = QParallelAnimationGroup(self)
        self._main_anim_in = QPropertyAnimation(self, b"pos", self)
        self._main_anim_out = QPropertyAnimation(self, b"pos", self)
        for a in (self._main_anim_in, self._main_anim_out):
            a.setDuration(250)
            a.setEasingCurve(QEasingCurve.Type.OutQuart)
            self._main_slide_group.addAnimation(a)
        self._main_slide_group.finished.connect(self._on_main_slide_finished)

        self._details_slide_token = 0
        self._details_slide_pending_old = None
        self._details_slide_group = QParallelAnimationGroup(self)
        self._details_anim_in = QPropertyAnimation(self, b"pos", self)
        self._details_anim_out = QPropertyAnimation(self, b"pos", self)
        for a in (self._details_anim_in, self._details_anim_out):
            a.setDuration(250)
            a.setEasingCurve(QEasingCurve.Type.OutQuart)
            self._details_slide_group.addAnimation(a)
        self._details_slide_group.finished.connect(self._on_details_slide_finished)

        self._settings_slide_token = 0
        self._settings_slide_pending_old = None
        self._settings_slide_pending_cb = None
        self._settings_slide_group = QParallelAnimationGroup(self)
        self._settings_anim_in = QPropertyAnimation(self, b"pos", self)
        self._settings_anim_out = QPropertyAnimation(self, b"pos", self)
        for a in (self._settings_anim_in, self._settings_anim_out):
            a.setDuration(250)
            a.setEasingCurve(QEasingCurve.Type.OutQuart)
            self._settings_slide_group.addAnimation(a)
        self._settings_slide_group.finished.connect(self._on_settings_slide_finished)

        self.root = QWidget()
        self.root.setObjectName("MainContainer")

        self.outer_vbox = QVBoxLayout(self.root)
        self.outer_vbox.setContentsMargins(10, 10, 10, 15)

        self.content_area = QStackedWidget()

        self.plugins_page = QWidget()
        plugins_layout = QVBoxLayout(self.plugins_page)
        plugins_layout.setContentsMargins(0, 0, 0, 0)
        plugins_layout.setSpacing(10)

        self.core_update_banner = QFrame()
        self.core_update_banner.setObjectName("CoreUpdateBanner")
        core_banner_layout = QHBoxLayout(self.core_update_banner)
        core_banner_layout.setContentsMargins(14, 8, 12, 8)
        core_banner_layout.setSpacing(10)

        self.core_update_label = QLabel("ktools update available")
        self.core_update_label.setObjectName("CoreUpdateLabel")
        core_banner_layout.addWidget(self.core_update_label)
        core_banner_layout.addStretch()

        self.core_update_btn = QPushButton("update ktools")
        self.core_update_btn.setObjectName("CoreUpdateBtn")
        self.core_update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.core_update_btn.clicked.connect(self.handle_update_ktools_core)
        core_banner_layout.addWidget(self.core_update_btn)

        self.core_update_banner.hide()
        plugins_layout.addWidget(self.core_update_banner)

        self.plugin_nav_scroll = QScrollArea()
        self.plugin_nav_scroll.setFixedHeight(45)
        self.plugin_nav_scroll.setWidgetResizable(True)
        self.plugin_nav_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.plugin_nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.plugin_nav_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.plugin_nav_scroll.setStyleSheet("background: transparent;")
        self.plugin_nav_scroll.wheelEvent = self.plugin_nav_wheel_event

        self.plugin_nav_container = QWidget()
        self.plugin_list_layout = QHBoxLayout(self.plugin_nav_container)
        self.plugin_list_layout.setContentsMargins(10, 0, 10, 0)
        self.plugin_list_layout.setSpacing(5)
        self.plugin_list_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.plugin_nav_scroll.setWidget(self.plugin_nav_container)

        self.plugin_details_scroll = QScrollArea()
        self.plugin_details_scroll.setWidgetResizable(True)
        self.plugin_details_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.plugin_details_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.plugin_details_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.plugin_details_scroll.setStyleSheet("background: transparent;")

        self.plugin_details_stack = DetailsStackedWidget()
        self.info_views = []

        for _ in range(2):
            view = QWidget()
            view.setObjectName("PluginDetailsWidget")
            info_layout = QVBoxLayout(view)
            info_layout.setContentsMargins(10, 0, 15, 10)
            info_layout.setSpacing(10)
            info_layout.setAlignment(Qt.AlignmentFlag.AlignTop)

            header_row = QHBoxLayout()
            header_row.setSpacing(12)
            header_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)

            title_box = QVBoxLayout()
            title_box.setSpacing(2)
            title = QLabel("select a plugin")
            title.setObjectName("PluginTitle")
            title_box.addWidget(title)

            version_badge = QLabel("")
            version_badge.setObjectName("VersionBadge")
            title_box.addWidget(version_badge)

            header_row.addLayout(title_box)
            header_row.addStretch()

            update_btn = QPushButton("update")
            update_btn.setObjectName("UpdateActionBtn")
            update_btn.setProperty("compact", True)
            update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            update_btn.hide()
            header_row.addWidget(update_btn)

            info_layout.addLayout(header_row)

            readme_browser = QTextBrowser()
            readme_browser.setObjectName("PluginReadme")
            readme_browser.setOpenExternalLinks(True)
            readme_browser.setFrameShape(QFrame.Shape.NoFrame)
            readme_browser.setStyleSheet("background: transparent; border: none;")
            readme_browser.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            readme_browser.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            readme_browser.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            readme_browser.document().setDocumentMargin(2)
            info_layout.addWidget(readme_browser)

            screenshots_box = QWidget()
            screenshots_box.setStyleSheet("background: transparent;")
            screenshots_layout = FlowLayout(screenshots_box, margin=0, spacing=8)
            screenshots_box.hide()
            info_layout.addWidget(screenshots_box)

            settings_box = QVBoxLayout()
            settings_box.setSpacing(8)
            settings_box.setAlignment(Qt.AlignmentFlag.AlignTop)
            info_layout.addLayout(settings_box)

            self.plugin_details_stack.addWidget(view)
            self.info_views.append({
                "view": view,
                "header_row": header_row,
                "title": title,
                "version_badge": version_badge,
                "update_btn": update_btn,
                "readme_browser": readme_browser,
                "screenshots_scroll": screenshots_box,
                "screenshots_layout": screenshots_layout,
                "settings_box": settings_box
            })

        self.plugin_details_scroll.setWidget(self.plugin_details_stack)

        plugins_layout.addWidget(self.plugin_nav_scroll)
        plugins_layout.addWidget(self.plugin_details_scroll)

        self.content_area.addWidget(self.plugins_page)

        self.repo_page = self.setup_repo_page()
        self.content_area.addWidget(self.repo_page)

        self.settings_page = self.setup_settings_page()
        self.content_area.addWidget(self.settings_page)

        self.log_view = QWidget()
        log_layout = QVBoxLayout(self.log_view)
        log_layout.setContentsMargins(10, 0, 0, 0)

        self.log_display = QLabel("")
        self.log_display.setObjectName("DetailsText")
        self.log_display.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.log_display.setWordWrap(True)

        self.log_scroll = QScrollArea()
        self.log_scroll.setWidgetResizable(True)
        self.log_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.log_scroll.setStyleSheet("background: transparent;")
        self.log_scroll.setWidget(self.log_display)

        log_layout.addWidget(self.log_scroll)
        self.content_area.addWidget(self.log_view)

        self.nav_btns = []
        for i, name in enumerate(["plugins manager", "repository manager", "ktools settings", "logs"]):
            btn = QPushButton(name)
            btn.setObjectName("BottomNavBtn")
            btn.setCheckable(True)
            btn.clicked.connect(lambda ch, idx=i: self.set_main_tab(idx))
            self.nav_btns.append(btn)

        self.main_nav_scroll = QScrollArea()
        self.main_nav_scroll.setFixedHeight(45)
        self.main_nav_scroll.setWidgetResizable(True)
        self.main_nav_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.main_nav_scroll.setStyleSheet("background: transparent;")
        self.main_nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.main_nav_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.main_nav_scroll.wheelEvent = self.main_nav_wheel_event

        self.main_nav_container = QWidget()
        self.main_nav_layout = QHBoxLayout(self.main_nav_container)
        self.main_nav_layout.setContentsMargins(6, 0, 6, 0)
        self.main_nav_layout.setSpacing(2)
        self.main_nav_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.main_nav_scroll.setWidget(self.main_nav_container)

        for btn in self.nav_btns:
            self.main_nav_layout.addWidget(btn)

        self.nav_hbox = QHBoxLayout()
        self.nav_hbox.setContentsMargins(0, 0, 0, 0)
        self.nav_hbox.setSpacing(6)
        self.nav_hbox.addWidget(self.main_nav_scroll, 1)

        self.update_all_btn = QPushButton("update all")
        self.update_all_btn.setObjectName("UpdateActionBtn")
        self.update_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_all_btn.clicked.connect(self.handle_update_all)
        self.update_all_btn.hide()

        self.reload_btn = QPushButton("reload plugins")
        self.reload_btn.setObjectName("ActionBtn")
        self.reload_btn.clicked.connect(lambda checked=False: self.ktools.reload_all())

        self.import_btn = QPushButton("import plugins")
        self.import_btn.setObjectName("ActionBtn")
        self.import_btn.clicked.connect(self.handle_import)

        self.nav_hbox.addWidget(self.update_all_btn)
        self.nav_hbox.addWidget(self.import_btn)
        self.nav_hbox.addWidget(self.reload_btn)

        self.progress_container = QWidget()
        self.progress_layout = QVBoxLayout(self.progress_container)
        self.progress_layout.setContentsMargins(10, 0, 10, 5)
        self.progress_layout.setSpacing(4)

        self.progress_status_label = QLabel("")
        self.progress_status_label.setObjectName("InstallStatusLabel")
        self.progress_bar = QProgressBar()
        self.progress_bar.setObjectName("InstallProgress")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setFixedHeight(4)

        self.progress_layout.addWidget(self.progress_status_label)
        self.progress_layout.addWidget(self.progress_bar)
        self.progress_container.hide()

        self.outer_vbox.addWidget(self.content_area)
        self.outer_vbox.addWidget(self.progress_container)
        self.outer_vbox.addLayout(self.nav_hbox)
        self.setCentralWidget(self.root)

        self.plugin_group = QButtonGroup(self)
        self.set_main_tab(0)
        self.update_theme()

        self.repo_mgr.updates_found.connect(self.on_updates_found)
        self.repo_mgr.check_finished.connect(self.on_check_finished)

    def show_install_progress(self, total):
        self.progress_bar.setRange(0, total)
        self.progress_bar.setValue(0)
        self.progress_status_label.setText("checking dependencies...")
        self.progress_container.show()
        if hasattr(self, "update_all_btn"):
            self.update_all_btn.setEnabled(False)
        self.import_btn.setEnabled(False)
        self.reload_btn.setEnabled(False)

    def update_install_progress(self, pkg_name, current, total):
        self.progress_bar.setValue(current - 1)
        self.progress_status_label.setText(f"installing {pkg_name} ({current}/{total})...")

    def hide_install_progress(self):
        self.progress_container.hide()
        if hasattr(self, "update_all_btn"):
            self.update_all_btn.setEnabled(len(self.repo_mgr.get_all_pending_updates()) > 0)
        self.import_btn.setEnabled(True)
        self.reload_btn.setEnabled(True)

    def show_download_progress(self, status_text="downloading..."):
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_status_label.setText(status_text)
        self.progress_container.show()
        if hasattr(self, "update_all_btn"):
            self.update_all_btn.setEnabled(False)
        self.import_btn.setEnabled(False)
        self.reload_btn.setEnabled(False)

    def update_download_progress(self, done_bytes, total_bytes, speed, status_text):
        if total_bytes > 0:
            percent = int((done_bytes / total_bytes) * 100)
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(percent)
        else:
            self.progress_bar.setRange(0, 0)
        self.progress_status_label.setText(status_text)

    def hide_download_progress(self):
        self.progress_container.hide()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        if hasattr(self, "update_all_btn"):
            self.update_all_btn.setEnabled(len(self.repo_mgr.get_all_pending_updates()) > 0)
        self.import_btn.setEnabled(True)
        self.reload_btn.setEnabled(True)

    def plugin_nav_wheel_event(self, event):
        delta = event.angleDelta()
        if abs(delta.x()) > abs(delta.y()):
            val = self.plugin_nav_scroll.horizontalScrollBar().value() - delta.x()
        else:
            val = self.plugin_nav_scroll.horizontalScrollBar().value() - delta.y()
        self.plugin_nav_scroll.horizontalScrollBar().setValue(val)

    def main_nav_wheel_event(self, event):
        delta = event.angleDelta()
        if abs(delta.x()) > abs(delta.y()):
            val = self.main_nav_scroll.horizontalScrollBar().value() - delta.x()
        else:
            val = self.main_nav_scroll.horizontalScrollBar().value() - delta.y()
        self.main_nav_scroll.horizontalScrollBar().setValue(val)

    def settings_nav_wheel_event(self, event):
        delta = event.angleDelta()
        if abs(delta.x()) > abs(delta.y()):
            val = self.settings_nav_scroll.horizontalScrollBar().value() - delta.x()
        else:
            val = self.settings_nav_scroll.horizontalScrollBar().value() - delta.y()
        self.settings_nav_scroll.horizontalScrollBar().setValue(val)

    def repo_nav_wheel_event(self, event):
        delta = event.angleDelta()
        if abs(delta.x()) > abs(delta.y()):
            val = self.repo_nav_scroll.horizontalScrollBar().value() - delta.x()
        else:
            val = self.repo_nav_scroll.horizontalScrollBar().value() - delta.y()
        self.repo_nav_scroll.horizontalScrollBar().setValue(val)

    def _on_main_slide_finished(self):
        old_w = self._main_slide_pending_old
        self._main_slide_pending_old = None
        if old_w is not None:
            old_w.hide()
            old_w.move(0, 0)
        cb = self._main_slide_pending_cb
        self._main_slide_pending_cb = None
        if callable(cb):
            cb()

    def _flush_main_tab_data(self, idx):
        if idx == 1 and self._repo_dirty:
            self.refresh_repo_plugins()
        elif idx == 2:
            if self._deps_dirty:
                self.refresh_deps_tab()
            if self._updates_dirty:
                self.refresh_updates_tab()
            if hasattr(self, "settings_stack") and self.settings_stack.currentIndex() == 1 and self._hotkeys_dirty:
                self.refresh_hotkeys_tab()
        elif idx == 3 and self._log_dirty:
            self._flush_logs()

    def set_main_tab(self, idx):
        t0 = perf_now()
        if hasattr(self, "stop_hotkey_recording"):
            self.stop_hotkey_recording()
        if idx < 0 or idx >= self.content_area.count():
            return

        old_idx = self.content_area.currentIndex()

        if old_idx != idx:
            direction = 1 if old_idx == -1 or idx > old_idx else -1

            if old_idx != -1:
                if self._main_slide_group.state() == QParallelAnimationGroup.State.Running:
                    self._main_slide_pending_cb = None
                    self._main_slide_group.stop()
                    self._on_main_slide_finished()

                self._flush_main_tab_data(idx)

                old_widget = self.content_area.widget(old_idx)
                new_widget = self.content_area.widget(idx)

                for i in range(self.content_area.count()):
                    if i != old_idx and i != idx:
                        w = self.content_area.widget(i)
                        w.hide()
                        w.move(0, 0)

                self.content_area.setCurrentIndex(idx)

                old_widget.setGeometry(self.content_area.rect())
                old_widget.show()
                old_widget.raise_()
                new_widget.raise_()

                start_x = direction * (self.content_area.width() or 780)
                self._main_slide_pending_old = old_widget
                self._main_slide_pending_cb = None

                self._main_anim_in.setTargetObject(new_widget)
                self._main_anim_in.setStartValue(QPoint(start_x, 0))
                self._main_anim_in.setEndValue(QPoint(0, 0))

                self._main_anim_out.setTargetObject(old_widget)
                self._main_anim_out.setStartValue(QPoint(0, 0))
                self._main_anim_out.setEndValue(QPoint(-start_x, 0))

                self._main_slide_group.start()
            else:
                self.content_area.setCurrentIndex(idx)
                self._flush_main_tab_data(idx)
        else:
            self._flush_main_tab_data(idx)

        for i, b in enumerate(self.nav_btns):
            b.setChecked(i == idx)
        perf_log(f"PluginManager.set_main_tab({idx})", t0, threshold_ms=8.0)

    def _clear_layout(self, layout):
        if not layout:
            return
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())

    def _reset_detail_view(self, target, show_empty=False):
        target["title"].setText("no plugins installed" if show_empty else "")
        target["version_badge"].setText("")
        target["version_badge"].hide()
        try:
            target["update_btn"].clicked.disconnect()
        except Exception:
            pass
        target["update_btn"].hide()
        if show_empty:
            target["readme_browser"].setMarkdown(
                "install plugins from **repository manager** or click **import plugins**."
            )
        else:
            target["readme_browser"].clear()
        self._clear_layout(target["screenshots_layout"])
        target["screenshots_scroll"].setFixedHeight(0)
        target["screenshots_scroll"].hide()
        self._clear_layout(target["settings_box"])

    def refresh_list(self):
        self._current_detail_key = None
        for b in list(self.plugin_group.buttons()):
            self.plugin_group.removeButton(b)
        self._clear_layout(self.plugin_list_layout)
        plugins = self.ktools.get_plugins_info()

        for i, data in enumerate(plugins):
            has_update = any(u.get("id") == data.get("id") for u in self.repo_mgr.available_updates)
            btn = PluginCard(data.get("name", "unknown"), is_active=(i == 0), has_update=has_update)
            self.plugin_group.addButton(btn)
            btn.clicked.connect(lambda checked, d=data, b=btn: self.show_plugin_details(d, b))
            self.plugin_list_layout.addWidget(btn)

        if plugins:
            first_btn = self.plugin_list_layout.itemAt(0).widget()
            self.show_plugin_details(plugins[0], first_btn)
        else:
            if self._details_slide_group.state() == QParallelAnimationGroup.State.Running:
                self._details_slide_group.stop()
            self._details_slide_pending_old = None
            self.current_plugin_data = None
            self.current_plugin_layout_idx = -1
            for i, view_info in enumerate(self.info_views):
                self._reset_detail_view(view_info, show_empty=(i == 0))
                view_info["view"].move(0, 0)
                view_info["view"].setVisible(i == 0)
            self.plugin_details_stack.setCurrentIndex(0)
            self._sync_active_details_geometry()
            self.plugin_details_scroll.verticalScrollBar().setValue(0)

    def _details_content_width(self):
        vp_w = self.plugin_details_scroll.viewport().width() if hasattr(self, "plugin_details_scroll") else 0
        if vp_w < 300:
            vp_w = 755
        return max(400, vp_w - 25)

    def _sync_view_heights(self, target):
        avail_w = self._details_content_width()
        _sync_text_browser_height(target["readme_browser"], avail_w)
        if target["screenshots_layout"].count() > 0:
            target["screenshots_scroll"].show()
            _sync_flow_container_height(target["screenshots_scroll"], target["screenshots_layout"], avail_w)
        else:
            target["screenshots_scroll"].setFixedHeight(0)
            target["screenshots_scroll"].hide()
        target["view"].updateGeometry()

    def _sync_active_details_geometry(self):
        if not hasattr(self, "info_views") or not hasattr(self, "plugin_details_stack"):
            return
        idx = self.plugin_details_stack.currentIndex()
        if 0 <= idx < len(self.info_views):
            for i, info in enumerate(self.info_views):
                v = info["view"]
                if i == idx:
                    v.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
                else:
                    v.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
            cur_info = self.info_views[idx]
            self._sync_view_heights(cur_info)
            vp_h = self.plugin_details_scroll.viewport().height()
            cur_h = cur_info["view"].sizeHint().height()
            target_h = max(vp_h, cur_h) if vp_h > 50 else cur_h
            self.plugin_details_stack.setFixedHeight(max(1, target_h))
            self.plugin_details_stack.updateGeometry()

    def _on_details_slide_finished(self):
        old_w = self._details_slide_pending_old
        self._details_slide_pending_old = None
        if old_w is not None:
            old_w.hide()
            old_w.move(0, 0)
        self._sync_active_details_geometry()

    def show_plugin_details(self, data, active_btn=None):
        t0 = perf_now()
        self.current_plugin_data = data
        plugin_id = data.get("id", "")
        local_ver = data.get("version", "1.0.0")
        update_item = next((u for u in self.repo_mgr.available_updates if u.get("id") == plugin_id), None)
        upd_ver = update_item.get("version") if update_item else None
        plugin_instance = self.ktools.plugins.get(plugin_id)
        has_cfg = bool(plugin_instance and hasattr(plugin_instance, "config_path") and os.path.exists(plugin_instance.config_path))
        detail_key = (plugin_id, local_ver, upd_ver, has_cfg, bool(plugin_instance))

        if detail_key == self._current_detail_key and self.content_area.currentIndex() == 0:
            if active_btn:
                for b in self.plugin_group.buttons():
                    b.setChecked(b == active_btn)
            return
        self._current_detail_key = detail_key

        if active_btn:
            self.plugin_nav_scroll.ensureWidgetVisible(active_btn, 50, 0)

            target_layout_idx = -1
            for i in range(self.plugin_list_layout.count()):
                item = self.plugin_list_layout.itemAt(i)
                if item and item.widget() == active_btn:
                    target_layout_idx = i
                    break

            current_layout_idx = getattr(self, "current_plugin_layout_idx", -1)

            if target_layout_idx != -1:
                direction = 1 if current_layout_idx == -1 or target_layout_idx > current_layout_idx else -1
                self.current_plugin_layout_idx = target_layout_idx
            else:
                direction = 1

            for b in self.plugin_group.buttons():
                b.setChecked(b == active_btn)
        else:
            direction = 1

        old_idx = self.plugin_details_stack.currentIndex()
        new_idx = 1 if old_idx == 0 else 0

        target = self.info_views[new_idx]
        target["title"].setText(data.get("name", "unknown").lower())

        _apply_version_badge(target["version_badge"], local_ver, update_item)
        if update_item:
            target["update_btn"].show()
            try:
                target["update_btn"].clicked.disconnect()
            except Exception:
                pass
            target["update_btn"].clicked.connect(lambda ch, item=update_item, btn=target["update_btn"]: self.handle_install_or_update_plugin(item, btn, is_install=False))
        else:
            try:
                target["update_btn"].clicked.disconnect()
            except Exception:
                pass
            target["update_btn"].hide()

        readme_text = data.get("readme")
        if readme_text:
            clean_md = _strip_redundant_readme_title(
                readme_text,
                data.get("name", ""),
                plugin_id,
            )
            target["readme_browser"].setMarkdown(_lowercase_markdown(clean_md))
        else:
            deps_str = ", ".join(data.get("deps", [])) if data.get("deps") else "none"
            fallback_md = (
                f"**author:** `{data.get('author', 'kriaiss')}`  \n"
                f"**version:** `{local_ver}`  \n"
                f"**dependencies:** `{deps_str}`  \n\n"
                f"{data.get('desc', 'no description')}"
            )
            target["readme_browser"].setMarkdown(_lowercase_markdown(fallback_md))

        self._clear_layout(target["screenshots_layout"])
        screenshots = data.get("screenshots", [])
        if screenshots:
            for s in screenshots:
                s_path = s if os.path.isabs(s) else os.path.join(data.get("dir", ""), s)
                thumb = ScreenshotThumb(s_path, max_h=95)
                if thumb.loaded:
                    target["screenshots_layout"].addWidget(thumb)
                else:
                    thumb.deleteLater()

        self._clear_layout(target["settings_box"])

        for setting_name in data.get("settings", []):
            s_btn = QPushButton(setting_name.lower())
            s_btn.setObjectName("ActionBtn")
            s_btn.setCursor(Qt.CursorShape.PointingHandCursor)

            if plugin_instance:
                s_btn.clicked.connect(lambda checked, s=setting_name, p=plugin_instance: self.handle_setting_click(p, s))
            target["settings_box"].addWidget(s_btn)

        if has_cfg:
            cfg_btn = QPushButton("open config.json")
            cfg_btn.setObjectName("ConfigActionBtn")
            cfg_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            cfg_btn.clicked.connect(lambda checked, p=plugin_instance.config_path: subprocess.Popen(["open", "-t", p]))
            target["settings_box"].addWidget(cfg_btn)

        del_btn = QPushButton("delete plugin")
        del_btn.setObjectName("DeleteActionBtn")
        del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        del_btn.clicked.connect(lambda: self.ktools.remove_plugin(data.get("id")))
        target["settings_box"].addWidget(del_btn)

        self._sync_view_heights(target)

        if old_idx != -1:
            if self._details_slide_group.state() == QParallelAnimationGroup.State.Running:
                self._details_slide_group.stop()
                self._on_details_slide_finished()

            old_widget = self.plugin_details_stack.widget(old_idx)
            new_widget = self.plugin_details_stack.widget(new_idx)

            for i in range(self.plugin_details_stack.count()):
                if i != old_idx and i != new_idx:
                    w = self.plugin_details_stack.widget(i)
                    w.hide()
                    w.move(0, 0)

            self.plugin_details_stack.setCurrentIndex(new_idx)
            self._sync_active_details_geometry()

            old_widget.setGeometry(self.plugin_details_stack.rect())
            old_widget.show()
            old_widget.raise_()
            new_widget.raise_()

            start_x = direction * (self.plugin_details_scroll.width() or 400)
            self._details_slide_pending_old = old_widget

            self._details_anim_in.setTargetObject(new_widget)
            self._details_anim_in.setStartValue(QPoint(start_x, 0))
            self._details_anim_in.setEndValue(QPoint(0, 0))

            self._details_anim_out.setTargetObject(old_widget)
            self._details_anim_out.setStartValue(QPoint(0, 0))
            self._details_anim_out.setEndValue(QPoint(-start_x, 0))

            self._details_slide_group.start()
        else:
            self.plugin_details_stack.setCurrentIndex(new_idx)
            self._sync_active_details_geometry()

        self.plugin_details_scroll.verticalScrollBar().setValue(0)
        if self.content_area.currentIndex() != 0:
            self.set_main_tab(0)
        perf_log(f"PluginManager.show_plugin_details({plugin_id})", t0, threshold_ms=8.0)

    def setup_repo_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(10, 0, 10, 0)
        top_bar.setSpacing(8)

        self.repo_nav_scroll = QScrollArea()
        self.repo_nav_scroll.setFixedHeight(40)
        self.repo_nav_scroll.setWidgetResizable(True)
        self.repo_nav_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.repo_nav_scroll.setStyleSheet("background: transparent;")
        self.repo_nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.repo_nav_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.repo_nav_scroll.wheelEvent = self.repo_nav_wheel_event

        self.repo_tabs_container = QWidget()
        self.repo_tabs_layout = QHBoxLayout(self.repo_tabs_container)
        self.repo_tabs_layout.setContentsMargins(0, 0, 0, 0)
        self.repo_tabs_layout.setSpacing(6)
        self.repo_tabs_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.repo_nav_scroll.setWidget(self.repo_tabs_container)

        top_bar.addWidget(self.repo_nav_scroll, stretch=1)

        self.repo_check_btn = QPushButton("check updates")
        self.repo_check_btn.setObjectName("ActionBtn")
        self.repo_check_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.repo_check_btn.clicked.connect(self.handle_repo_check_updates)
        top_bar.addWidget(self.repo_check_btn)

        self.repo_edit_btn = QPushButton("edit")
        self.repo_edit_btn.setObjectName("ActionBtn")
        self.repo_edit_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.repo_edit_btn.clicked.connect(self.toggle_repo_edit_mode)
        top_bar.addWidget(self.repo_edit_btn)

        layout.addLayout(top_bar)

        self.add_repo_panel = QFrame()
        self.add_repo_panel.setObjectName("AddRepoPanel")
        add_layout = QHBoxLayout(self.add_repo_panel)
        add_layout.setContentsMargins(10, 5, 10, 5)
        add_layout.setSpacing(8)

        self.repo_name_input = QLineEdit()
        self.repo_name_input.setObjectName("RepoInput")
        self.repo_name_input.setPlaceholderText("name (e.g. community)")

        self.repo_url_input = QLineEdit()
        self.repo_url_input.setObjectName("RepoInput")
        self.repo_url_input.setPlaceholderText("https://example.com/repo or http://192.168.x.x:8000")

        self.repo_submit_add_btn = QPushButton("add")
        self.repo_submit_add_btn.setObjectName("ActionBtn")
        self.repo_submit_add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.repo_submit_add_btn.clicked.connect(self.handle_submit_add_repo)

        self.repo_cancel_add_btn = QPushButton("cancel")
        self.repo_cancel_add_btn.setObjectName("ActionBtn")
        self.repo_cancel_add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.repo_cancel_add_btn.clicked.connect(lambda: self.add_repo_panel.hide())

        add_label = QLabel("new repo:")
        add_label.setObjectName("InstallStatusLabel")
        add_layout.addWidget(add_label)
        add_layout.addWidget(self.repo_name_input)
        add_layout.addWidget(self.repo_url_input, stretch=1)
        add_layout.addWidget(self.repo_submit_add_btn)
        add_layout.addWidget(self.repo_cancel_add_btn)
        self.add_repo_panel.hide()
        layout.addWidget(self.add_repo_panel)

        self.repo_plugins_scroll = QScrollArea()
        self.repo_plugins_scroll.setWidgetResizable(True)
        self.repo_plugins_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.repo_plugins_scroll.setStyleSheet("background: transparent;")

        self.repo_plugins_container = QWidget()
        self.repo_plugins_layout = QVBoxLayout(self.repo_plugins_container)
        self.repo_plugins_layout.setContentsMargins(10, 0, 15, 0)
        self.repo_plugins_layout.setSpacing(10)
        self.repo_plugins_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.repo_plugins_scroll.setWidget(self.repo_plugins_container)

        layout.addWidget(self.repo_plugins_scroll)

        self.refresh_repo_tabs()
        return page

    def toggle_repo_edit_mode(self):
        self.is_repo_editing = not self.is_repo_editing
        self.repo_edit_btn.setText("done" if self.is_repo_editing else "edit")
        if not self.is_repo_editing:
            self.add_repo_panel.hide()
        self.refresh_repo_tabs()

    def refresh_repo_tabs(self):
        self._clear_layout(self.repo_tabs_layout)
        repos = self.repo_mgr.get_repositories()

        for r in repos:
            name = r["name"]
            is_def = r.get("is_default", False)
            is_active = (name.lower() == self.active_repo_name.lower())

            tab_btn = QPushButton(f"{name} (default)" if is_def else name)
            tab_btn.setObjectName("PluginTabBtn")
            tab_btn.setCheckable(True)
            tab_btn.setChecked(is_active)
            tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            tab_btn.clicked.connect(lambda ch, n=name: self.set_active_repo(n))
            self.repo_tabs_layout.addWidget(tab_btn)

            if self.is_repo_editing and not is_def:
                del_btn = QPushButton("×")
                del_btn.setObjectName("RepoDelBtn")
                del_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                del_btn.clicked.connect(lambda ch, n=name: self.handle_remove_repo(n))
                self.repo_tabs_layout.addWidget(del_btn)

        if self.is_repo_editing:
            add_btn = QPushButton("+ add")
            add_btn.setObjectName("ActionBtn")
            add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            add_btn.clicked.connect(lambda: self.add_repo_panel.setVisible(not self.add_repo_panel.isVisible()))
            self.repo_tabs_layout.addWidget(add_btn)

    def set_active_repo(self, repo_name):
        self.active_repo_name = repo_name
        self._repo_dirty = True
        self.refresh_repo_tabs()
        self.refresh_repo_plugins()

    def refresh_repo_plugins(self):
        t0 = perf_now()
        self._repo_dirty = False
        if hasattr(self, "repo_mgr") and self.repo_mgr and hasattr(self.repo_mgr, "sync_installed_status"):
            self.repo_mgr.sync_installed_status()
        self._clear_layout(self.repo_plugins_layout)
        repo_data = self.repo_mgr.cached_repos_data.get(self.active_repo_name)
        if not repo_data or "items" not in repo_data:
            empty_lbl = QLabel(f"no items loaded for '{self.active_repo_name}'.\nclick 'check updates' to query the repository.")
            empty_lbl.setObjectName("DetailsText")
            empty_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.repo_plugins_layout.addWidget(empty_lbl)
            return

        items = repo_data.get("items", {})
        ordered_items = []
        if "ktools" in items:
            ordered_items.append(("ktools", items["ktools"]))
        for item_id, item_info in items.items():
            if item_id != "ktools":
                ordered_items.append((item_id, item_info))

        for item_id, item_info in ordered_items:
            card = RepoPluginCardWidget(item_id, item_info, self)
            self.repo_plugins_layout.addWidget(card)

        if not ordered_items:
            no_plugs = QLabel("no items found in this repository.")
            no_plugs.setObjectName("DetailsText")
            no_plugs.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.repo_plugins_layout.addWidget(no_plugs)
        perf_log("PluginManager.refresh_repo_plugins", t0, threshold_ms=8.0)

    def handle_submit_add_repo(self):
        name = self.repo_name_input.text().strip()
        url = self.repo_url_input.text().strip()
        if not name or not url:
            self.ktools.notify("please specify both name and url")
            return

        self.repo_submit_add_btn.setEnabled(False)
        self.show_download_progress("validating repository...")

        def on_done(success, err):
            self.repo_submit_add_btn.setEnabled(True)
            self.hide_download_progress()
            if success:
                self.ktools.notify(f"repository '{name}' added")
                self.repo_name_input.clear()
                self.repo_url_input.clear()
                self.add_repo_panel.hide()
                self.active_repo_name = name
                self._repo_dirty = True
                self._updates_dirty = True
                self.refresh_repo_tabs()
                self.refresh_repo_plugins()
                self.refresh_update_indicators()
                self.refresh_updates_tab()
            else:
                self.ktools.notify(f"invalid repository: {err}")

        try:
            self.repo_mgr.add_repository(name, url, on_done=on_done)
        except Exception as e:
            self.hide_download_progress()
            self.repo_submit_add_btn.setEnabled(True)
            self.ktools.notify(f"error: {e}")

    def handle_remove_repo(self, repo_name):
        self.repo_mgr.remove_repository(repo_name)
        self.ktools.notify(f"repository '{repo_name}' removed")
        self.active_repo_name = "official"
        self._repo_dirty = True
        self._updates_dirty = True
        self.refresh_repo_tabs()
        self.refresh_repo_plugins()
        self.refresh_update_indicators()
        self.refresh_updates_tab()

    def handle_repo_check_updates(self):
        self.repo_check_btn.setEnabled(False)
        self.repo_check_btn.setText("checking...")
        self.show_download_progress("checking repositories for updates...")

        def on_complete(updates, err):
            self.repo_check_btn.setEnabled(True)
            self.repo_check_btn.setText("check updates")
            self.hide_download_progress()
            self._repo_dirty = True
            self._updates_dirty = True
            self.refresh_repo_plugins()
            self.refresh_update_indicators()
            self.refresh_updates_tab()
            if updates:
                self.ktools.notify(f"{len(updates)} updates available")
            elif err:
                self.ktools.notify(f"check updates failed: {err}")
            else:
                self.ktools.notify("all plugins up to date")

        self.repo_mgr.check_all_repositories(notify_if_found=False, on_complete=on_complete)

    def handle_install_or_update_plugin(self, item_data, action_btn=None, is_install=False):
        plugin_id = item_data.get("id", "plugin")
        ok, compat_err = self.repo_mgr.check_item_compatibility(item_data)
        if not ok:
            print(f"ktools: blocked {'install' if is_install else 'update'} of {plugin_id}: {compat_err} (installed: v{self.repo_mgr.get_core_version()})")
            self.ktools.notify(compat_err)
            return

        if action_btn:
            action_btn.setEnabled(False)
            action_btn.setText("downloading...")

        self.show_download_progress(f"downloading {plugin_id}...")

        def on_progress(idx, total, item_id, done, total_bytes, speed, status, *args):
            self.update_download_progress(done, total_bytes, speed, status)

        def on_done(results):
            self.hide_download_progress()
            success = any(r.get("success") for r in results)
            if success:
                msg = f"{plugin_id} installed successfully" if is_install else f"{plugin_id} updated successfully"
                self.ktools.notify(msg)
                self._repo_dirty = True
                self._updates_dirty = True
                self._deps_dirty = True
                self._hotkeys_dirty = True
                self.refresh_list()
                self.refresh_repo_plugins()
                self.refresh_update_indicators()
                self.refresh_updates_tab()
            else:
                first_res = results[0] if results else {}
                err = first_res.get("error", "unknown error")
                if first_res.get("error_code") == "ktools_too_old":
                    self.ktools.notify(err)
                    if action_btn:
                        action_btn.setEnabled(True)
                        action_btn.setText("install" if is_install else "update")
                else:
                    action_verb = "install" if is_install else "update"
                    self.ktools.notify(f"failed to {action_verb} {plugin_id}: {err}")
                    if action_btn:
                        action_btn.setEnabled(True)
                        action_btn.setText("retry")

        self.repo_mgr.update_plugin(item_data, on_progress=on_progress, on_done=on_done)

    def handle_update_all(self):
        queue = self.repo_mgr.get_all_pending_updates()
        if not queue:
            return
        has_core_queued = any(u.get("id") == "ktools" for u in queue)
        if not has_core_queued:
            compat_checks = [self.repo_mgr.check_item_compatibility(u) for u in queue]
            if all(not ok for ok, _ in compat_checks):
                first_err = next(msg for ok, msg in compat_checks if not ok)
                print(f"ktools: blocked update all: {first_err} (installed: v{self.repo_mgr.get_core_version()})")
                self.ktools.notify(first_err)
                return

        if has_core_queued and hasattr(self, "core_update_btn"):
            self.core_update_btn.setEnabled(False)
            self.core_update_btn.setText("downloading...")
        self.show_download_progress("starting batch update...")

        def on_progress(idx, total, item_id, done, total_bytes, speed, status, *args):
            prefix = f"updating ({idx}/{total}): "
            self.update_download_progress(done, total_bytes, speed, prefix + status)

        def on_done(results):
            self.hide_download_progress()
            success_count = sum(1 for r in results if r.get("success"))
            core_ok = any(r.get("id") == "ktools" and r.get("success") for r in results)
            too_old = [r for r in results if not r.get("success") and r.get("error_code") == "ktools_too_old"]
            if too_old and success_count == 0:
                self.ktools.notify(too_old[0].get("error", "your ktools is too old"))
                if has_core_queued and hasattr(self, "core_update_btn"):
                    self.core_update_btn.setEnabled(True)
                    self.core_update_btn.setText("update ktools")
            elif core_ok:
                self.ktools.notify(f"updated {success_count}/{len(results)} items, restarting...")
                if too_old:
                    self.ktools.notify(too_old[0]["error"])
            else:
                self.ktools.notify(f"updated {success_count}/{len(results)} items")
                if too_old:
                    self.ktools.notify(too_old[0]["error"])
                if has_core_queued and hasattr(self, "core_update_btn"):
                    self.core_update_btn.setEnabled(True)
                    self.core_update_btn.setText("update ktools")
            self._repo_dirty = True
            self._updates_dirty = True
            self._deps_dirty = True
            self._hotkeys_dirty = True
            self.refresh_list()
            self.refresh_repo_plugins()
            self.refresh_update_indicators()
            self.refresh_updates_tab()

        self.repo_mgr.update_all(on_progress=on_progress, on_done=on_done)

    def handle_update_ktools_core(self):
        if not self.repo_mgr.core_update:
            return
        self.core_update_btn.setEnabled(False)
        self.core_update_btn.setText("downloading...")
        self.show_download_progress("downloading ktools core update...")

        def on_progress(idx, total, item_id, done, total_bytes, speed, status, *args):
            self.update_download_progress(done, total_bytes, speed, status)

        def on_done(results):
            self.hide_download_progress()
            success = any(r.get("success") for r in results)
            if success:
                self.ktools.notify("ktools updated, restarting...")
                self._repo_dirty = True
                self._updates_dirty = True
                self.refresh_update_indicators()
                self.refresh_updates_tab()
            else:
                err = results[0].get("error") if results else "failed"
                self.ktools.notify(f"core update failed: {err}")
                self.core_update_btn.setEnabled(True)
                self.core_update_btn.setText("update ktools")

        self.repo_mgr.update_plugin(self.repo_mgr.core_update, on_progress=on_progress, on_done=on_done)

    def refresh_update_indicators(self):
        if hasattr(self, "repo_mgr") and self.repo_mgr and hasattr(self.repo_mgr, "sync_installed_status"):
            self.repo_mgr.sync_installed_status()
        if self.repo_mgr.core_update:
            cur_ver = self.repo_mgr.get_core_version()
            new_ver = self.repo_mgr.core_update.get("version", "unknown")
            self.core_update_label.setText(f"ktools update available: v{cur_ver} -> v{new_ver}")
            self.core_update_banner.show()
        else:
            self.core_update_banner.hide()

        up_count = len(self.repo_mgr.get_all_pending_updates())
        if up_count > 0:
            self.update_all_btn.setText(f"update all ({up_count})")
            self.update_all_btn.show()
            self.update_all_btn.setEnabled(True)
        else:
            self.update_all_btn.hide()

        plugins = self.ktools.get_plugins_info()
        for i in range(self.plugin_list_layout.count()):
            item = self.plugin_list_layout.itemAt(i)
            if item and item.widget() and i < len(plugins):
                btn = item.widget()
                p_id = plugins[i].get("id")
                has_up = any(u.get("id") == p_id for u in self.repo_mgr.available_updates)
                raw_n = plugins[i].get("name", "unknown").lower()
                btn.setText(f"{raw_n} •" if has_up else raw_n)

        if hasattr(self, "current_plugin_data") and self.current_plugin_data and hasattr(self, "plugin_details_stack"):
            cur_idx = self.plugin_details_stack.currentIndex()
            if hasattr(self, "info_views") and cur_idx < len(self.info_views):
                target = self.info_views[cur_idx]
                p_id = self.current_plugin_data.get("id", "")
                local_ver = self.current_plugin_data.get("version", "1.0.0")
                update_item = next((u for u in self.repo_mgr.available_updates if u.get("id") == p_id), None)
                _apply_version_badge(target["version_badge"], local_ver, update_item)
                if update_item:
                    target["update_btn"].show()
                    try:
                        target["update_btn"].clicked.disconnect()
                    except Exception:
                        pass
                    target["update_btn"].clicked.connect(lambda ch, item=update_item, btn=target["update_btn"]: self.handle_install_or_update_plugin(item, btn, is_install=False))
                else:
                    try:
                        target["update_btn"].clicked.disconnect()
                    except Exception:
                        pass
                    target["update_btn"].hide()

    def on_updates_found(self, updates):
        self._repo_dirty = True
        self._updates_dirty = True
        self.refresh_update_indicators()
        if self.isVisible():
            if self.content_area.currentIndex() == 1:
                self.refresh_repo_plugins()
            elif self.content_area.currentIndex() == 2:
                self.refresh_updates_tab()

    def on_check_finished(self, updates, err):
        self._repo_dirty = True
        self._updates_dirty = True
        self.refresh_update_indicators()
        if self.isVisible():
            if self.content_area.currentIndex() == 1:
                self.refresh_repo_plugins()
            elif self.content_area.currentIndex() == 2:
                self.refresh_updates_tab()

    def setup_settings_page(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(15)

        self.settings_nav_scroll = QScrollArea()
        self.settings_nav_scroll.setFixedHeight(45)
        self.settings_nav_scroll.setWidgetResizable(True)
        self.settings_nav_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.settings_nav_scroll.setStyleSheet("background: transparent;")
        self.settings_nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.settings_nav_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.settings_nav_scroll.wheelEvent = self.settings_nav_wheel_event

        self.settings_nav_container = QWidget()
        self.settings_nav_layout = QHBoxLayout(self.settings_nav_container)
        self.settings_nav_layout.setContentsMargins(10, 0, 10, 0)
        self.settings_nav_layout.setSpacing(5)
        self.settings_nav_layout.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        self.settings_nav_scroll.setWidget(self.settings_nav_container)

        self.settings_btns = []
        for i, name in enumerate(["updates", "hotkeys", "dependency manager", "about"]):
            btn = QPushButton(name)
            btn.setObjectName("PluginTabBtn")
            btn.setCheckable(True)
            btn.setChecked(i == 0)
            btn.clicked.connect(lambda ch, idx=i: self.set_settings_tab(idx))
            self.settings_btns.append(btn)
            self.settings_nav_layout.addWidget(btn)

        self.settings_stack = QStackedWidget()

        self.tab_updates = QWidget()
        updates_layout = QVBoxLayout(self.tab_updates)
        updates_layout.setContentsMargins(10, 0, 10, 0)
        updates_layout.setSpacing(12)

        updates_header = QHBoxLayout()
        updates_title = QLabel("updates & sync")
        updates_title.setObjectName("PluginTitle")
        updates_header.addWidget(updates_title)
        updates_header.addStretch()

        self.updates_check_now_btn = QPushButton("check now")
        self.updates_check_now_btn.setObjectName("ActionBtn")
        self.updates_check_now_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.updates_check_now_btn.clicked.connect(self.handle_updates_tab_check)
        updates_header.addWidget(self.updates_check_now_btn)
        updates_layout.addLayout(updates_header)

        updates_card = QFrame()
        updates_card.setObjectName("RepoPluginCard")
        card_layout = QVBoxLayout(updates_card)
        card_layout.setContentsMargins(16, 14, 16, 14)
        card_layout.setSpacing(10)

        row_interval = QHBoxLayout()
        interval_label = QLabel("check for updates")
        interval_label.setObjectName("DetailsText")
        row_interval.addWidget(interval_label)
        row_interval.addStretch()

        self.update_interval_combo = QComboBox()
        self.update_interval_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        interval_options = [
            ("never", 0),
            ("2 hours", 2),
            ("12 hours", 12),
            ("24 hours", 24),
            ("48 hours", 48),
            ("week", 168),
            ("2 weeks", 336),
            ("month", 720)
        ]
        for label, hours in interval_options:
            self.update_interval_combo.addItem(label, hours)

        self._sync_update_interval_combo()
        self.update_interval_combo.currentIndexChanged.connect(self.handle_update_interval_changed)
        row_interval.addWidget(self.update_interval_combo)
        card_layout.addLayout(row_interval)

        row_status = QHBoxLayout()
        self.updates_last_check_label = QLabel("")
        self.updates_last_check_label.setObjectName("DetailsText")
        row_status.addWidget(self.updates_last_check_label)
        row_status.addStretch()

        self.updates_status_badge = QLabel("")
        self.updates_status_badge.setObjectName("DetailsText")
        row_status.addWidget(self.updates_status_badge)
        card_layout.addLayout(row_status)

        updates_layout.addWidget(updates_card)

        self.updates_scroll = QScrollArea()
        self.updates_scroll.setWidgetResizable(True)
        self.updates_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.updates_scroll.setStyleSheet("background: transparent;")

        self.updates_list_container = QWidget()
        self.updates_list_vbox = QVBoxLayout(self.updates_list_container)
        self.updates_list_vbox.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.updates_list_vbox.setSpacing(6)
        self.updates_scroll.setWidget(self.updates_list_container)

        updates_layout.addWidget(self.updates_scroll)

        self.tab_deps = QWidget()
        deps_layout = QVBoxLayout(self.tab_deps)
        deps_layout.setContentsMargins(10, 0, 0, 0)

        deps_header = QHBoxLayout()
        deps_title = QLabel("dependency manager")
        deps_title.setObjectName("PluginTitle")
        deps_header.addWidget(deps_title)
        deps_header.addStretch()

        self.clean_deps_btn = QPushButton("clean unused")
        self.clean_deps_btn.setObjectName("ActionBtn")
        self.clean_deps_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clean_deps_btn.clicked.connect(self.handle_clean_unused_deps)
        deps_header.addWidget(self.clean_deps_btn)

        self.deps_list_scroll = QScrollArea()
        self.deps_list_scroll.setWidgetResizable(True)
        self.deps_list_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.deps_list_scroll.setStyleSheet("background: transparent;")

        self.deps_list_container = QWidget()
        self.deps_list_vbox = QVBoxLayout(self.deps_list_container)
        self.deps_list_vbox.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.deps_list_scroll.setWidget(self.deps_list_container)

        deps_layout.addLayout(deps_header)
        deps_layout.addWidget(self.deps_list_scroll)

        self.tab_hotkeys = QWidget()
        hotkeys_layout = QVBoxLayout(self.tab_hotkeys)
        hotkeys_layout.setContentsMargins(10, 0, 0, 0)
        hotkeys_layout.setSpacing(10)

        hotkeys_header = QHBoxLayout()
        hotkeys_title = QLabel("hotkey manager")
        hotkeys_title.setObjectName("PluginTitle")
        hotkeys_header.addWidget(hotkeys_title)
        hotkeys_header.addStretch()

        self.hotkeys_conflict_badge = QLabel("")
        self.hotkeys_conflict_badge.setObjectName("DetailsText")
        self.hotkeys_conflict_badge.setStyleSheet("color: #ff5555; font-size: 11px;")
        self.hotkeys_conflict_badge.hide()
        hotkeys_header.addWidget(self.hotkeys_conflict_badge)

        self.hotkeys_scroll = QScrollArea()
        self.hotkeys_scroll.setWidgetResizable(True)
        self.hotkeys_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.hotkeys_scroll.setStyleSheet("background: transparent;")

        self.hotkeys_container = QWidget()
        self.hotkeys_vbox = QVBoxLayout(self.hotkeys_container)
        self.hotkeys_vbox.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.hotkeys_vbox.setSpacing(6)
        self.hotkeys_scroll.setWidget(self.hotkeys_container)

        hotkeys_layout.addLayout(hotkeys_header)
        hotkeys_layout.addWidget(self.hotkeys_scroll)

        self.tab_about = self._create_settings_info(
            "about",
            f"ktools engine v{self.repo_mgr.get_core_version()}\ndeveloped by kriaiss\ncake is a lie\nchippin' in\n\nminimalistic plugin api and manager for macos\n\n>you are entirely on your own with the third-party plugins you download or create.\nif a poorly written script hangs your system or your setup starts acting up,\ndon't look at me! it's all on you. :3"
        )

        self.settings_stack.addWidget(self.tab_updates)
        self.settings_stack.addWidget(self.tab_hotkeys)
        self.settings_stack.addWidget(self.tab_deps)
        self.settings_stack.addWidget(self.tab_about)

        layout.addWidget(self.settings_nav_scroll)
        layout.addWidget(self.settings_stack)

        self.refresh_updates_tab()
        return page

    def _on_settings_slide_finished(self):
        old_w = self._settings_slide_pending_old
        self._settings_slide_pending_old = None
        if old_w is not None:
            old_w.hide()
            old_w.move(0, 0)
        cb = self._settings_slide_pending_cb
        self._settings_slide_pending_cb = None
        if callable(cb):
            cb()

    def _flush_settings_tab_data(self, idx):
        if idx == 0 and self._updates_dirty:
            self.refresh_updates_tab()
        elif idx == 1 and self._hotkeys_dirty:
            self.refresh_hotkeys_tab()
        elif idx == 2 and self._deps_dirty:
            self.refresh_deps_tab()

    def set_settings_tab(self, idx):
        if hasattr(self, "stop_hotkey_recording"):
            self.stop_hotkey_recording()
        if idx < 0 or idx >= self.settings_stack.count():
            return

        old_idx = self.settings_stack.currentIndex()

        if old_idx != idx:
            direction = 1 if old_idx == -1 or idx > old_idx else -1

            if old_idx != -1:
                if self._settings_slide_group.state() == QParallelAnimationGroup.State.Running:
                    self._settings_slide_pending_cb = None
                    self._settings_slide_group.stop()
                    self._on_settings_slide_finished()

                self._flush_settings_tab_data(idx)

                old_widget = self.settings_stack.widget(old_idx)
                new_widget = self.settings_stack.widget(idx)

                for i in range(self.settings_stack.count()):
                    if i != old_idx and i != idx:
                        w = self.settings_stack.widget(i)
                        w.hide()
                        w.move(0, 0)

                self.settings_stack.setCurrentIndex(idx)

                old_widget.setGeometry(self.settings_stack.rect())
                old_widget.show()
                old_widget.raise_()
                new_widget.raise_()

                start_x = direction * (self.settings_stack.width() or 780)
                self._settings_slide_pending_old = old_widget
                self._settings_slide_pending_cb = None

                self._settings_anim_in.setTargetObject(new_widget)
                self._settings_anim_in.setStartValue(QPoint(start_x, 0))
                self._settings_anim_in.setEndValue(QPoint(0, 0))

                self._settings_anim_out.setTargetObject(old_widget)
                self._settings_anim_out.setStartValue(QPoint(0, 0))
                self._settings_anim_out.setEndValue(QPoint(-start_x, 0))

                self._settings_slide_group.start()
            else:
                self.settings_stack.setCurrentIndex(idx)
                self._flush_settings_tab_data(idx)
        else:
            self._flush_settings_tab_data(idx)

        for i, b in enumerate(self.settings_btns):
            b.setChecked(i == idx)

    def _create_settings_info(self, title, text):
        w = QWidget()
        l = QVBoxLayout(w)
        l.setContentsMargins(10, 0, 0, 0)
        t = QLabel(title)
        t.setObjectName("PluginTitle")
        d = QLabel(text)
        d.setObjectName("DetailsText")
        l.addWidget(t)
        l.addWidget(d)
        l.addStretch()
        return w

    def handle_clean_unused_deps(self):
        self.clean_deps_btn.setEnabled(False)
        self.ktools.dep_mgr.cleanup_unused(async_exec=True)
        self.clean_deps_btn.setEnabled(True)
        self.ktools.notify("cleaning unused packages...")

    def _sync_update_interval_combo(self):
        auto_check = self.repo_mgr.settings.get("auto_check_updates", True)
        curr_hours = self.repo_mgr.settings.get("check_interval_hours", 24)
        target = 0 if not auto_check or curr_hours <= 0 else curr_hours
        found = 0
        for i in range(self.update_interval_combo.count()):
            if self.update_interval_combo.itemData(i) == target:
                found = i
                break
        self.update_interval_combo.blockSignals(True)
        self.update_interval_combo.setCurrentIndex(found)
        self.update_interval_combo.blockSignals(False)

    def handle_update_interval_changed(self, idx):
        hours = self.update_interval_combo.itemData(idx)
        if hours is not None:
            self.repo_mgr.set_check_interval(hours)

    def handle_updates_tab_check(self):
        self.updates_check_now_btn.setEnabled(False)
        self.updates_status_badge.setText("checking...")
        self.updates_status_badge.setStyleSheet("color: #e5a50a; font-size: 11px;")

        def on_done(updates, err):
            self.updates_check_now_btn.setEnabled(True)
            self._updates_dirty = True
            self.refresh_updates_tab()

        self.repo_mgr.check_all_repositories(notify_if_found=True, on_complete=on_done)

    def refresh_updates_tab(self):
        if not hasattr(self, "update_interval_combo"):
            return
        self._updates_dirty = False
        self._sync_update_interval_combo()
        last_ts = self.repo_mgr.settings.get("last_update_check_timestamp", 0)
        if last_ts > 0:
            time_str = time.strftime("%Y-%m-%d %H:%M", time.localtime(last_ts))
            self.updates_last_check_label.setText(f"last check: {time_str}")
        else:
            self.updates_last_check_label.setText("last check: never")

        self._clear_layout(self.updates_list_vbox)
        total = self.repo_mgr.get_all_pending_updates()

        is_dark = get_is_dark_mode()
        if not total:
            self.updates_status_badge.setText("all plugins up to date")
            self.updates_status_badge.setStyleSheet(
                f"color: {'#73d216' if is_dark else '#3a7a04'}; font-size: 11px;"
            )
            no_up = QLabel("no pending updates")
            no_up.setObjectName("DetailsText")
            self.updates_list_vbox.addWidget(no_up)
        else:
            self.updates_status_badge.setText(f"{len(total)} update(s) available")
            self.updates_status_badge.setStyleSheet(
                f"color: {'#729fcf' if is_dark else '#1a5fb4'}; font-size: 11px;"
            )
            for u in total:
                row = QFrame()
                row.setObjectName("RepoPluginCard")
                r_layout = QHBoxLayout(row)
                r_layout.setContentsMargins(12, 8, 12, 8)
                lbl = QLabel(f"{u.get('name', u.get('id', 'item'))} ({u.get('current_version', '')} -> {u.get('version', '')})")
                lbl.setObjectName("DetailsText")
                r_layout.addWidget(lbl)
                r_layout.addStretch()
                up_btn = QPushButton("update")
                up_btn.setObjectName("UpdateBtn")
                up_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                up_btn.clicked.connect(lambda ch, item=u, btn=up_btn: self.handle_install_or_update_plugin(item, btn, is_install=False))
                r_layout.addWidget(up_btn)
                self.updates_list_vbox.addWidget(row)

    def refresh_hotkeys_tab(self):
        if not hasattr(self, "hotkeys_vbox"):
            return
        self._hotkeys_dirty = False
        self._clear_layout(self.hotkeys_vbox)

        if not hasattr(self.ktools, "hotkey_mgr"):
            return

        items = self.ktools.hotkey_mgr.get_items()
        conflicts = self.ktools.hotkey_mgr.get_conflicts()

        if conflicts:
            conflict_count = len(conflicts)
            self.hotkeys_conflict_badge.setText(f"{conflict_count} conflict{'s' if conflict_count > 1 else ''} detected")
            self.hotkeys_conflict_badge.show()
        else:
            self.hotkeys_conflict_badge.hide()

        if not items:
            lbl = QLabel("no plugin hotkeys registered")
            lbl.setObjectName("DetailsText")
            lbl.setStyleSheet("margin-top: 10px; opacity: 0.5;")
            self.hotkeys_vbox.addWidget(lbl)
            return

        for it in items:
            key = it["key"]
            plugin_name = it["plugin_name"]
            action_id = it["action_id"]
            current_hk = it["current_hotkey"]
            default_hk = it["default_hotkey"]
            is_conflicting = self.ktools.hotkey_mgr.is_item_conflicting(it)
            is_recording = getattr(self, "recording_action_key", None) == key

            row_widget = QWidget()
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 4, 10, 4)
            row.setSpacing(8)

            display_label = f"{it['label']} ({plugin_name})"
            if is_conflicting:
                other_items = self.ktools.hotkey_mgr.get_item_conflicts(it)
                other_names = ", ".join(f"{o['plugin_name']}" for o in other_items)
                display_label = f"{it['label']} ({plugin_name}) (conflict with {other_names})"

            lbl = QLabel(display_label)
            lbl.setObjectName("DetailsText")
            danger_fg = "#ff4444" if get_is_dark_mode() else "#cc0000"
            if is_conflicting:
                lbl.setStyleSheet(f"color: {danger_fg};")
            row.addWidget(lbl)
            row.addStretch()

            hk_btn = QPushButton()
            hk_btn.setObjectName("ActionBtn")
            hk_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            hk_btn.setFixedHeight(22)
            hk_btn.setMinimumWidth(90)

            if is_recording:
                hk_btn.setText("recording...")
                hk_btn.setStyleSheet("color: #5599ff; font-size: 11px; border-color: rgba(85, 153, 255, 100);")
            elif is_conflicting:
                disp_text = format_display_hotkey(current_hk)
                hk_btn.setText(disp_text)
                hk_btn.setStyleSheet(f"color: {danger_fg}; font-size: 11px; border-color: rgba(204, 0, 0, 80);")
            else:
                disp_text = format_display_hotkey(current_hk) if current_hk else "unassigned"
                hk_btn.setText(disp_text)
                if not current_hk:
                    hk_btn.setStyleSheet("opacity: 0.4; font-size: 11px;")
                else:
                    hk_btn.setStyleSheet("font-size: 11px;")

            hk_btn.clicked.connect(lambda ch, k=key: self.start_hotkey_recording(k))
            row.addWidget(hk_btn)

            if current_hk != default_hk:
                reset_btn = QPushButton("reset")
                reset_btn.setObjectName("ActionBtn")
                reset_btn.setFixedSize(50, 22)
                reset_btn.setStyleSheet("font-size: 10px;")
                reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                reset_btn.clicked.connect(lambda ch, p=plugin_name, a=action_id: self.reset_hotkey(p, a))
                row.addWidget(reset_btn)

            if current_hk:
                clear_btn = QPushButton("✕")
                clear_btn.setObjectName("ActionBtn")
                clear_btn.setFixedSize(22, 22)
                clear_btn.setStyleSheet("font-size: 10px;")
                clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
                clear_btn.clicked.connect(lambda ch, p=plugin_name, a=action_id: self.clear_hotkey(p, a))
                row.addWidget(clear_btn)

            self.hotkeys_vbox.addWidget(row_widget)

    def start_hotkey_recording(self, action_key):
        if getattr(self, "recording_action_key", None) == action_key:
            self.stop_hotkey_recording()
            self.refresh_hotkeys_tab()
            return

        self.recording_action_key = action_key
        if hasattr(self.ktools, "hotkey_mgr"):
            self.ktools.hotkey_mgr.is_recording = True

        if not hasattr(self, "_hotkey_filter"):
            parent_window = self

            class HotkeyCaptureFilter(QObject):
                def eventFilter(self, obj, event):
                    rec_key = getattr(parent_window, "recording_action_key", None)
                    if rec_key:
                        if event.type() == QEvent.Type.KeyPress:
                            if event.key() == Qt.Key.Key_Escape:
                                parent_window.stop_hotkey_recording()
                                parent_window.refresh_hotkeys_tab()
                                return True

                            if event.key() in (Qt.Key.Key_Backspace, Qt.Key.Key_Delete) and not event.modifiers():
                                item = parent_window.ktools.hotkey_mgr.items.get(rec_key)
                                if item:
                                    p = item.get("plugin_name")
                                    a = item.get("action_id")
                                else:
                                    p, a = rec_key.rsplit(".", 1)
                                parent_window.ktools.hotkey_mgr.clear_hotkey(p, a)
                                parent_window.stop_hotkey_recording()
                                parent_window.refresh_hotkeys_tab()
                                return True

                            modifier_keys = {
                                Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta,
                                Qt.Key.Key_AltGr, Qt.Key.Key_Super_L, Qt.Key.Key_Super_R,
                                Qt.Key.Key_Hyper_L, Qt.Key.Key_Hyper_R, Qt.Key.Key_CapsLock
                            }
                            if event.key() in modifier_keys:
                                return True

                            hk_str = parent_window.ktools.hotkey_mgr.key_event_to_hotkey(event)
                            if hk_str:
                                item = parent_window.ktools.hotkey_mgr.items.get(rec_key)
                                if item:
                                    p = item.get("plugin_name")
                                    a = item.get("action_id")
                                else:
                                    p, a = rec_key.rsplit(".", 1)
                                parent_window.ktools.hotkey_mgr.set_hotkey(p, a, hk_str)
                                parent_window.stop_hotkey_recording()
                                parent_window.refresh_hotkeys_tab()
                                return True
                        elif event.type() == QEvent.Type.MouseButtonPress:
                            if not isinstance(obj, QPushButton):
                                parent_window.stop_hotkey_recording()
                                parent_window.refresh_hotkeys_tab()
                    return super().eventFilter(obj, event)

            self._hotkey_filter = HotkeyCaptureFilter()

        app_inst = QApplication.instance()
        if app_inst:
            app_inst.installEventFilter(self._hotkey_filter)

        self.refresh_hotkeys_tab()

    def stop_hotkey_recording(self):
        self.recording_action_key = None
        if hasattr(self.ktools, "hotkey_mgr"):
            self.ktools.hotkey_mgr.is_recording = False
        app_inst = QApplication.instance()
        if app_inst and hasattr(self, "_hotkey_filter"):
            try:
                app_inst.removeEventFilter(self._hotkey_filter)
            except Exception:
                pass

    def reset_hotkey(self, plugin_name, action_id):
        self.stop_hotkey_recording()
        if hasattr(self.ktools, "hotkey_mgr"):
            self.ktools.hotkey_mgr.reset_hotkey(plugin_name, action_id)
        self.refresh_hotkeys_tab()

    def clear_hotkey(self, plugin_name, action_id):
        self.stop_hotkey_recording()
        if hasattr(self.ktools, "hotkey_mgr"):
            self.ktools.hotkey_mgr.clear_hotkey(plugin_name, action_id)
        self.refresh_hotkeys_tab()

    def _render_deps_items(self, items_to_display):
        self._clear_layout(self.deps_list_vbox)
        if not items_to_display:
            lbl = QLabel("no external plugin packages installed")
            lbl.setObjectName("DetailsText")
            lbl.setStyleSheet("margin-top: 10px; opacity: 0.5;")
            self.deps_list_vbox.addWidget(lbl)
            return

        for item in items_to_display:
            row_widget = QWidget()
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 4, 10, 4)

            display_text = item["name"]
            if item["status"] == "unused":
                display_text = f"{item['name']} (unused)"
            elif item["status"] == "missing":
                display_text = f"{item['name']} (missing)"

            lbl = QLabel(display_text)
            lbl.setObjectName("DetailsText")
            row.addWidget(lbl)
            row.addStretch()

            if item["can_delete"]:
                del_btn = QPushButton("delete")
                del_btn.setFixedSize(60, 22)
                del_btn.setObjectName("DeleteActionBtn")
                del_btn.setStyleSheet("font-size: 10px;")
                del_btn.clicked.connect(lambda ch, p=item["real_name"], b=del_btn: self.uninstall_package(p, b))
                row.addWidget(del_btn)

            self.deps_list_vbox.addWidget(row_widget)

    def refresh_deps_tab(self):
        t0 = perf_now()
        self._deps_dirty = False
        cached = getattr(self.ktools.dep_mgr, "_cached_deps_items", None)
        if cached is not None:
            self._render_deps_items(cached)
        else:
            self._clear_layout(self.deps_list_vbox)
            loading_lbl = QLabel("scanning packages...")
            loading_lbl.setObjectName("DetailsText")
            loading_lbl.setStyleSheet("margin-top: 10px; opacity: 0.6;")
            self.deps_list_vbox.addWidget(loading_lbl)
        self.ktools.dep_mgr.scan_deps_async(self._render_deps_items)
        perf_log("PluginManager.refresh_deps_tab", t0, threshold_ms=8.0)

    def uninstall_package(self, pkg_name, btn=None):
        norm = normalize_name(pkg_name)
        if is_system_package(norm) and norm in {normalize_name(p) for p in core_deps}:
            print(f"dependency manager: cannot uninstall core dependency: {pkg_name}")
            self.ktools.notify(f"cannot remove core: {pkg_name}")
            return
        print(f"dependency manager: manual uninstall: {pkg_name}")
        if btn:
            btn.setEnabled(False)
            btn.setText("...")

        def _on_done(ok, err):
            if ok:
                self.ktools.notify(f"removed {pkg_name}")
            else:
                self.ktools.notify(f"failed to remove {pkg_name}")
            self.refresh_deps_tab()

        self.ktools.dep_mgr.uninstall_packages_async([pkg_name], on_done=_on_done)

    def toggle(self):
        self.ktools.toggle_plugin("kmanager")

    def hide_anim(self):
        self.stop_hotkey_recording()
        super().hide_anim()

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_active_details_geometry()
        QTimer.singleShot(0, self._sync_active_details_geometry)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_active_details_geometry()

    def closeEvent(self, event):
        self.stop_hotkey_recording()
        super().closeEvent(event)

    def update_theme(self):
        is_dark = get_is_dark_mode()
        if self._last_theme_dark != is_dark:
            self._last_theme_dark = is_dark
            self.setStyleSheet(get_theme(is_dark) + get_manager_extra_styles(is_dark))
            self.root.style().unpolish(self.root)
            self.root.style().polish(self.root)
            self.root.update()
            for i in range(self.plugin_list_layout.count()):
                it = self.plugin_list_layout.itemAt(i)
                if it and it.widget():
                    _repolish_widget(it.widget())
            for info in getattr(self, "info_views", []):
                _repolish_widget(info["version_badge"])
                _repolish_widget(info["update_btn"])
                for s_i in range(info["settings_box"].count()):
                    s_it = info["settings_box"].itemAt(s_i)
                    if s_it and s_it.widget():
                        _repolish_widget(s_it.widget())
            for w_name in ("update_all_btn", "add_repo_panel", "repo_name_input", "repo_url_input"):
                _repolish_widget(getattr(self, w_name, None))
            self._sync_active_details_geometry()
            if self.content_area.currentIndex() == 1:
                self.refresh_repo_plugins()
            else:
                self._repo_dirty = True
            if self.content_area.currentIndex() == 2:
                self.refresh_updates_tab()
                self.refresh_hotkeys_tab()
                self.refresh_deps_tab()
            else:
                self._updates_dirty = True
                self._hotkeys_dirty = True
                self._deps_dirty = True
        apply_liquid_glass(self, radius=24.0, force=True)

    def extra_styles(self, is_dark):
        return get_manager_extra_styles(is_dark)

    def event(self, event):
        if event.type() == QEvent.Type.WindowDeactivate:
            if hasattr(self, "stop_hotkey_recording"):
                self.stop_hotkey_recording()
            if getattr(self, "_prevent_deactivate", False):
                return super().event(event)
            if not self.auto_hide:
                return super().event(event)
            if getattr(self.ktools, "is_switching", False):
                return super().event(event)
            if self.is_hiding:
                return super().event(event)
            if self.windowOpacity() < 0.95:
                return super().event(event)
            if self.isVisible():
                self.hide_anim()
        return super().event(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self.hide_anim()
        super().keyPressEvent(event)

    def handle_setting_click(self, plugin, setting_name):
        method_name = setting_name.lower().replace(" ", "_")

        if hasattr(plugin, method_name):
            method = getattr(plugin, method_name)
            method()
        else:
            if hasattr(plugin, "on_setting"):
                plugin.on_setting(setting_name)
            else:
                print(f"ktools: plugin dont know what {setting_name} is")

    def _flush_logs(self):
        self._log_dirty = False
        self.log_display.setText("\n".join(self._log_lines))
        if hasattr(self, "log_scroll"):
            QTimer.singleShot(0, lambda: self.log_scroll.verticalScrollBar().setValue(
                self.log_scroll.verticalScrollBar().maximum()
            ))

    def add_log(self, message):
        time_str = QTime.currentTime().toString("HH:mm:ss")
        self._log_lines.append(f"[{time_str}] {message}")
        if self.isVisible() and self.content_area.currentIndex() == 3:
            if not self._log_flush_timer.isActive():
                self._log_flush_timer.start(80)
        else:
            self._log_dirty = True

    def handle_import(self):
        self._prevent_deactivate = True
        try:
            file_path, _ = QFileDialog.getOpenFileName(
                self, "select plugin zip", "", "Zip files (*.zip)"
            )
        finally:
            def restore_deactivate():
                self._prevent_deactivate = False
                if self.isVisible():
                    self.raise_()
                    self.activateWindow()
            QTimer.singleShot(250, restore_deactivate)

        if not file_path:
            return

        try:
            os.makedirs(PLUGINS_DIR, exist_ok=True)

            plugin_name, inf_data = SecurityValidator.read_zip_manifest(file_path)
            plugin_name = SecurityValidator.sanitize_name(plugin_name)

            ok, compat_err = SemVer.check_ktools_requirement(
                plugin_name,
                inf_data.get("ktools_version"),
                self.repo_mgr.get_core_version(),
            )
            if not ok:
                print(f"ktools: blocked import of {plugin_name}: {compat_err} (installed: v{self.repo_mgr.get_core_version()})")
                self.ktools.notify(compat_err)
                return

            target_dir = os.path.abspath(os.path.join(PLUGINS_DIR, plugin_name))
            SafeArchiveExtractor.extract(file_path, target_dir)
            imported_names = [plugin_name]

            self.ktools.notify(f"imported: {', '.join(imported_names)}")
            self.ktools.reload_all()
        except Exception as e:
            self.ktools.notify("import error")
            print(f"ktools: import error: {e}")
