import ctypes
import json
import os
import time
from PyQt6.QtCore import QObject, Qt, pyqtSignal
import Quartz
from AppKit import NSEvent, NSKeyDownMask
from modules.initiator import BASE_DIR, PLUGINS_DIR

KEYCODE_TO_KEY = {
    0: "a", 1: "s", 2: "d", 3: "f", 4: "h", 5: "g", 6: "z", 7: "x",
    8: "c", 9: "v", 10: "section", 11: "b", 12: "q", 13: "w", 14: "e", 15: "r",
    16: "y", 17: "t", 18: "1", 19: "2", 20: "3", 21: "4", 22: "6",
    23: "5", 24: "=", 25: "9", 26: "7", 27: "-", 28: "8", 29: "0",
    30: "]", 31: "o", 32: "u", 33: "[", 34: "i", 35: "p", 36: "return",
    37: "l", 38: "j", 39: "'", 40: "k", 41: ";", 42: "\\", 43: ",",
    44: "/", 45: "n", 46: "m", 47: ".", 48: "tab", 49: "space",
    50: "`", 51: "backspace", 53: "escape",
    65: ".", 67: "*", 69: "+", 75: "/", 76: "return", 78: "-", 81: "=",
    82: "0", 83: "1", 84: "2", 85: "3", 86: "4", 87: "5", 88: "6", 89: "7", 91: "8", 92: "9",
    96: "f5", 97: "f6", 98: "f7", 99: "f3", 100: "f8", 101: "f9",
    103: "f11", 109: "f10", 111: "f12", 118: "f4", 120: "f2", 122: "f1",
    115: "home", 116: "pageup", 117: "delete", 119: "end", 121: "pagedown",
    123: "left", 124: "right", 125: "down", 126: "up",
}

KEY_ALIASES = {
    "enter": "return",
    "esc": "escape",
    "spc": "space",
    "del": "delete",
    "bs": "backspace",
    "tilde": "`",
    "grave": "`",
    "~": "`",
    "plus": "=",
    "+": "=",
    "equal": "=",
    "equals": "=",
    "minus": "-",
    "backslash": "\\",
    "slash": "/",
    "comma": ",",
    "period": ".",
    "dot": ".",
    "semicolon": ";",
    "quote": "'",
}

KEY_TO_KEYCODE = {v: k for k, v in KEYCODE_TO_KEY.items()}
KEY_TO_KEYCODE.update({
    "enter": 36,
    "esc": 53,
    "spc": 49,
    "bs": 51,
    "backspace": 51,
    "delete": 117,
    "del": 117,
    "tilde": 50,
    "grave": 50,
    "~": 50,
    "backslash": 42,
    "slash": 44,
    "minus": 27,
    "equal": 24,
    "equals": 24,
    "plus": 24,
    "+": 24,
    "comma": 43,
    "period": 47,
    "dot": 47,
    "semicolon": 41,
    "quote": 39,
    "bracketleft": 33,
    "bracketright": 30,
})

MOD_MASKS = {
    "cmd": Quartz.kCGEventFlagMaskCommand,
    "opt": Quartz.kCGEventFlagMaskAlternate,
    "ctrl": Quartz.kCGEventFlagMaskControl,
    "shift": Quartz.kCGEventFlagMaskShift,
}

ALL_MODS_MASK = (
    Quartz.kCGEventFlagMaskCommand |
    Quartz.kCGEventFlagMaskAlternate |
    Quartz.kCGEventFlagMaskControl |
    Quartz.kCGEventFlagMaskShift
)


def parse_hotkey(hotkey_str):
    if not hotkey_str or not str(hotkey_str).strip():
        return set(), None, ""
    s = str(hotkey_str).strip().lower()
    for sym, word in [("⌘", " cmd "), ("⌥", " opt "), ("⌃", " ctrl "), ("⇧", " shift ")]:
        s = s.replace(sym, word)
    raw_parts = [p.strip() for p in s.replace("+", " ").split() if p.strip()]
    mods = set()
    key = None
    for p in raw_parts:
        if p in ("cmd", "command", "meta"):
            mods.add("cmd")
        elif p in ("opt", "option", "alt"):
            mods.add("opt")
        elif p in ("ctrl", "control"):
            mods.add("ctrl")
        elif p in ("shift",):
            mods.add("shift")
        else:
            key = p
    if key:
        key = KEY_ALIASES.get(key, key)
    sorted_mods = [m for m in ("ctrl", "opt", "shift", "cmd") if m in mods]
    norm = "+".join(sorted_mods + ([key] if key else []))
    return mods, key, norm


def normalize_hotkey(hotkey_str):
    _, _, norm = parse_hotkey(hotkey_str)
    return norm


def format_display_hotkey(hotkey_str):
    mods, key, _ = parse_hotkey(hotkey_str)
    if not key and not mods:
        return "none"
    disp = ""
    if "ctrl" in mods:
        disp += "⌃"
    if "opt" in mods:
        disp += "⌥"
    if "shift" in mods:
        disp += "⇧"
    if "cmd" in mods:
        disp += "⌘"
    key_disp_map = {
        "space": "Space", "return": "Return", "escape": "Esc", "tab": "Tab",
        "backspace": "⌫", "delete": "⌦", "up": "↑", "down": "↓", "left": "←", "right": "→"
    }
    if key in key_disp_map:
        key_disp = key_disp_map[key]
    elif key:
        key_disp = key.upper()
    else:
        key_disp = ""
    return disp + key_disp


def hotkey_to_code_and_mask(hotkey_str):
    mods, key, _ = parse_hotkey(hotkey_str)
    if not key:
        return None, 0
    kc = KEY_TO_KEYCODE.get(key)
    if kc is None:
        return None, 0
    mask = 0
    for m in mods:
        mask |= MOD_MASKS.get(m, 0)
    return kc, mask


def code_and_mask_to_hotkey(keycode, mask):
    key = KEYCODE_TO_KEY.get(keycode)
    if not key:
        return ""
    key = KEY_ALIASES.get(key, key)
    mods = []
    if mask & Quartz.kCGEventFlagMaskControl:
        mods.append("ctrl")
    if mask & Quartz.kCGEventFlagMaskAlternate:
        mods.append("opt")
    if mask & Quartz.kCGEventFlagMaskShift:
        mods.append("shift")
    if mask & Quartz.kCGEventFlagMaskCommand:
        mods.append("cmd")
    return "+".join(mods + [key])


class HotkeyManager(QObject):
    sig_trigger = pyqtSignal(object)

    def __init__(self, ktools):
        super().__init__()
        self.ktools = ktools
        self.config_path = os.path.join(BASE_DIR, "hotkeys.json")
        self.items = {}
        self.user_overrides = {}
        self.active_bindings = {}
        self.conflicts = {}
        self.is_recording = False
        self.tap = None
        self.runLoopSource = None
        self.global_monitor = None
        self.local_monitor = None
        self._tap_callback_ref = None
        self._tap_callback_fn = None
        self._cg_lib = None
        self._cf_lib = None
        self._common_modes = None
        self._last_trigger_time = {}
        self.sig_trigger.connect(self._execute_callback)

    def _get_native_tap_libs(self):
        if self._cg_lib and self._cf_lib and self._common_modes:
            return self._cg_lib, self._cf_lib, self._common_modes
        try:
            cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
            cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")

            cg.CGEventTapCreate.argtypes = [ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint64, ctypes.c_void_p, ctypes.c_void_p]
            cg.CGEventTapCreate.restype = ctypes.c_void_p
            cg.CGEventTapEnable.argtypes = [ctypes.c_void_p, ctypes.c_bool]
            cg.CGEventTapEnable.restype = None
            cg.CGEventGetFlags.argtypes = [ctypes.c_void_p]
            cg.CGEventGetFlags.restype = ctypes.c_uint64
            cg.CGEventGetIntegerValueField.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            cg.CGEventGetIntegerValueField.restype = ctypes.c_int64

            cf.CFMachPortCreateRunLoopSource.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long]
            cf.CFMachPortCreateRunLoopSource.restype = ctypes.c_void_p
            cf.CFMachPortInvalidate.argtypes = [ctypes.c_void_p]
            cf.CFMachPortInvalidate.restype = None
            cf.CFRunLoopGetMain.argtypes = []
            cf.CFRunLoopGetMain.restype = ctypes.c_void_p
            cf.CFRunLoopAddSource.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
            cf.CFRunLoopAddSource.restype = None
            cf.CFRunLoopRemoveSource.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
            cf.CFRunLoopRemoveSource.restype = None
            cf.CFRelease.argtypes = [ctypes.c_void_p]
            cf.CFRelease.restype = None

            common_modes = ctypes.c_void_p.in_dll(cf, "kCFRunLoopCommonModes").value
            if not common_modes:
                return None, None, None

            self._cg_lib = cg
            self._cf_lib = cf
            self._common_modes = common_modes
            return cg, cf, common_modes
        except Exception:
            return None, None, None

    def _execute_callback(self, cb):
        try:
            cb()
        except Exception as e:
            print(f"ktools: hotkey callback execution error: {e}")

    def load(self):
        self._load_user_overrides()
        self._discover_plugin_hotkeys()
        self._rebuild_bindings()
        self._check_and_notify_conflicts()
        self._setup_event_tap()

    def reload(self):
        self._load_user_overrides()
        self._discover_plugin_hotkeys()
        self._rebuild_bindings()
        self._check_and_notify_conflicts()
        self._setup_event_tap()

    def _load_user_overrides(self):
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        self.user_overrides = data
                    else:
                        self.user_overrides = {}
            except Exception as e:
                print(f"ktools: failed to load hotkeys.json: {e}")
                self.user_overrides = {}
        else:
            self.user_overrides = {}

    def _save_user_overrides(self):
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self.user_overrides, f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"ktools: failed to save hotkeys.json: {e}")

    def _discover_plugin_hotkeys(self):
        if not os.path.exists(PLUGINS_DIR):
            return

        new_items = {}
        for plugin_name in os.listdir(PLUGINS_DIR):
            if plugin_name.startswith(".") or plugin_name == "__MACOSX":
                continue
            p_dir = os.path.join(PLUGINS_DIR, plugin_name)
            if not os.path.isdir(p_dir):
                continue
            inf_path = os.path.join(p_dir, "inf.json")
            if not os.path.exists(inf_path):
                continue

            try:
                with open(inf_path, "r", encoding="utf-8") as f:
                    meta = json.load(f)
            except Exception:
                continue

            raw_hotkeys = meta.get("hotkeys", {})
            if not raw_hotkeys and "keybinds" in meta:
                raw_hotkeys = meta.get("keybinds", {})

            for action_id, info in raw_hotkeys.items():
                if not isinstance(info, dict):
                    continue

                full_key = f"{plugin_name}.{action_id}"
                label = info.get("label", action_id)
                callback_name = info.get("callback", action_id)

                default_hk = ""
                if "hotkey" in info:
                    default_hk = normalize_hotkey(info["hotkey"])
                elif "keycode" in info:
                    kc = info.get("keycode")
                    raw_mods = info.get("modifiers", 0)
                    default_hk = code_and_mask_to_hotkey(kc, raw_mods)

                current_hk = self.user_overrides.get(full_key, default_hk)

                new_items[full_key] = {
                    "plugin_name": plugin_name,
                    "action_id": action_id,
                    "key": full_key,
                    "label": label,
                    "callback": callback_name,
                    "default_hotkey": default_hk,
                    "current_hotkey": current_hk,
                }

            if not raw_hotkeys and hasattr(self.ktools, "plugins") and plugin_name in self.ktools.plugins:
                p_inst = self.ktools.plugins[plugin_name]
                if hasattr(p_inst, "toggle"):
                    toggle_key = f"{plugin_name}.toggle_{plugin_name}"
                    if toggle_key not in new_items:
                        def_hk = ""
                        curr_hk = self.user_overrides.get(toggle_key, def_hk)
                        new_items[toggle_key] = {
                            "plugin_name": plugin_name,
                            "action_id": f"toggle_{plugin_name}",
                            "key": toggle_key,
                            "label": f"toggle {plugin_name}",
                            "callback": f"toggle_{plugin_name}",
                            "default_hotkey": def_hk,
                            "current_hotkey": curr_hk,
                        }

        mgr_key = "kmanager.toggle_manager"
        mgr_current = self.user_overrides.get(mgr_key, "")
        new_items[mgr_key] = {
            "plugin_name": "kmanager",
            "action_id": "toggle_manager",
            "key": mgr_key,
            "label": "open plugin manager",
            "callback": "toggle_manager",
            "default_hotkey": "",
            "current_hotkey": mgr_current,
        }

        self.items = new_items

    def _rebuild_bindings(self):
        self.active_bindings = {}
        hotkey_groups = {}

        for full_key, item in self.items.items():
            current_hk = item["current_hotkey"]
            if current_hk:
                hotkey_groups.setdefault(current_hk, []).append(item)
                kc, mask = hotkey_to_code_and_mask(current_hk)
                if kc is not None:
                    self.active_bindings.setdefault((kc, mask), []).append(item)
                    if kc == 36:
                        self.active_bindings.setdefault((76, mask), []).append(item)
                    elif kc == 76:
                        self.active_bindings.setdefault((36, mask), []).append(item)

        new_conflicts = {}
        for hk, group in hotkey_groups.items():
            if len(group) > 1:
                new_conflicts[hk] = group
        self.conflicts = new_conflicts

    def _check_and_notify_conflicts(self):
        if not self.conflicts:
            return
        details = []
        for hk, items in self.conflicts.items():
            names = ", ".join(f"{it['plugin_name']}: {it['label']}" for it in items)
            details.append(f"{format_display_hotkey(hk)} ({names})")
        msg = f"hotkey conflict: {'; '.join(details)}"
        if hasattr(self.ktools, "notify"):
            self.ktools.notify(msg)
        print(f"ktools: {msg}")

    def _mark_ui_dirty(self):
        mgr = getattr(self.ktools, "manager", None)
        if mgr is not None and hasattr(mgr, "_hotkeys_dirty"):
            mgr._hotkeys_dirty = True

    def set_hotkey(self, plugin_name, action_id, new_hotkey_str):
        full_key = f"{plugin_name}.{action_id}"
        norm = normalize_hotkey(new_hotkey_str)
        if full_key in self.items:
            self.items[full_key]["current_hotkey"] = norm
        self.user_overrides[full_key] = norm
        self._save_user_overrides()
        self._rebuild_bindings()
        self._mark_ui_dirty()
        self._check_and_notify_conflicts()
        return self.conflicts

    def reset_hotkey(self, plugin_name, action_id):
        full_key = f"{plugin_name}.{action_id}"
        if full_key in self.user_overrides:
            del self.user_overrides[full_key]
            self._save_user_overrides()
        if full_key in self.items:
            self.items[full_key]["current_hotkey"] = self.items[full_key]["default_hotkey"]
        self._rebuild_bindings()
        self._mark_ui_dirty()
        self._check_and_notify_conflicts()

    def clear_hotkey(self, plugin_name, action_id):
        full_key = f"{plugin_name}.{action_id}"
        self.user_overrides[full_key] = ""
        self._save_user_overrides()
        if full_key in self.items:
            self.items[full_key]["current_hotkey"] = ""
        self._rebuild_bindings()
        self._mark_ui_dirty()
        self._check_and_notify_conflicts()

    def get_items(self):
        return list(self.items.values())

    def get_conflicts(self):
        return self.conflicts

    def is_item_conflicting(self, item):
        hk = item.get("current_hotkey", "")
        if not hk:
            return False
        return hk in self.conflicts

    def get_item_conflicts(self, item):
        hk = item.get("current_hotkey", "")
        if not hk or hk not in self.conflicts:
            return []
        return [other for other in self.conflicts[hk] if other["key"] != item["key"]]

    def key_event_to_hotkey(self, event):
        mods = set()
        native_mods = event.nativeModifiers()
        if native_mods:
            if native_mods & Quartz.kCGEventFlagMaskCommand:
                mods.add("cmd")
            if native_mods & Quartz.kCGEventFlagMaskAlternate:
                mods.add("opt")
            if native_mods & Quartz.kCGEventFlagMaskControl:
                mods.add("ctrl")
            if native_mods & Quartz.kCGEventFlagMaskShift:
                mods.add("shift")

        qmods = event.modifiers()
        if qmods & Qt.KeyboardModifier.ControlModifier:
            mods.add("cmd")
        if qmods & Qt.KeyboardModifier.AltModifier:
            mods.add("opt")
        if qmods & Qt.KeyboardModifier.MetaModifier:
            mods.add("ctrl")
        if qmods & Qt.KeyboardModifier.ShiftModifier:
            mods.add("shift")

        if event.key() in (Qt.Key.Key_Control, Qt.Key.Key_Shift, Qt.Key.Key_Alt, Qt.Key.Key_Meta):
            return ""

        native_kc = event.nativeVirtualKey()
        key_name = None
        if native_kc == 0:
            if event.key() == Qt.Key.Key_A or event.text().lower() == "a":
                key_name = "a"
        else:
            key_name = KEYCODE_TO_KEY.get(native_kc)

        if not key_name:
            qt_key = event.key()
            qt_map = {
                Qt.Key.Key_Space: "space",
                Qt.Key.Key_Return: "return",
                Qt.Key.Key_Enter: "return",
                Qt.Key.Key_Escape: "escape",
                Qt.Key.Key_Tab: "tab",
                Qt.Key.Key_Backspace: "backspace",
                Qt.Key.Key_Delete: "delete",
                Qt.Key.Key_Left: "left",
                Qt.Key.Key_Right: "right",
                Qt.Key.Key_Up: "up",
                Qt.Key.Key_Down: "down",
                Qt.Key.Key_Home: "home",
                Qt.Key.Key_End: "end",
                Qt.Key.Key_PageUp: "pageup",
                Qt.Key.Key_PageDown: "pagedown",
            }
            if qt_key in qt_map:
                key_name = qt_map[qt_key]
            elif Qt.Key.Key_F1 <= qt_key <= Qt.Key.Key_F12:
                f_idx = qt_key - Qt.Key.Key_F1 + 1
                key_name = f"f{f_idx}"
            elif Qt.Key.Key_A <= qt_key <= Qt.Key.Key_Z:
                key_name = chr(qt_key).lower()
            elif Qt.Key.Key_0 <= qt_key <= Qt.Key.Key_9:
                key_name = chr(qt_key)
            elif event.text().strip():
                key_name = event.text().strip().lower()

        if not key_name:
            return ""

        key_name = KEY_ALIASES.get(key_name, key_name)

        if not (mods & {"cmd", "opt", "ctrl"}) and not (key_name.startswith("f") and key_name[1:].isdigit()):
            return ""

        sorted_mods = [m for m in ("ctrl", "opt", "shift", "cmd") if m in mods]
        return "+".join(sorted_mods + [key_name])

    def trigger_action(self, item):
        key = item["key"]
        now = time.time()
        last = self._last_trigger_time.get(key, 0)
        if now - last < 0.15:
            return
        self._last_trigger_time[key] = now

        plugin_name = item["plugin_name"]
        cb_name = item["callback"]
        plugin = self.ktools.plugins.get(plugin_name)
        if plugin and hasattr(plugin, cb_name):
            cb = getattr(plugin, cb_name)
            self.sig_trigger.emit(cb)
        elif cb_name == f"toggle_{plugin_name}" and hasattr(self.ktools, "toggle_plugin"):
            self.sig_trigger.emit(lambda p=plugin_name: self.ktools.toggle_plugin(p))
        elif plugin_name == "kmanager" and hasattr(self.ktools, "toggle_plugin"):
            self.sig_trigger.emit(lambda: self.ktools.toggle_plugin("kmanager"))
        elif plugin_name == "kmanager" and hasattr(self.ktools, "manager"):
            self.sig_trigger.emit(self.ktools.manager.toggle)
        else:
            print(f"ktools: hotkey trigger failed for {plugin_name}.{cb_name} (plugin or callback not found)")

    def _setup_event_tap(self):
        if self.tap or self.global_monitor:
            return

        cg, cf, common_modes = self._get_native_tap_libs()
        if cg and cf and common_modes:
            tap_disabled_timeout = Quartz.kCGEventTapDisabledByTimeout
            tap_disabled_user = Quartz.kCGEventTapDisabledByUserInput
            ev_key_down = Quartz.kCGEventKeyDown
            kc_field = Quartz.kCGKeyboardEventKeycode

            def event_tap_callback(proxy, type_, event, refcon):
                try:
                    if type_ == tap_disabled_timeout or type_ == tap_disabled_user:
                        if self.tap:
                            cg.CGEventTapEnable(self.tap, True)
                        return event

                    if type_ == ev_key_down:
                        if self.is_recording or not event:
                            return event

                        flags = cg.CGEventGetFlags(event)
                        mask = flags & ALL_MODS_MASK
                        keycode = cg.CGEventGetIntegerValueField(event, kc_field)

                        lookup_key = (keycode, mask)
                        matched_items = self.active_bindings.get(lookup_key)
                        if matched_items:
                            for it in matched_items:
                                self.trigger_action(it)
                            return None
                except Exception:
                    pass
                return event

            cb_type = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)
            self._tap_callback_fn = event_tap_callback
            self._tap_callback_ref = cb_type(event_tap_callback)

            try:
                self.tap = cg.CGEventTapCreate(
                    Quartz.kCGSessionEventTap,
                    Quartz.kCGHeadInsertEventTap,
                    0,
                    (1 << Quartz.kCGEventKeyDown),
                    self._tap_callback_ref,
                    None
                )
                if self.tap:
                    self.runLoopSource = cf.CFMachPortCreateRunLoopSource(None, self.tap, 0)
                    if self.runLoopSource:
                        cf.CFRunLoopAddSource(cf.CFRunLoopGetMain(), self.runLoopSource, common_modes)
                        cg.CGEventTapEnable(self.tap, True)
                    else:
                        cf.CFMachPortInvalidate(self.tap)
                        cf.CFRelease(self.tap)
                        self.tap = None
                        self._tap_callback_ref = None
                        self._tap_callback_fn = None
                        self._setup_passive_monitors()
                else:
                    self._tap_callback_ref = None
                    self._tap_callback_fn = None
                    self._setup_passive_monitors()
            except Exception:
                if self.tap:
                    try:
                        cf.CFMachPortInvalidate(self.tap)
                        cf.CFRelease(self.tap)
                    except Exception:
                        pass
                    self.tap = None
                self._tap_callback_ref = None
                self._tap_callback_fn = None
                self._setup_passive_monitors()
        else:
            self._setup_passive_monitors()

        if not self.local_monitor:
            try:
                def local_handler(event):
                    if self.is_recording:
                        return event
                    mask = int(event.modifierFlags()) & ALL_MODS_MASK
                    kc = int(event.keyCode())
                    matched_items = self.active_bindings.get((kc, mask))
                    if matched_items:
                        for it in matched_items:
                            self.trigger_action(it)
                        return None
                    return event
                self.local_monitor = NSEvent.addLocalMonitorForEventsMatchingMask_handler_(NSKeyDownMask, local_handler)
            except Exception as e:
                print(f"ktools: failed to setup local monitor: {e}")

    def _setup_passive_monitors(self):
        if self.global_monitor:
            return

        def global_handler(event):
            if self.is_recording:
                return
            mask = int(event.modifierFlags()) & ALL_MODS_MASK
            kc = int(event.keyCode())
            matched_items = self.active_bindings.get((kc, mask))
            if matched_items:
                for it in matched_items:
                    self.trigger_action(it)

        def local_handler(event):
            if self.is_recording:
                return event
            mask = int(event.modifierFlags()) & ALL_MODS_MASK
            kc = int(event.keyCode())
            matched_items = self.active_bindings.get((kc, mask))
            if matched_items:
                for it in matched_items:
                    self.trigger_action(it)
                return None
            return event

        try:
            self.global_monitor = NSEvent.addGlobalMonitorForEventsMatchingMask_handler_(NSKeyDownMask, global_handler)
            if not self.local_monitor:
                self.local_monitor = NSEvent.addLocalMonitorForEventsMatchingMask_handler_(NSKeyDownMask, local_handler)
        except Exception as e:
            print(f"ktools: failed to setup passive monitors: {e}")

    def unload(self):
        cg = getattr(self, "_cg_lib", None)
        cf = getattr(self, "_cf_lib", None)
        common_modes = getattr(self, "_common_modes", None)
        try:
            if self.tap:
                if cg:
                    cg.CGEventTapEnable(self.tap, False)
                if cf and self.runLoopSource and common_modes:
                    cf.CFRunLoopRemoveSource(cf.CFRunLoopGetMain(), self.runLoopSource, common_modes)
                    cf.CFRelease(self.runLoopSource)
                    self.runLoopSource = None
                if cf:
                    cf.CFMachPortInvalidate(self.tap)
                    cf.CFRelease(self.tap)
                self.tap = None
        except Exception:
            pass

        self._tap_callback_ref = None
        self._tap_callback_fn = None

        try:
            if self.global_monitor:
                NSEvent.removeMonitor_(self.global_monitor)
                self.global_monitor = None
            if self.local_monitor:
                NSEvent.removeMonitor_(self.local_monitor)
                self.local_monitor = None
        except Exception:
            pass
