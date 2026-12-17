from PyQt6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QMainWindow, QMenu, QWidget
from PyQt6.QtCore import QEasingCurve, QEvent, QObject, QParallelAnimationGroup, QPoint, QPropertyAnimation, Qt, QTimer
from PyQt6.sip import isdeleted
from modules.macosnative import (
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorStationary,
    NSWindowCollectionBehaviorIgnoresCycle,
    NSStatusWindowLevel,
    apply_liquid_glass,
    get_ns_window,
)
from modules.thememan import get_is_dark_mode, get_theme


class OverlayWindow(QMainWindow):
    def __init__(self, ktools, width=780, height=500):
        super().__init__()
        self.ktools = ktools
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        if width and height:
            self.setFixedSize(width, height)
        self.setWindowOpacity(0.0)
        self.is_hiding = False
        self.auto_hide = True
        self.auto_center = True

        self.anim_group = QParallelAnimationGroup(self)
        self.pos_anim = QPropertyAnimation(self, b"pos", self)
        self.opacity_anim = QPropertyAnimation(self, b"windowOpacity", self)

        for a in (self.pos_anim, self.opacity_anim):
            a.setDuration(180)
            a.setEasingCurve(QEasingCurve.Type.OutCubic)
            self.anim_group.addAnimation(a)

        self.anim_group.finished.connect(self._on_anim_finished)

    def event(self, event):
        if event.type() == QEvent.Type.WindowDeactivate and self.auto_hide:
            if getattr(self.ktools, "is_switching", False):
                return super().event(event)
            if self.is_hiding:
                return super().event(event)
            if self.windowOpacity() < 0.95:
                QTimer.singleShot(100, lambda: self.hide_anim() if (self.isVisible() and not self.isActiveWindow() and self.auto_hide) else None)
                return super().event(event)
            if QApplication.activePopupWidget() is not None:
                QTimer.singleShot(150, lambda: self.hide_anim() if (self.isVisible() and not self.isActiveWindow() and self.auto_hide and QApplication.activePopupWidget() is None) else None)
                return super().event(event)
            if self.isVisible():
                self.hide_anim()
        return super().event(event)

    def show_anim(self):
        was_running = (self.anim_group.state() == QParallelAnimationGroup.State.Running)
        if was_running and not self.is_hiding:
            return
        if was_running:
            self.anim_group.stop()

        self.is_hiding = False
        start_p = getattr(self, "start_pos", self.pos())
        end_p = getattr(self, "end_pos", self.pos())

        if was_running or (self.isVisible() and self.windowOpacity() > 0.0):
            cur_pos = self.pos()
            cur_alpha = float(self.windowOpacity())
        else:
            cur_pos = start_p
            cur_alpha = 0.0
            self.move(start_p)
            self.setWindowOpacity(0.0)

        self.show()
        self.pos_anim.setStartValue(cur_pos)
        self.pos_anim.setEndValue(end_p)
        self.opacity_anim.setStartValue(cur_alpha)
        self.opacity_anim.setEndValue(1.0)
        self.anim_group.start()

        QTimer.singleShot(300, self._reset_switching)

    def _reset_switching(self):
        if hasattr(self.ktools, "is_switching"):
            self.ktools.is_switching = False

    def hide_anim(self):
        if self.is_hiding:
            return
        if self.anim_group.state() == QParallelAnimationGroup.State.Running:
            self.anim_group.stop()
        self.is_hiding = True

        start_p = getattr(self, "start_pos", self.pos())
        self.pos_anim.setStartValue(self.pos())
        self.pos_anim.setEndValue(start_p)
        self.opacity_anim.setStartValue(self.windowOpacity())
        self.opacity_anim.setEndValue(0.0)
        self.anim_group.start()

    def _on_anim_finished(self):
        if self.is_hiding:
            self.hide()
            self.setWindowOpacity(0.0)
            self.is_hiding = False
            if hasattr(self.ktools, "restore_focus"):
                self.ktools.restore_focus()
        else:
            if hasattr(self, "focus_current"):
                self.focus_current()


class FixedWindow(QWidget):
    def __init__(self, ktools):
        super().__init__()
        self.ktools = ktools
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)


class WallpaperWindow(QWidget):
    def __init__(self, ktools):
        super().__init__()
        self.ktools = ktools
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

    def showEvent(self, event):
        QTimer.singleShot(50, self._apply_desktop_layer)
        super().showEvent(event)

    def _apply_desktop_layer(self):
        try:
            window = get_ns_window(self)
            if window:
                behavior = (
                    NSWindowCollectionBehaviorCanJoinAllSpaces |
                    NSWindowCollectionBehaviorStationary |
                    NSWindowCollectionBehaviorIgnoresCycle
                )
                window.setCollectionBehavior_(behavior)
                window.setLevel_(-2147483623)
                window.setHidesOnDeactivate_(False)
                window.setCanHide_(False)
        except Exception as e:
            print(f"ktools API: failed to apply wallpaper layer: {e}")


class KToast(QWidget):
    def __init__(self, text, manager_list):
        super().__init__()
        self.manager_list = manager_list
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool |
            Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)

        self.setFixedSize(400, 40)

        self.root = QFrame(self)
        self.root.setObjectName("MainContainer")
        self.root.setFixedSize(400, 40)

        layout = QHBoxLayout(self.root)
        layout.setContentsMargins(20, 0, 20, 0)
        self.label = QLabel(text.lower())
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.label)

        self.anim_group = QParallelAnimationGroup(self)
        self.pos_anim = QPropertyAnimation(self, b"pos")
        self.opacity_anim = QPropertyAnimation(self, b"windowOpacity")

        for a in (self.pos_anim, self.opacity_anim):
            a.setDuration(300)
            a.setEasingCurve(QEasingCurve.Type.OutQuint)
            self.anim_group.addAnimation(a)

        self.anim_group.finished.connect(self._on_anim_finished)
        self.is_hiding = False
        self.update_theme()

    def _on_anim_finished(self):
        if getattr(self, "is_hiding", False):
            self.close()

    def update_position(self, index):
        if getattr(self, "is_hiding", False):
            return
        if self.anim_group.state() == QParallelAnimationGroup.State.Running:
            self.anim_group.stop()
        primary = QApplication.primaryScreen()
        if primary:
            screen = primary.availableGeometry()
            target_y = screen.y() + screen.height() - 80 - (index * 55)
            target_x = screen.x() + (screen.width() - self.width()) // 2
        else:
            target_y = 1080 - 80 - (index * 55)
            target_x = (1920 - self.width()) // 2

        self.pos_anim.setStartValue(self.pos())
        self.pos_anim.setEndValue(QPoint(target_x, target_y))
        self.opacity_anim.setStartValue(self.windowOpacity())
        self.opacity_anim.setEndValue(1.0)
        self.anim_group.start()

    def hide_anim(self):
        if self.is_hiding:
            return
        self.is_hiding = True
        if self.anim_group.state() == QParallelAnimationGroup.State.Running:
            self.anim_group.stop()
        self.pos_anim.setStartValue(self.pos())
        self.pos_anim.setEndValue(self.pos())
        self.opacity_anim.setStartValue(self.windowOpacity())
        self.opacity_anim.setEndValue(0.0)
        self.anim_group.start()

    def closeEvent(self, event):
        try:
            if self in self.manager_list:
                self.manager_list.remove(self)
        except ValueError:
            pass
        self.deleteLater()
        super().closeEvent(event)

    def update_theme(self):
        is_dark = get_is_dark_mode()
        bg = "transparent"
        text = "#ffffff" if is_dark else "#000000"
        border = "rgba(255, 255, 255, 25)" if is_dark else "rgba(0, 0, 0, 25)"

        self.setStyleSheet(f"""
            QFrame#MainContainer {{
                background: {bg};
                border-radius: 20px;
                border: 1px solid {border};
            }}
            QLabel {{ color: {text}; font-family: 'Menlo'; font-size: 13px; }}
        """)
        apply_liquid_glass(self, radius=20.0, force=True)

    def _apply_native_flags(self):
        try:
            window = get_ns_window(self)
            if window:
                window.setLevel_(NSStatusWindowLevel + 1)
                window.setHidesOnDeactivate_(False)
                behavior = (
                    NSWindowCollectionBehaviorCanJoinAllSpaces |
                    NSWindowCollectionBehaviorStationary |
                    NSWindowCollectionBehaviorIgnoresCycle
                )
                window.setCollectionBehavior_(behavior)
            apply_liquid_glass(self, radius=20.0, force=True)
        except Exception:
            pass


class KToolsMenuFilter(QObject):
    def eventFilter(self, obj, event):
        if isinstance(obj, QMenu):
            if event.type() == QEvent.Type.Polish:
                if not getattr(obj, "_ktools_flags_set", False):
                    obj._ktools_flags_set = True
                    obj.setWindowFlags(obj.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
                    obj.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
                    is_dark = get_is_dark_mode()
                    obj._ktools_menu_dark = is_dark
                    obj.setStyleSheet(get_theme(is_dark))
            elif event.type() == QEvent.Type.Show:
                is_dark = get_is_dark_mode()
                if getattr(obj, "_ktools_menu_dark", None) != is_dark:
                    obj._ktools_menu_dark = is_dark
                    obj.setStyleSheet(get_theme(is_dark))
                QTimer.singleShot(0, lambda o=obj: apply_liquid_glass(o, radius=8.0, force=True) if (o is not None and not isdeleted(o) and o.isVisible()) else None)
            elif event.type() in (QEvent.Type.Hide, QEvent.Type.Close):
                obj._glass_applied = False
        return super().eventFilter(obj, event)
