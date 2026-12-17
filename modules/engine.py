import gc
import importlib.util
import json
import os
import shutil
import sys
import types
from PyQt6.QtCore import QEvent, QParallelAnimationGroup, QPoint, Qt, QTimer
from PyQt6.QtGui import QAction, QCursor, QGuiApplication, QIcon
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon
from PyQt6.sip import isdeleted
from modules.initiator import BASE_DIR, PLUGINS_DIR
from modules.dependencyman import DependencyManager
from modules.hotkeyman import HotkeyManager
from modules.logman import LogEmitter, LogStream, perf_now, perf_log
from modules.macosnative import (
    HAS_NATIVE_APPKIT,
    KToolsNotificationObserver,
    NSApplication,
    NSApplicationActivateIgnoringOtherApps,
    NSStatusWindowLevel,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorFullScreenAuxiliary,
    NSWindowCollectionBehaviorIgnoresCycle,
    NSWindowCollectionBehaviorMoveToActiveSpace,
    NSWindowCollectionBehaviorStationary,
    NSWorkspace,
    apply_liquid_glass,
    get_ns_window,
)
from modules.repositoryman import RepositoryManager
from modules.thememan import get_is_dark_mode, get_theme
from modules.windowman import KToast, KToolsMenuFilter

if HAS_NATIVE_APPKIT:
    import AppKit
    import objc
    import Quartz
else:
    AppKit = None
    objc = None
    Quartz = None

from modules.pluginman import PluginManager


class ktools:
    def __init__(self):
        t0 = perf_now()
        self.app = QApplication(sys.argv)
        self.app.setQuitOnLastWindowClosed(False)
        self.menu_filter = KToolsMenuFilter()
        self.app.installEventFilter(self.menu_filter)
        self.app._ktools_menu_filtered = True

        def custom_excepthook(exc_type, exc_value, exc_traceback):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            import traceback
            tb = traceback.extract_tb(exc_traceback)
            culprit = None
            for frame in tb:
                if frame.filename.startswith(PLUGINS_DIR):
                    rel = os.path.relpath(frame.filename, PLUGINS_DIR)
                    parts = rel.split(os.sep)
                    if parts:
                        culprit = parts[0]
                        break
            if culprit and hasattr(self, "plugins") and culprit in self.plugins:
                err_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
                QTimer.singleShot(0, lambda: self.isolate_plugin_crash(culprit, err_msg))

        sys.excepthook = custom_excepthook

        if AppKit is not None:
            try:
                AppKit.NSApplication.sharedApplication().setActivationPolicy_(AppKit.NSApplicationActivationPolicyAccessory)
            except Exception:
                pass

        self.plugins = {}
        self.last_active_app = None
        self.is_switching = False
        self.is_reloading = False
        self.active_toasts = []
        self._menu_dirty = True
        self._menu_is_dark = None

        self.dep_mgr = DependencyManager(self)
        self.hotkey_mgr = HotkeyManager(self)
        self.app.aboutToQuit.connect(self.hotkey_mgr.unload)
        self.repo_mgr = RepositoryManager(self)

        self.manager = PluginManager(self)
        self.apply_global_native_flags(self.manager, is_overlay=True)
        self.setup_tray()

        self.log_emitter = LogEmitter()
        self.log_emitter.sig_log.connect(self.manager.add_log)

        sys.stdout = LogStream(self.log_emitter, sys.stdout)
        sys.stderr = LogStream(self.log_emitter, sys.stderr)

        self.hotkey_mgr.load()

        self.cleanup_timer = QTimer(self.app)
        self.cleanup_timer.timeout.connect(self._run_maintenance)
        self.cleanup_timer.start(300000)

        self.screen_change_timer = QTimer(self.app)
        self.screen_change_timer.setSingleShot(True)
        self.screen_change_timer.timeout.connect(self._handle_screens_reconfigured)

        self.app.screenAdded.connect(self._schedule_screen_reconfiguration)
        self.app.screenRemoved.connect(self._schedule_screen_reconfiguration)
        self.app.primaryScreenChanged.connect(self._schedule_screen_reconfiguration)
        for s in self.app.screens():
            s.geometryChanged.connect(self._schedule_screen_reconfiguration)
            s.availableGeometryChanged.connect(self._schedule_screen_reconfiguration)

        self.notif_observer = KToolsNotificationObserver.alloc().initWithKtools_(self)

        if AppKit is not None:
            try:
                self.screen_notif_center = AppKit.NSNotificationCenter.defaultCenter()
                self.screen_notif_center.addObserver_selector_name_object_(
                    self.notif_observer, "onScreenParametersChanged:", "NSApplicationDidChangeScreenParametersNotification", None
                )
            except Exception:
                pass

        self.reload_all()
        print("ktools: engine started")
        perf_log("ktools.__init__", t0, threshold_ms=0.0)

        if AppKit is not None:
            try:
                self.dist_center = AppKit.NSDistributedNotificationCenter.defaultCenter()
                self.dist_center.addObserver_selector_name_object_(
                    self.notif_observer, "updateSystemTheme:", "AppleInterfaceThemeChangedNotification", None
                )
            except Exception as e:
                print(f"ktools: failed to register theme notification observer: {e}")

    def _schedule_screen_reconfiguration(self, *args):
        if hasattr(self, "screen_change_timer") and self.screen_change_timer:
            self.screen_change_timer.start(250)

    def _handle_screens_reconfigured(self):
        for s in self.app.screens():
            try:
                s.geometryChanged.disconnect(self._schedule_screen_reconfiguration)
                s.availableGeometryChanged.disconnect(self._schedule_screen_reconfiguration)
            except Exception:
                pass
            s.geometryChanged.connect(self._schedule_screen_reconfiguration)
            s.availableGeometryChanged.connect(self._schedule_screen_reconfiguration)

        self.rearrange_toasts()

        if hasattr(self, "manager") and self.manager and self.manager.isVisible():
            try:
                screen = QGuiApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()
                if screen:
                    sgeo = screen.availableGeometry()
                    target_x = sgeo.center().x() - int(self.manager.width() / 2)
                    target_y = sgeo.center().y() - int(self.manager.height() / 2)
                    self.manager.end_pos = QPoint(target_x, target_y)
                    self.manager.move(self.manager.end_pos)
            except Exception:
                pass

        for name, plugin in list(self.plugins.items()):
            if hasattr(plugin, "on_screen_changed"):
                try:
                    plugin.on_screen_changed()
                except Exception as e:
                    print(f"ktools: screen update error in {name}: {e}")

    def update_theme(self):
        try:
            is_dark = get_is_dark_mode()

            if hasattr(self, "manager") and self.manager:
                self.manager.update_theme()

            if hasattr(self, "menu") and self.menu:
                if self._menu_is_dark != is_dark:
                    self._menu_is_dark = is_dark
                    self.menu.setStyleSheet(get_theme(is_dark))

            for toast in list(self.active_toasts):
                if hasattr(toast, "update_theme"):
                    toast.update_theme()

            for plugin_name, plugin_inst in list(self.plugins.items()):
                if hasattr(plugin_inst, "update_theme"):
                    try:
                        plugin_inst.update_theme()
                    except Exception as e:
                        print(f"ktools: error updating theme for {plugin_name}: {e}")
        except Exception as e:
            print(f"ktools: error during theme update: {e}")

    def _has_active_overlay_or_animation(self):
        if hasattr(self, "manager") and self.manager:
            if self.manager.isVisible():
                return True
            if hasattr(self.manager, "anim_group") and self.manager.anim_group.state() == QParallelAnimationGroup.State.Running:
                return True
        for p in self.plugins.values():
            win = getattr(p, "shell", getattr(p, "window", getattr(p, "monitor", None)))
            if win and getattr(p, "layer", "overlay") == "overlay":
                if win.isVisible():
                    return True
                if hasattr(win, "anim_group") and win.anim_group.state() == QParallelAnimationGroup.State.Running:
                    return True
        return False

    def _run_maintenance(self):
        if objc is not None:
            try:
                with objc.autorelease_pool():
                    pass
            except Exception:
                pass
        if self._has_active_overlay_or_animation():
            gc.collect(0)
        else:
            gc.collect(1)

    def pre_scan_dependencies(self):
        return self.dep_mgr.get_plugin_dependencies_map()

    def setup_tray(self):
        self.tray = QSystemTrayIcon()
        icon = QIcon(os.path.join(BASE_DIR, "iconTemplate.png"))
        icon.setIsMask(True)
        self.tray.setIcon(icon)
        self.menu = QMenu()

        self.menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.menu.setWindowFlags(self.menu.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)

        is_dark = get_is_dark_mode()
        self._menu_is_dark = is_dark
        self.menu.setStyleSheet(get_theme(is_dark))
        self.refresh_menu()

        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.Context):
            t0 = perf_now()
            is_dark = get_is_dark_mode()
            if self._menu_is_dark != is_dark:
                self._menu_is_dark = is_dark
                self.menu.setStyleSheet(get_theme(is_dark))
            if self._menu_dirty:
                self.refresh_menu()
            self.menu.popup(QCursor.pos())
            perf_log("ktools._on_tray_activated", t0, threshold_ms=4.0)

    def refresh_menu(self):
        t0 = perf_now()
        self._menu_dirty = False
        self.menu.clear()
        act_mgr = QAction("plugin manager", self.menu)
        act_mgr.triggered.connect(self.manager.toggle)
        self.menu.addAction(act_mgr)
        self.menu.addSeparator()

        for _, inst in self.plugins.items():
            if hasattr(inst, "get_actions"):
                try:
                    for act in inst.get_actions():
                        if act:
                            self.menu.addAction(act)
                except Exception:
                    pass

        self.menu.addSeparator()
        act_reload = QAction("reload plugins", self.menu)
        act_reload.triggered.connect(self.reload_all)
        self.menu.addAction(act_reload)

        act_exit = QAction("exit", self.menu)
        act_exit.triggered.connect(self.app.quit)
        self.menu.addAction(act_exit)
        perf_log("ktools.refresh_menu", t0, threshold_ms=8.0)

    def load_plugins(self):
        if not os.path.exists(PLUGINS_DIR):
            return

        for name in os.listdir(PLUGINS_DIR):
            if name.startswith(".") or name == "__MACOSX":
                continue
            path = os.path.join(PLUGINS_DIR, name)
            if os.path.isdir(path):
                py_file = os.path.join(path, f"{name}.py")
                inf_file = os.path.join(path, "inf.json")
                if os.path.isfile(inf_file):
                    try:
                        with open(inf_file, "r", encoding="utf-8") as f:
                            inf_d = json.load(f)
                            cand = str(inf_d.get("entrypoint") or inf_d.get("entry") or "").strip()
                            if cand and not os.path.isabs(cand):
                                cand_abs = os.path.abspath(os.path.join(path, cand))
                                if os.path.commonpath([path, cand_abs]) == path and os.path.isfile(cand_abs):
                                    py_file = cand_abs
                    except Exception:
                        pass
                if os.path.exists(py_file):
                    try:
                        self._import_plugin(name, py_file, path)
                        print(f"ktools: {name} loaded")
                    except Exception as e:
                        print(f"ktools: {name} failed: {e}")

    def _import_plugin(self, name, path, plugin_dir=None):
        try:
            if "ktools_plugins" not in sys.modules:
                pkg = types.ModuleType("ktools_plugins")
                pkg.__path__ = []
                sys.modules["ktools_plugins"] = pkg
            mod_name = f"ktools_plugins.{name}"
            for loaded_k in list(sys.modules.keys()):
                if loaded_k == mod_name or loaded_k.startswith(mod_name + "."):
                    del sys.modules[loaded_k]
            search_dir = plugin_dir or os.path.dirname(os.path.abspath(path))
            spec = importlib.util.spec_from_file_location(mod_name, path, submodule_search_locations=[search_dir])
            mod = importlib.util.module_from_spec(spec)
            sys.modules[mod_name] = mod
            spec.loader.exec_module(mod)

            if hasattr(mod, "Plugin"):
                plugin_instance = mod.Plugin(self)
                self.plugins[name] = plugin_instance
                target_win = getattr(plugin_instance, "shell", getattr(plugin_instance, "window", getattr(plugin_instance, "monitor", None)))
                target_layer = getattr(plugin_instance, "layer", "overlay")
                if target_win:
                    self.apply_global_native_flags(target_win, is_overlay=(target_layer == "overlay"))
        except Exception as e:
            print(f"ktools: {name} failed to import: {e}")

    def reload_all(self, on_done=None):
        self.is_reloading = True
        self._menu_dirty = True
        print("\nktools: --- reload start ---")

        for p in list(self.plugins.values()):
            try:
                if hasattr(p, "unload"):
                    p.unload()
            except Exception:
                pass
            try:
                target_win = getattr(p, "shell", getattr(p, "window", getattr(p, "monitor", None)))
                if target_win:
                    try:
                        if hasattr(target_win, "anim_group") and target_win.anim_group:
                            target_win.anim_group.stop()
                        if hasattr(target_win, "desktop_anim_group") and target_win.desktop_anim_group:
                            target_win.desktop_anim_group.stop()
                        target_win.hide()
                        target_win.close()
                        target_win.deleteLater()
                    except Exception:
                        pass
            except Exception:
                pass
        self.plugins.clear()

        for key in list(sys.modules.keys()):
            if key.startswith("ktools_plugins."):
                del sys.modules[key]

        app = QApplication.instance()
        if app:
            app.sendPostedEvents(None, int(QEvent.Type.DeferredDelete))
            app.processEvents()

        def finish_callback():
            self._finish_reload()
            if callable(on_done):
                on_done()

        missing = self.dep_mgr.get_missing_plugin_dependencies()
        if missing or self.dep_mgr.is_installing:
            if missing:
                print(f"ktools: missing dependencies: {missing}")
            self.dep_mgr.install_packages(missing, on_done=finish_callback)
            return

        finish_callback()

    def _finish_reload(self):
        self.load_plugins()
        if hasattr(self, "hotkey_mgr"):
            try:
                self.hotkey_mgr.reload()
            except Exception:
                try:
                    self.hotkey_mgr.unload()
                    self.hotkey_mgr = HotkeyManager(self)
                    self.hotkey_mgr.load()
                except Exception:
                    pass
        self.refresh_menu()
        if hasattr(self, "manager"):
            self.manager._repo_dirty = True
            self.manager._deps_dirty = True
            self.manager._updates_dirty = True
            self.manager._hotkeys_dirty = True
            self.manager.refresh_list()
            self.manager.refresh_update_indicators()
            if self.manager.isVisible():
                idx = self.manager.content_area.currentIndex()
                self.manager._flush_main_tab_data(idx)

        self.is_reloading = False

        app = QApplication.instance()
        if app:
            app.sendPostedEvents(None, int(QEvent.Type.DeferredDelete))
            app.processEvents()

        gc.collect()
        print(f"ktools: objects in memory: {len(gc.get_objects())}")

        print(f"ktools: reload finished. plugins: {len(self.plugins)}")
        self.notify("plugins reloaded")

    def notify(self, text):
        toast = KToast(text, self.active_toasts)

        primary = QApplication.primaryScreen()
        screen = primary.availableGeometry() if primary else None
        start_x = (screen.x() + (screen.width() - toast.width()) // 2) if screen else ((1920 - toast.width()) // 2)
        start_y = (screen.y() + screen.height()) if screen else 1080
        toast.move(start_x, start_y)
        toast.show()

        self.active_toasts.insert(0, toast)

        QTimer.singleShot(10, lambda t=toast: t._apply_native_flags() if (t is not None and not isdeleted(t)) else None)
        self.rearrange_toasts()
        QTimer.singleShot(4000, toast.hide_anim)
        toast.destroyed.connect(self.rearrange_toasts)

    def rearrange_toasts(self, *args):
        for i, toast in enumerate(self.active_toasts):
            try:
                toast.update_position(i)
            except RuntimeError:
                pass

    def toggle_plugin(self, plugin_name):
        t0 = perf_now()
        target_win = None
        target_layer = "overlay"

        if plugin_name == "kmanager":
            target_win = self.manager
            target_layer = "overlay"
        else:
            p = self.plugins.get(plugin_name)
            if p:
                target_win = getattr(p, "shell", getattr(p, "window", getattr(p, "monitor", None)))
                target_layer = getattr(p, "layer", "overlay")

        if not target_win:
            return

        is_hiding = getattr(target_win, "is_hiding", False)
        is_visible = target_win.isVisible() and not is_hiding
        if is_visible and hasattr(target_win, "windowOpacity"):
            is_visible = target_win.windowOpacity() > 0.05

        if is_visible:
            if hasattr(target_win, "hide_anim"):
                target_win.hide_anim()
            else:
                target_win.hide()
        else:
            is_ov = (target_layer == "overlay")
            closed_other = self.request_show(plugin_name) if is_ov else False
            delay = 120 if closed_other else 0
            if delay > 0:
                QTimer.singleShot(delay, lambda w=target_win, ov=is_ov: self._execute_show(w, is_overlay=ov) if (w is not None and not isdeleted(w)) else None)
            else:
                self._execute_show(target_win, is_overlay=is_ov)
        perf_log(f"ktools.toggle_plugin({plugin_name})", t0, threshold_ms=4.0)

    def request_show(self, plugin_name):
        self.is_switching = True
        QTimer.singleShot(400, self._release_switching)

        if NSWorkspace is not None:
            try:
                ws = NSWorkspace.sharedWorkspace()
                active = ws.frontmostApplication()
                if active and active.processIdentifier() != os.getpid():
                    self.last_active_app = active
            except Exception:
                pass

        closed_other = False
        for name, plugin in self.plugins.items():
            if name == plugin_name:
                continue
            layer = getattr(plugin, "layer", "overlay")
            if layer == "overlay":
                win = getattr(plugin, "shell", getattr(plugin, "window", getattr(plugin, "monitor", None)))
                if win and win.isVisible():
                    if hasattr(win, "hide_anim"):
                        win.hide_anim()
                    else:
                        win.hide()
                    closed_other = True

        if plugin_name != "kmanager" and hasattr(self, "manager") and self.manager.isVisible():
            if hasattr(self.manager, "hide_anim"):
                self.manager.hide_anim()
            else:
                self.manager.hide()
            closed_other = True

        return closed_other

    def _execute_show(self, target_win, is_overlay=True):
        if is_overlay:
            try:
                screen = QGuiApplication.screenAt(QCursor.pos())
                if not screen:
                    screen = QApplication.primaryScreen()
                screen_geo = screen.availableGeometry()

                if getattr(target_win, "auto_center", True):
                    target_x = screen_geo.center().x() - int(target_win.width() / 2)
                    target_y = screen_geo.center().y() - int(target_win.height() / 2)

                    y_offset = -24
                    if hasattr(target_win, "start_pos") and hasattr(target_win, "end_pos"):
                        y_offset = target_win.start_pos.y() - target_win.end_pos.y()

                    target_win.end_pos = QPoint(target_x, target_y)
                    target_win.start_pos = QPoint(target_x, target_y + y_offset)
                    if not target_win.isVisible():
                        target_win.move(target_win.start_pos)
            except Exception as e:
                print(f"ktools: failed to auto-center overlay: {e}")

        if hasattr(target_win, "show_anim"):
            target_win.show_anim()
        else:
            target_win.show()

        target_win.raise_()
        target_win.activateWindow()

        try:
            self.apply_global_native_flags(target_win, is_overlay=is_overlay)
        except Exception:
            pass

    def _release_switching(self):
        self.is_switching = False

    def apply_global_native_flags(self, window, retries=10, is_overlay=False):
        try:
            win_id = int(window.winId())
            ns_win = get_ns_window(window)
            if ns_win:
                behavior = (
                    NSWindowCollectionBehaviorStationary |
                    NSWindowCollectionBehaviorIgnoresCycle |
                    NSWindowCollectionBehaviorFullScreenAuxiliary
                )
                state_key = (win_id, bool(is_overlay))
                if is_overlay:
                    behavior |= NSWindowCollectionBehaviorMoveToActiveSpace
                    if getattr(window, "_native_overlay_configured", None) != state_key:
                        ns_win.setCollectionBehavior_(behavior)
                        ns_win.setLevel_(NSStatusWindowLevel + 1)
                        ns_win.setHidesOnDeactivate_(False)
                        window._native_overlay_configured = state_key
                    if window.isVisible():
                        if NSApplication is not None:
                            app = NSApplication.sharedApplication()
                            if app:
                                app.activateIgnoringOtherApps_(True)
                        ns_win.makeKeyAndOrderFront_(None)
                        window.activateWindow()
                else:
                    if getattr(window, "_native_overlay_configured", None) != state_key:
                        behavior |= NSWindowCollectionBehaviorCanJoinAllSpaces
                        ns_win.setCollectionBehavior_(behavior)
                        ns_win.setLevel_(-2147483601)
                        ns_win.setHidesOnDeactivate_(False)
                        ns_win.orderBack_(None)
                        window._native_overlay_configured = state_key

                apply_liquid_glass(window, radius=24.0)
            else:
                if retries > 0:
                    QTimer.singleShot(20, lambda: self.apply_global_native_flags(window, retries - 1, is_overlay))
        except Exception as e:
            print(f"ktools: failed to apply native flags: {e}")

    def _app_has_windows_on_current_space(self, pid):
        if Quartz is None:
            return True
        try:
            options = Quartz.kCGWindowListOptionOnScreenOnly | Quartz.kCGWindowListExcludeDesktopElements
            window_list = Quartz.CGWindowListCopyWindowInfo(options, Quartz.kCGNullWindowID)
            for window in window_list:
                if window.get(Quartz.kCGWindowOwnerPID) == pid:
                    if window.get(Quartz.kCGWindowLayer, 0) == 0:
                        return True
            return False
        except Exception:
            return True

    def restore_focus(self):
        if self.is_switching:
            return

        if getattr(self, "skip_focus_restore", False):
            self.skip_focus_restore = False
            self.last_active_app = None
            return

        if self.last_active_app and NSWorkspace is not None:
            try:
                ws = NSWorkspace.sharedWorkspace()
                curr_app = ws.frontmostApplication()
                if curr_app and curr_app.processIdentifier() == os.getpid():
                    pid = self.last_active_app.processIdentifier()

                    if self._app_has_windows_on_current_space(pid):
                        self.last_active_app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
                    else:
                        for app in ws.runningApplications():
                            if app.bundleIdentifier() == "com.apple.finder":
                                app.activateWithOptions_(NSApplicationActivateIgnoringOtherApps)
                                break

                    self.last_active_app = None
            except Exception:
                pass

    def reset_switching(self):
        self.is_switching = False

    def get_plugins_info(self):
        info_list = []
        if not os.path.exists(PLUGINS_DIR):
            return info_list

        for name in os.listdir(PLUGINS_DIR):
            if name.startswith(".") or name == "__MACOSX":
                continue
            plugin_path = os.path.join(PLUGINS_DIR, name)
            inf_path = os.path.join(plugin_path, "inf.json")
            if os.path.isfile(inf_path):
                try:
                    with open(inf_path, "r", encoding="utf-8") as f:
                        d = json.load(f)
                        info_list.append({
                            "id": name,
                            "name": d.get("name", name),
                            "author": d.get("author", "unknown"),
                            "version": d.get("version", "1.0.0"),
                            "ktools_v": d.get("ktools_version", "1.0.0"),
                            "desc": d.get("description", "no description"),
                            "readme": d.get("readme", ""),
                            "preview": d.get("preview", ""),
                            "screenshots": d.get("screenshots", []),
                            "deps": d.get("dependencies", []),
                            "settings": d.get("settings", []),
                            "dir": plugin_path
                        })
                except Exception:
                    continue
        return info_list

    def remove_plugin(self, plugin_id):
        print(f"ktools: attempting to remove plugin: {plugin_id}")

        if plugin_id in self.plugins:
            try:
                p_inst = self.plugins[plugin_id]
                if hasattr(p_inst, "unload"):
                    p_inst.unload()
                del self.plugins[plugin_id]
                mod_name = f"ktools_plugins.{plugin_id}"
                for loaded_k in list(sys.modules.keys()):
                    if loaded_k == mod_name or loaded_k.startswith(mod_name + "."):
                        del sys.modules[loaded_k]
            except Exception as e:
                print(f"ktools: error unloading before removal: {e}")

        p_dir = os.path.join(PLUGINS_DIR, plugin_id)
        if not os.path.exists(p_dir):
            if os.path.isdir(PLUGINS_DIR):
                for entry in os.listdir(PLUGINS_DIR):
                    if entry.startswith(".") or entry == "__MACOSX":
                        continue
                    edir = os.path.join(PLUGINS_DIR, entry)
                    if not os.path.isdir(edir):
                        continue
                    inf_p = os.path.join(edir, "inf.json")
                    if os.path.isfile(inf_p):
                        try:
                            with open(inf_p, "r", encoding="utf-8") as f:
                                d = json.load(f)
                                if d.get("id") == plugin_id or d.get("name") == plugin_id:
                                    p_dir = edir
                                    break
                        except Exception:
                            pass

        if os.path.exists(p_dir):
            try:
                shutil.rmtree(p_dir)
                print(f"ktools files for {plugin_id} deleted")
            except Exception as e:
                self.notify(f"file error: {e}")
                return

        self._menu_dirty = True
        self.notify(f"plugin {plugin_id} removed")
        self.dep_mgr.cleanup_unused(async_exec=True)
        self.reload_all()

    def add_log(self, message):
        if hasattr(self, "manager") and self.manager and hasattr(self.manager, "add_log"):
            self.manager.add_log(message)
        else:
            print(f"ktools: {message}")

    def isolate_plugin_crash(self, plugin_id, error_msg):
        print(f"ktools: isolating crash in plugin {plugin_id}")
        if plugin_id in self.plugins:
            try:
                p_inst = self.plugins[plugin_id]
                target_win = getattr(p_inst, "shell", getattr(p_inst, "window", getattr(p_inst, "monitor", None)))
                if target_win:
                    target_win.hide()
                    target_win.deleteLater()
                if hasattr(p_inst, "unload"):
                    p_inst.unload()
                del self.plugins[plugin_id]
                mod_name = f"ktools_plugins.{plugin_id}"
                for loaded_k in list(sys.modules.keys()):
                    if loaded_k == mod_name or loaded_k.startswith(mod_name + "."):
                        del sys.modules[loaded_k]
            except Exception as e:
                print(f"ktools: error during crash isolation of {plugin_id}: {e}")

        self._menu_dirty = True
        self.notify(f"plugin {plugin_id} crashed!\ncheck logs. it was unloaded.")
        self.add_log(f"CRASH ISOLATED: {plugin_id}\n{error_msg}")
        self.refresh_menu()

    def run(self):
        sys.exit(self.app.exec())
