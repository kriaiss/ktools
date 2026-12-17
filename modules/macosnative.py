import os
from PyQt6.QtCore import QEasingCurve, QObject, QParallelAnimationGroup, QPoint, QPropertyAnimation, QTimer, pyqtSignal
from PyQt6.QtWidgets import QMenu
from modules.thememan import get_is_dark_mode

FORCE_LEGACY_BLUR = False

try:
    import AppKit
    from AppKit import (
        NSBundle, NSApplication, NSWorkspace, NSStatusWindowLevel,
        NSWindowCollectionBehaviorCanJoinAllSpaces,
        NSWindowCollectionBehaviorMoveToActiveSpace,
        NSWindowCollectionBehaviorStationary,
        NSWindowCollectionBehaviorIgnoresCycle,
        NSWindowCollectionBehaviorFullScreenAuxiliary,
        NSApplicationActivateIgnoringOtherApps,
        NSApplicationActivateAllWindows,
        NSUserDefaults,
        NSViewWidthSizable,
        NSViewHeightSizable,
        NSWindowBelow,
        NSColor,
        NSAppearance,
        NSAppearanceNameVibrantDark,
        NSAppearanceNameVibrantLight,
        NSVisualEffectView,
        NSVisualEffectBlendingModeBehindWindow,
        NSVisualEffectStateActive,
    )
    from Foundation import NSObject
    import objc

    info = NSBundle.mainBundle().infoDictionary()
    if info:
        info["LSUIElement"] = "1"
    HAS_NATIVE_APPKIT = True
except Exception as e:
    AppKit = None
    NSBundle = None
    NSApplication = None
    NSWorkspace = None
    NSStatusWindowLevel = 25
    NSWindowCollectionBehaviorCanJoinAllSpaces = 1
    NSWindowCollectionBehaviorMoveToActiveSpace = 2
    NSWindowCollectionBehaviorStationary = 16
    NSWindowCollectionBehaviorIgnoresCycle = 64
    NSWindowCollectionBehaviorFullScreenAuxiliary = 256
    NSApplicationActivateIgnoringOtherApps = 2
    NSApplicationActivateAllWindows = 1
    NSUserDefaults = None
    NSObject = object
    objc = None
    HAS_NATIVE_APPKIT = False
    print(f"ktools: Failed to load AppKit bindings - {e}")


if HAS_NATIVE_APPKIT and objc is not None:
    try:
        KToolsNotificationObserver = objc.lookUpClass("KToolsNotificationObserver")
    except objc.nosuchclass_error:
        class KToolsNotificationObserver(NSObject):
            def initWithKtools_(self, ktools_instance):
                self = objc.super(KToolsNotificationObserver, self).init()
                if self is None:
                    return None
                self.ktools = ktools_instance
                return self

            def onScreenParametersChanged_(self, notification):
                if hasattr(self, "ktools") and self.ktools:
                    self.ktools._schedule_screen_reconfiguration()

            def updateSystemTheme_(self, notification):
                if hasattr(self, "ktools") and self.ktools:
                    self.ktools.update_theme()
                    QTimer.singleShot(80, self.ktools.update_theme)
else:
    class KToolsNotificationObserver:
        @classmethod
        def alloc(cls):
            return cls()

        def initWithKtools_(self, ktools_instance):
            self.ktools = ktools_instance
            return self


def get_ns_window(widget):
    if not HAS_NATIVE_APPKIT or objc is None or widget is None:
        return None
    try:
        view_ptr = int(widget.winId())
        ns_view = objc.objc_object(c_void_p=view_ptr)
        return ns_view.window()
    except Exception:
        return None


def apply_liquid_glass(window, radius=24.0, force=False):
    if not HAS_NATIVE_APPKIT or AppKit is None or window is None:
        return
    is_menu = isinstance(window, QMenu)
    if not force and not is_menu and getattr(window, "_glass_applied", False):
        return
    try:
        ns_win = get_ns_window(window)
        if not ns_win:
            return
        qt_view = ns_win.contentView()
        if not qt_view:
            return
        theme_frame = qt_view.superview()
        target_rect = theme_frame.bounds() if theme_frame else qt_view.bounds()
        is_dark = get_is_dark_mode()
        target_app = NSAppearance.appearanceNamed_(
            NSAppearanceNameVibrantDark if is_dark else NSAppearanceNameVibrantLight
        )
        ns_win.setAppearance_(target_app)
        ns_win.setOpaque_(False)
        ns_win.setBackgroundColor_(NSColor.clearColor())

        cached_view = getattr(window, "_glass_view", None)
        if cached_view is not None and cached_view.superview() is not None:
            cached_view.setAppearance_(target_app)
            if hasattr(cached_view, "setFrame_"):
                cached_view.setFrame_(target_rect)
            if hasattr(cached_view, "setCornerRadius_"):
                cached_view.setCornerRadius_(radius)
            if cached_view.layer():
                cached_view.layer().setCornerRadius_(radius)
                cached_view.layer().setMasksToBounds_(True)
            cached_view.setNeedsDisplay_(True)
            window._glass_is_dark = is_dark
            window._glass_radius = radius
            window._glass_applied = True
            return

        if theme_frame:
            theme_frame.setWantsLayer_(True)
        qt_view.setWantsLayer_(True)

        check_views = list(qt_view.subviews())
        if theme_frame:
            check_views = list(theme_frame.subviews()) + check_views
        for subview in check_views:
            cname = subview.className()
            if cname in ("NSGlassEffectView", "NSVisualEffectView"):
                subview.setAppearance_(target_app)
                if hasattr(subview, "setFrame_"):
                    subview.setFrame_(target_rect)
                if hasattr(subview, "setCornerRadius_"):
                    subview.setCornerRadius_(radius)
                if subview.layer():
                    subview.layer().setCornerRadius_(radius)
                    subview.layer().setMasksToBounds_(True)
                subview.setNeedsDisplay_(True)
                window._glass_view = subview
                window._glass_is_dark = is_dark
                window._glass_radius = radius
                window._glass_applied = True
                return

        use_legacy_blur = FORCE_LEGACY_BLUR or os.environ.get("KTOOLS_LEGACY_BLUR", "") == "1"
        effect_view = None
        if not use_legacy_blur and hasattr(AppKit, "NSGlassEffectView"):
            try:
                effect_view = AppKit.NSGlassEffectView.alloc().initWithFrame_(target_rect)
                effect_view.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
                effect_view.setAppearance_(target_app)
                style = getattr(AppKit, "NSGlassEffectViewStyleRegular", 0)
                if hasattr(effect_view, "setStyle_"):
                    effect_view.setStyle_(style)
                if hasattr(effect_view, "setCornerRadius_"):
                    effect_view.setCornerRadius_(radius)
                effect_view.setWantsLayer_(True)
                if effect_view.layer():
                    effect_view.layer().setCornerRadius_(radius)
                    effect_view.layer().setMasksToBounds_(True)
            except Exception:
                effect_view = None

        if effect_view is None:
            effect_view = NSVisualEffectView.alloc().initWithFrame_(target_rect)
            effect_view.setAutoresizingMask_(NSViewWidthSizable | NSViewHeightSizable)
            effect_view.setAppearance_(target_app)
            effect_view.setBlendingMode_(NSVisualEffectBlendingModeBehindWindow)
            effect_view.setMaterial_(13)
            effect_view.setState_(NSVisualEffectStateActive)
            effect_view.setWantsLayer_(True)
            if effect_view.layer():
                effect_view.layer().setCornerRadius_(radius)
                effect_view.layer().setMasksToBounds_(True)

        if theme_frame:
            theme_frame.addSubview_positioned_relativeTo_(effect_view, NSWindowBelow, qt_view)
        else:
            rel = qt_view.subviews()[0] if qt_view.subviews() else None
            qt_view.addSubview_positioned_relativeTo_(effect_view, NSWindowBelow, rel)

        window._glass_view = effect_view
        window._glass_is_dark = is_dark
        window._glass_radius = radius
        window._glass_applied = True
    except Exception as e:
        print(f"ktools: failed to apply liquid glass: {e}")


class NativeAnimPropProxy(QPropertyAnimation):
    def __init__(self, owner, prop=b"pos", duration_ms=180, curve=QEasingCurve.Type.OutCubic):
        super().__init__(owner, prop, owner)
        self.setDuration(int(duration_ms))
        self.setEasingCurve(curve)


class NativeAnimGroupProxy(QParallelAnimationGroup):
    def __init__(self, widget):
        super().__init__(widget)
        self._widget = widget
        self._pos_anim = QPropertyAnimation(widget, b"pos", self)
        self._opacity_anim = QPropertyAnimation(widget, b"windowOpacity", self)
        self.addAnimation(self._pos_anim)
        self.addAnimation(self._opacity_anim)
        self._on_finished_cb = None
        self.finished.connect(self._handle_finished)

    def _handle_finished(self):
        cb = self._on_finished_cb
        self._on_finished_cb = None
        if callable(cb):
            cb()

    def stop(self, sync_qt=True):
        if self.state() == QParallelAnimationGroup.State.Running:
            super().stop()
        return self._widget.pos(), float(self._widget.windowOpacity())

    def has_live_alpha(self):
        return False

    def current_interpolated(self):
        return self._widget.pos(), float(self._widget.windowOpacity())

    def animate(self, target_pos, target_alpha, duration_ms=180, curve=QEasingCurve.Type.OutCubic, start_pos=None, start_alpha=None, on_finished=None):
        if self.state() == QParallelAnimationGroup.State.Running:
            super().stop()
        s_pos = self._widget.pos() if start_pos is None else QPoint(start_pos)
        s_alpha = float(self._widget.windowOpacity()) if start_alpha is None else float(start_alpha)
        dur = max(1, int(duration_ms))
        for anim in (self._pos_anim, self._opacity_anim):
            anim.setDuration(dur)
            anim.setEasingCurve(curve)
        self._pos_anim.setStartValue(s_pos)
        self._pos_anim.setEndValue(QPoint(target_pos))
        self._opacity_anim.setStartValue(s_alpha)
        self._opacity_anim.setEndValue(float(target_alpha))
        self._on_finished_cb = on_finished
        self.start()
