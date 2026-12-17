<div align="center">
    <pre>
     __       __                .__          
    |  | __ _/  |_ ____   ____ |  |   ______
    |  |/ / \   __/  _ \ /  _ \|  |  /  ___/
    |    <   |  |(  <_> |  <_> )  |__\___ \ 
    |__|_ \  |__| \____/ \____/|____/____  >
         \/                              \/ 
    </pre>
</div>
<p align="center">
    Minimalist modular plugin engine and manager for macOS.
</p>
<p align="center">
    <img src="https://img.shields.io/badge/python-3.9+-blue?style=flat-square" alt="Python">
    <img src="https://img.shields.io/badge/platform-macOS-lightgrey?style=flat-square" alt="Platform">
    <img src="https://img.shields.io/badge/version-2.0.0-brightgreen?style=flat-square" alt="Version">
</p>

⠀

## What is ktools?

`ktools` is a lightweight menu bar hub and plugin manager for macOS. Instead of running a dozen separate background apps consuming hundreds of megabytes of RAM, `ktools` brings your desktop tools, launchers, overlays, and utilities together inside a single quiet menu bar app.

With `v2.0.0`, `ktools` gives you native macOS **Liquid Glass** windows (automatically using native macOS blur on older macOS versions), a built-in **Repository & Update Manager**, a global **Hotkey Manager** with conflict warnings, safe archive verification, and settings-preserving updates.

⠀

## Screenshots section

<div align="center">
<table>
  <tr>
    <td align="center"><b>Plugins Manager (Light)</b><br><img src="ktools_pmanager_light.png" alt="Plugins Manager Light Mode" width="420"></td>
    <td align="center"><b>Plugins Manager (Dark)</b><br><img src="ktools_pmanager_dark.png" alt="Plugins Manager Dark Mode" width="420"></td>
  </tr>
  <tr>
    <td align="center"><b>Repository Manager (Light)</b><br><img src="ktools_repos_light.png" alt="Repository Manager Light Mode" width="420"></td>
    <td align="center"><b>Repository Manager (Dark)</b><br><img src="ktools_repos_dark.png" alt="Repository Manager Dark Mode" width="420"></td>
  </tr>
  <tr>
    <td align="center"><b>Updates (Light)</b><br><img src="ktools_updates_light.png" alt="Updates Light Mode" width="420"></td>
    <td align="center"><b>Updates (Dark)</b><br><img src="ktools_updates_dark.png" alt="Updates Dark Mode" width="420"></td>
  </tr>
  <tr>
    <td align="center"><b>Hotkeys (Light)</b><br><img src="ktools_hotkeys_light.png" alt="Hotkeys Light Mode" width="420"></td>
    <td align="center"><b>Hotkeys (Dark)</b><br><img src="ktools_hotkeys_dark.png" alt="Hotkeys Dark Mode" width="420"></td>
  </tr>
  <tr>
    <td align="center"><b>Dependency Manager (Light)</b><br><img src="ktools_dmanager_light.png" alt="Dependency Manager Light Mode" width="420"></td>
    <td align="center"><b>Dependency Manager (Dark)</b><br><img src="ktools_dmanager_dark.png" alt="Dependency Manager Dark Mode" width="420"></td>
  </tr>
  <tr>
    <td align="center"><b>About (Light)</b><br><img src="ktools_about_light.png" alt="About Light Mode" width="420"></td>
    <td align="center"><b>About (Dark)</b><br><img src="ktools_about_dark.png" alt="About Dark Mode" width="420"></td>
  </tr>
  <tr>
    <td align="center"><b>Logs (Light)</b><br><img src="ktools_logs_light.png" alt="Logs Light Mode" width="420"></td>
    <td align="center"><b>Logs (Dark)</b><br><img src="ktools_logs_dark.png" alt="Logs Dark Mode" width="420"></td>
  </tr>
</table>
</div>

⠀

## Features

* **Plugins & Repository Manager**: Browse official or custom plugin repositories with previews and screenshots, install or update with one click, import `.zip` archives, configure per-plugin toggles, or remove plugins cleanly.
* **Settings-Safe Updates**: Run manual or scheduled update checks for both plugins and `ktools` itself — your hotkeys and plugin configs stay untouched.
* **Global Hotkey Manager**: Customize system-wide keyboard shortcuts for every plugin with a live key recorder and automatic conflict highlighting.
* **Automatic Dependency Setup**: Missing libraries required by installed plugins are installed and managed cleanly in the background.
* **Native macOS Look & Notifications**: Adapts automatically to macOS Dark and Light modes with native Liquid Glass (or system blur fallback), floating toast alerts, and a live log viewer.

⠀

## How to Use (For Users)

### Installing ktools
1. Download, clone, or unpack `ktools` (requires **Python 3.9+** and macOS).
2. Create a virtual environment and launch `main.py` — required desktop packages install automatically on first startup:
   ```bash
   python3 -m venv .venv
   .venv/bin/python main.py
   ```
3. Grant **Accessibility** and **Input Monitoring** permissions in **System Settings → Privacy & Security** to your terminal / Python app so global hotkeys work system-wide.

### Installing & Updating Plugins
1. Click the `ktools` tray icon in your macOS menu bar and open **plugin manager**.
2. Switch to the **repository manager** bottom tab to browse packages from the official repository (`official`) or add custom repository URLs via **edit → add**.
3. Click **install** or **update** on any card (or **update all** when updates are pending), or use **import plugins** to install local `.zip` packages.
4. Your saved configs (`hotkeys.json`, `ktools_settings.json`, and plugin settings) are preserved automatically across updates.
5. Configure shortcuts in **ktools settings → hotkeys**, inspect packages in **ktools settings → dependency manager**, and customize update checks in **ktools settings → updates**.

### Forcing Legacy Blur (Optional Flag)
By default, `ktools` automatically picks macOS **Liquid Glass** on supported macOS versions and falls back to classic system blur on older macOS versions. There is intentionally no UI toggle for this, but if you really prefer classic blur everywhere, a flag exists in `modules/macosnative.py`: open `modules/macosnative.py` in any text editor and change `FORCE_LEGACY_BLUR = False` to `FORCE_LEGACY_BLUR = True` (or launch with `KTOOLS_LEGACY_BLUR=1`), then restart `ktools`.

⠀

---

## For Developers

### 1. Core Architecture & Entrypoint Exports

`ktools` runs as a single macOS accessory application (`LSUIElement = "1"`), loading plugins cleanly from `PLUGINS_DIR` (`<base_dir>/plugins`) inside a modular core (`modules/`):

* **`initiator.py`**: Resolves `BASE_DIR` and `PLUGINS_DIR`.
* **`engine.py`**: Core `ktools` host — isolated `ktools_plugins.<id>` loader, crash isolation (`isolate_plugin_crash`), tray menu bar builder, coordinated window switching (`request_show`, `toggle_plugin`), focus restoration (`restore_focus`), toast queue (`notify`), display change hooks (`on_screen_changed`), theme sync (`update_theme`), and 60 s autorelease-pool + GC maintenance.
* **`windowman.py`**: Reusable native window base classes (`OverlayWindow`, `FixedWindow`, `WallpaperWindow`), toast notifications (`KToast`), and automatic macOS glass menu styling (`KToolsMenuFilter`).
* **`macosnative.py`**: PyObjC AppKit bridge — `apply_liquid_glass` (`NSGlassEffectView` on macOS Tahoe+ with automatic `NSVisualEffectView` blur fallback, plus optional `FORCE_LEGACY_BLUR` / `KTOOLS_LEGACY_BLUR=1` override), native theme/display observer (`KToolsNotificationObserver`), and geometry helpers (`get_ns_window`).
* **`thememan.py`**: Cached macOS Dark/Light QSS generators (`get_is_dark_mode()`, `get_theme()`, `get_manager_extra_styles()`).
* **`hotkeyman.py`**: Head-inserted Quartz `CGEventTap` global shortcut engine (with passive `NSEvent` fallback), `hotkeys.json` overrides, live key recorder, and conflict detection.
* **`pluginman.py`**: Floating `PluginManager` UI (`plugins manager`, `repository manager`, `ktools settings`, `logs`) with Markdown docs, screenshot galleries, progress bars, and live log stream.
* **`repositoryman.py`**: Repository index discovery (`repo.json`, `index.json`, GitHub Contents API, HTML index, Git Forge API), `ImageCache`, update scheduler, and `BatchUpdateWorker`.
* **`securityman.py`**: `SemVer` (including `ktools_version` compatibility enforcement), `SecurityValidator` (URL/HTTPS checks, Basic Auth stripping on redirects, zip-slip/symlink/bomb inspection, `read_zip_manifest`), and atomic `preserve`-aware `SafeArchiveExtractor`.
* **`dependencyman.py`**: Headless core bootstrap (`ensure_dependencies_headless()` ensuring `pyqt6`, `pyobjc-core`, `pyobjc-framework-cocoa`, `pyobjc-framework-quartz`), async per-plugin pip installs (`reload_all()`), and unused package cleanup.
* **`logman.py`**: Thread-safe `stdout`/`stderr` capture and profiling utilities (`perf_now`, `perf_log`, `perf_span`, enabled with `KTOOLS_PROFILE=1`).

> **`main.py` Compatibility Exports:** Plugins can import core primitives directly from `main` (e.g., `from main import OverlayWindow, FixedWindow, WallpaperWindow, KToast, apply_liquid_glass, get_is_dark_mode, get_theme, get_manager_extra_styles, BASE_DIR, PLUGINS_DIR`) or directly from `modules.*`.

⠀

### 2. Plugin Structure, Isolated Imports & `inf.json` Manifest

Each plugin lives in its own folder under `plugins/<plugin_id>/`:

```text
plugins/my_plugin/
├── inf.json            # required metadata, dependencies, settings, hotkeys, preserve rules
├── my_plugin.py        # default entrypoint (<plugin_id>.py unless "entrypoint" is set)
├── helper_mod.py       # optional submodules inside the same folder
├── README.md           # full GitHub documentation
└── preview_dark.png    # optional local preview / screenshot assets
```

#### How Plugin Loading & Imports Work
* **Directory ID**: The folder name inside `plugins/` becomes the runtime `plugin_id` key in `self.ktools.plugins`. Keep folder names alphanumeric with `_` or `-` (`^[a-zA-Z0-9_\-]+$`) so URL/archive sanitization matches identically.
* **Custom Entrypoint**: By default `ktools` loads `plugins/<id>/<id>.py`. Set `"entrypoint": "src/main.py"` (or `"entry"`) in `inf.json` to use a custom relative path inside the plugin directory (absolute paths and `..` traversal are ignored).
* **Isolated Namespace (`ktools_plugins.<id>`)**: `ktools` imports your entrypoint into `sys.modules["ktools_plugins.<plugin_id>"]` with `submodule_search_locations=[plugin_dir]`.
  * Do **not** assume `from plugins.my_plugin import ...` works.
  * Import sibling `.py` files using relative imports (`from .helper_mod import ...`) or `from ktools_plugins.my_plugin.helper_mod import ...`.
  * Do **not** mutate `sys.path` globally without restoring it.
  * Note that `reload_all()` and `remove_plugin()` purge every `sys.modules` key equal to or prefixed with `ktools_plugins.<plugin_id>.` before reloading from disk.

#### Complete `inf.json` Schema Reference

```json
{
  "id": "my_plugin",
  "name": "my plugin",
  "author": "yourname",
  "version": "1.0.0",
  "ktools_version": "2.0.0",
  "description": "short one-line summary shown in repository cards",
  "readme": "short user-facing summary.\n\n**highlights:**\n- **feature**: what users can do\n\n**requires:** macos permissions if any · **dependencies:** `psutil`",
  "preview": "preview_dark.png",
  "screenshots": [
    "preview_light.png",
    "preview_dark.png"
  ],
  "dependencies": [
    "psutil"
  ],
  "settings": [
    "toggle feature",
    "open settings"
  ],
  "hotkeys": {
    "toggle_my_plugin": {
      "label": "toggle my plugin",
      "hotkey": "opt+cmd+m",
      "callback": "toggle_my_plugin"
    }
  },
  "preserve": [
    "my_plugin.json"
  ],
  "entrypoint": "my_plugin.py"
}
```

| Field | Required | Exact Behavior in `ktools` |
| :--- | :---: | :--- |
| `name`, `author`, `version`, `description` | Yes | UI display metadata and SemVer string (`X.Y.Z`, compared via `SemVer.compare` for update checks). |
| `id` | No | Canonical plugin ID if an imported `.zip` folder differs from `plugin_id`; sanitized via `^[a-zA-Z0-9_\-]+$`. |
| `ktools_version` | Yes | Minimum compatible `ktools` core version. **Enforced before installing, updating, batch `update all`, and local `.zip` import**: if higher than the running `ktools` version, operation aborts cleanly with toast `your ktools is too old (needs vX.Y.Z+)` (and in `update all`, core updates run first so compatible co-updates succeed cleanly). |
| `readme` | Recommended | Inline Markdown rendered inside both **plugins manager** and **repository manager** (`QTextBrowser.setMarkdown`). Keep it focused purely on user functionality. `PluginManager` strips redundant leading `<name>` / `what is <name>?` headers and lowercases prose automatically (preserving URLs). |
| `preview`, `screenshots` | No | Local filenames relative to plugin dir or `https://` URLs. Offline inside **plugins manager**, fetched from `<raw_root>/<plugin_id>/<filename>` inside **repository manager**. Clicking a thumbnail opens a full-resolution preview dialog. |
| `dependencies` | No | List of PyPI package specs (e.g. `"psutil"`, `"pyobjc-framework-vision"`). Checked automatically on startup (`ensure_dependencies_headless()`) and on every `reload_all()`. Unneeded packages are listed as `"unused"` in Dependency Manager and removed cleanly on cleanup unless covered by `core_deps`, `base_deps`, `pyqt*`, `pyobjc*`, or active transitive dependencies. |
| `settings` | No | List of button labels rendered in **plugins manager**. Clicking `"do something"` invokes `plugin.do_something()` (`label.lower().replace(" ", "_")`) if present, otherwise calls `plugin.on_setting("do something")`. |
| `hotkeys` | No | Dictionary mapping `action_id -> {"label", "hotkey", "callback"}` (legacy key `"keybinds"` also read). Registered automatically on load/reload and overridable by users in `hotkeys.json`. |
| `preserve` | Recommended | Relative filenames or subfolders kept intact on disk across `.zip` and repository updates (legacy alias `"preserve_files"` also accepted). Normalizes slashes and ignores `inf.json` / unsafe paths (`..`, leading `/`). Any **unpreserved** stale files from older plugin versions are deleted cleanly during updates. |
| `entrypoint` | No | Custom relative `.py` entry file inside the plugin directory (defaults to `<plugin_id>.py`). |

⠀

### 3. The `Plugin` Class Contract & Lifecycle

`ktools` instantiates `Plugin(ktools)` once during `load_plugins()` / `reload_all()` and interacts with it through the attributes and hooks below:

#### Special Instance Attributes Read by `ktools`
* **`self.ktools`**: Engine instance passed to `__init__(self, ktools)`.
* **`self.name`**: Display/identifier string (`str`).
* **`self.layer`**: Controls window coordination and native macOS window behavior — **`"overlay"`** (default) or **`"fixed"`** (see Section 4 in full below!).
* **Window Handle Auto-Discovery (`shell` → `window` → `monitor`)**:
  `engine.py` resolves a plugin's primary widget using:
  `getattr(plugin, "shell", getattr(plugin, "window", getattr(plugin, "monitor", None)))`.
  Always store your primary window on **`self.window`**, **`self.shell`**, or **`self.monitor`** if you want `toggle_plugin()`, automatic `apply_global_native_flags()`, automatic `request_show()` hiding, and automatic cleanup during `reload_all()` / `isolate_plugin_crash()`. If your plugin is headless (tray/CLI utility with no window, e.g., `kawaiike`), leave all three unset or `None`.
* **`self.config_path`**: Full path to your plugin's JSON config file (e.g., `os.path.join(os.path.dirname(os.path.abspath(__file__)), "my_plugin.json")`). When the file exists on disk (`os.path.exists(plugin.config_path)`), **plugins manager** automatically renders an **`open config.json`** button (`open -t <config_path>`).

#### Lifecycle & Event Methods Called by `ktools`
| Method | When Called | What Your Implementation Should Do |
| :--- | :--- | :--- |
| `__init__(self, ktools)` | Plugin load / reload | Initialize config, UI window(s), `QAction` tray items (using `self.ktools.manager` or valid QObject parent), timers/workers. Keep `__init__` fast and never block on network/subprocesses. |
| `get_actions(self) -> list` | `refresh_menu()` on load & tray rebuilds | Return a list of `QAction` objects (`QMenu` separators or submenus as actions also work) to append into the macOS menu bar menu. Return `[]` if tray-less. |
| `update_theme(self)` | `AppleInterfaceThemeChangedNotification` (+ 80 ms follow-up) | Recompute Dark/Light colors (`get_is_dark_mode()` / `get_theme(is_dark)`), re-polish QSS, and call `apply_liquid_glass(window, radius=24.0, force=True)`. |
| `on_screen_changed(self)` | Qt screen/geometry changes & `NSApplicationDidChangeScreenParametersNotification` (~250 ms debounced) | Recalculate screen-anchored positions (`start_pos`/`end_pos`, `move()`, or monitor geometry) for `fixed` HUDs, edge docks, or desktop widgets. |
| `unload(self)` | Before `reload_all()`, `remove_plugin()`, `isolate_plugin_crash()`, and core restart | **Mandatory.** Stop all `QTimer`s, stop/wait/terminate all `QThread` / `QProcess` instances, remove any `NSWorkspace`/`NSNotificationCenter` observers, unregister tabs/widgets from `kshell`/`kdash`/`kpaper`, disconnect `QAction` signals, stop window `anim_group`s, and call `.close()` + `.deleteLater()` on windows/widgets. |
| `on_setting(self, label)` | Fallback when a `settings` button has no snake_case method | Optional unified dispatcher receiving the exact setting string from `inf.json["settings"]`. |

⠀

### 4. Window Types, Overlay vs Fixed Modes & macOS Window Levels

Choosing the right **`self.layer`**, **base window class**, and **native macOS flags** determines how your UI behaves across Spaces, Mission Control, `Cmd+Tab`, click focus, and focus restoration.

#### Summary Matrix: Layer Modes & Window Classes

| Mode / Pattern | `Plugin.layer` | Window Base / API | Closed by `request_show`? | Steals Focus & Auto-Centers? | AppKit Level & `NSWindowCollectionBehavior` | Typical Use Case |
| :--- | :---: | :--- | :---: | :---: | :--- | :--- |
| **Modal Spotlight Overlay** | `"overlay"` *(default)* | `OverlayWindow` | **Yes** (mutually exclusive with other `"overlay"` plugins & `PluginManager`) | **Yes** (`toggle_plugin` centers on cursor's screen, activates app, restores focus on close) | `NSStatusWindowLevel + 1`, `MoveToActiveSpace \| Stationary \| IgnoresCycle \| FullScreenAuxiliary` | Launchers, search bars, tabbed shells (`kshell`, `PluginManager`, popups requiring typing) |
| **Desktop-Pinned Persistent Widget** | `"fixed"` | `FixedWindow` or `OverlayWindow` (`auto_hide=False, auto_center=False`) | **No** (stays visible when overlays open) | **No** (`is_overlay=False`, no `request_show` or centering) | Default `-2147483601` (`orderBack`), `CanJoinAllSpaces \| Stationary \| IgnoresCycle \| FullScreenAuxiliary` | Persistent desktop interactive widgets or `kshell` desktop mode |
| **Floating Always-On-Top Click-Through HUD** | `"fixed"` | `OverlayWindow` (`auto_hide=False, auto_center=False`) + `WindowTransparentForInput` or `FixedWindow` + `showEvent` AppKit override | **No** | **No** (`WA_ShowWithoutActivating`, `setIgnoresMouseEvents_(True)`) | Custom in `showEvent`: `NSStatusWindowLevel + 1` + `setIgnoresMouseEvents_(True)` + `CanJoinAllSpaces \| Stationary \| IgnoresCycle` | Edge telemetry overlays, translucent HUD meters (`ksystemdisplay`) |
| **Wallpaper Background Engine** | `"fixed"` *(manages canvas manually)* | `WallpaperWindow` | **No** | **No** | `-2147483623` (`kCGDesktopWindowLevel`), behind desktop icons, `CanJoinAllSpaces \| Stationary \| IgnoresCycle`, `HidesOnDeactivate=False`, `CanHide=False` | Video/animated wallpapers (`kpaper`) |
| **Wallpaper Widget Addon** | `"fixed"` *(if needed)* or no window attr | Hosted via `kpaper.spawn_widget(..., interactive=False/True)` | **No** | Configurable (`interactive=True/False`) | Passive: `-2147483622` (`IgnoresMouseEvents=True`); Interactive: `-2147483601` | Desktop clocks, ambient stats, wallpaper-attached panels (`kpaperaddon_kclock`) |

#### Deep Dive: How Each Window Class & Flag Works

##### A. `OverlayWindow(ktools, width=780, height=500)` (`modules/windowman.py`)
* **Built-in Qt setup**: Sets `FramelessWindowHint | WindowStaysOnTopHint | Tool`, `WA_TranslucentBackground=True`, fixed `(width, height)` if truthy, initial opacity `0.0`.
* **Built-in slide + fade animator**: Creates `self.anim_group` (`QParallelAnimationGroup` driving `self.pos_anim` + `self.opacity_anim`, 180 ms `OutCubic`), exposing `show_anim()` and `hide_anim()`.
* **Important configurable attributes**:
  * `self.auto_hide` (default `True`): On `QEvent.Type.WindowDeactivate`, calls `hide_anim()` automatically (with 100 ms opacity guard and 150 ms `QApplication.activePopupWidget()` guard so right-click `QMenu`s / pickers don't prematurely dismiss your window). Set to `False` for persistent overlays (`"fixed"`).
  * `self.auto_center` (default `True`): When `toggle_plugin()` executes `_execute_show(..., is_overlay=True)`, `ktools` finds `screen = QGuiApplication.screenAt(QCursor.pos()) or QApplication.primaryScreen()`, computes `end_pos` centered on `screen.availableGeometry()`, and preserves your slide offset `start_pos.y() - end_pos.y()` (defaulting to `-24` px). Set `self.auto_center = False` and set `self.start_pos` / `self.end_pos` manually (like `ksystemdisplay` sliding from off-screen `x - 250` to `x + 20`) to control exact screen positioning.
* **`focus_current(self)` hook**: Called automatically by `OverlayWindow._on_anim_finished()` when a show animation finishes — implement `focus_current(self)` on your window to focus your primary input box automatically.
* **Coordinated focus restoration (`last_active_app` & `skip_focus_restore`)**:
  * `request_show(plugin_id)` captures the previously frontmost macOS app before showing your `overlay`, waits 120 ms if another overlay had to slide closed, and blocks `WindowDeactivate` auto-hiding for 400 ms (`is_switching = True`) during handoff.
  * When your `OverlayWindow` finishes `hide_anim()`, it invokes `self.ktools.restore_focus()`, which reactivates `last_active_app` (if that app has visible windows on the current Space, else Finder).
  * **Crucial tip for launchers/URL openers**: If clicking an item in your overlay opens another app or web browser and dismisses your overlay (e.g., `ksearch`, `klaunchpad`), set **`self.ktools.skip_focus_restore = True`** *before* hiding so `ktools` does not pull focus back away from the newly launched app!

##### B. `FixedWindow(ktools)` (`modules/windowman.py`)
* Subclasses `QWidget` with `FramelessWindowHint | Tool | WindowDoesNotAcceptFocus`, `WA_TranslucentBackground=True`, and `WA_ShowWithoutActivating=True`.
* Ideal minimalist base for persistent floating HUDs, docks, or status bars that must **never** activate your Python process or steal keyboard focus from the user's active app.
* Remember: if `ktools` calls `apply_global_native_flags(win, is_overlay=False)` (on load and on `toggle_plugin` with `self.layer = "fixed"`), `win` gets placed at level `-2147483601` (`orderBack_`) with `CanJoinAllSpaces | Stationary | IgnoresCycle | FullScreenAuxiliary`. If you want it floating *above* apps (`NSStatusWindowLevel + 1`) and ignoring clicks, override `showEvent` on a `QTimer.singleShot(50, ...)` to set `ns_win.setLevel_(NSStatusWindowLevel + 1)` and `ns_win.setIgnoresMouseEvents_(True)` (see Section 10B).

##### C. `WallpaperWindow(ktools)` (`modules/windowman.py`)
* Subclasses `QWidget` with the same non-activating flags and invokes `_apply_desktop_layer()` 50 ms after `showEvent`:
  * Level `-2147483623` (`kCGDesktopWindowLevel` tier behind desktop icons)
  * `CanJoinAllSpaces | Stationary | IgnoresCycle`
  * `setHidesOnDeactivate_(False)` & `setCanHide_(False)`
* Keep `self.layer = "fixed"` on the hosting `Plugin` and omit/clear `self.window` if you manage `WallpaperWindow` lifecycle directly in `unload()` (otherwise `apply_global_native_flags(..., is_overlay=False)` would move the window level to `-2147483601`).

##### D. Liquid Glass, Legacy Blur & Qt Styling Rules (`macosnative.py`, `thememan.py`)
* Calling `apply_liquid_glass(window, radius=24.0, force=False)` (done automatically by `apply_global_native_flags`, and safely callable directly on any `QWidget`/`QMainWindow`):
  * Sets `ns_win.setOpaque_(False)`, `setBackgroundColor_(NSColor.clearColor())`, and `NSAppearanceNameVibrantDark` / `VibrantLight`.
  * Attaches a layer-backed `NSGlassEffectView` (`NSGlassEffectViewStyleRegular`, corner `radius`) on macOS Tahoe+, or falls back automatically to `NSVisualEffectView` (`NSVisualEffectBlendingModeBehindWindow`, `material=13`, `NSVisualEffectStateActive`) on older macOS releases or when `FORCE_LEGACY_BLUR = True` / `KTOOLS_LEGACY_BLUR=1`.
  * Marks `window._glass_applied = True` so subsequent calls skip work — **always pass `force=True` in `update_theme()`** when macOS appearance changes or after resizing!
* **QSS requirements for translucency**:
  * Set `self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)` and keep your root frame background transparent (`background: transparent;` on `QFrame#MainContainer`), paired with subtle translucent borders (`rgba(255,255,255,25)` dark / `rgba(0,0,0,25)` light) and rounded corners matching `radius`.
  * Use `get_is_dark_mode()`, `get_theme(is_dark)`, and `get_manager_extra_styles(is_dark)` so typography (`Menlo`), scrollbars (`8px` pill handles), buttons (`#ActionBtn`), and `QMenu` popups (`KToolsMenuFilter` automatically applies 8 px rounded Liquid Glass to every `QMenu`) stay cohesive across `ktools`.

⠀

### 5. Global Hotkeys System (`modules/hotkeyman.py`)

Declare shortcuts in `inf.json` under `"hotkeys"` — `HotkeyManager` discovers, registers, persists overrides, checks conflicts, and executes callbacks automatically.

#### Declaration Format (`inf.json`)
```json
{
  "hotkeys": {
    "toggle_my_plugin": {
      "label": "toggle my plugin",
      "hotkey": "opt+cmd+m",
      "callback": "toggle_my_plugin"
    },
    "quick_capture": {
      "label": "quick capture",
      "hotkey": "ctrl+shift+space",
      "callback": "capture"
    }
  }
}
```
* **Action Key (`<action_id>`)**: Stored globally in `<base_dir>/hotkeys.json` as `"<plugin_id>.<action_id>"` (`hotkeys.json` is in core `preserve`, so user overrides never vanish during updates).
* **`"hotkey"` Syntax (`parse_hotkey` / `normalize_hotkey`)**: Case-insensitive, normalized internally to `ctrl+opt+shift+cmd+<key>`:
  * **Modifiers**: `cmd` (`command`, `meta`, `⌘`), `opt` (`option`, `alt`, `⌥`), `ctrl` (`control`, `⌃`), `shift` (`⇧`).
  * **Primary keys**:
    * Letters & digits: `a`–`z`, `0`–`9` (numpad digits/operators `*`, `+`, `-`, `/`, `=`, `.`, `return` also mapped).
    * Named keys & aliases: `space` (`spc`), `return` (`enter` — automatically matches both main Return `36` and Numpad Enter `76`), `escape` (`esc`), `tab`, `backspace` (`bs`), `delete` (`del`), `up`, `down`, `left`, `right`, `home`, `end`, `pageup`, `pagedown`, `f1`–`f12`.
    * Punctuation keys: `` ` `` (`tilde`, `grave`, `~`), `-` (`minus`), `=` (`equal`, `equals`, `plus`, `+`), `[` (`bracketleft`), `]` (`bracketright`), `\` (`backslash`), `/` (`slash`), `;` (`semicolon`), `'` (`quote`), `,` (`comma`), `.` (`period`, `dot`), `section`.
  * **Alternative hardware declaration**: Instead of `"hotkey"`, you may pass numeric macOS keycodes: `"keycode": 49, "modifiers": 1048576`.
  * **Recorder constraint**: In **ktools settings → hotkeys**, interactive key recording requires at least one of `cmd`, `opt`, or `ctrl` (unless binding `f1`–`f12`), or pass `""` in `inf.json` to expose an unbound customizable slot.
* **Automatic `.toggle` fallback**: Even if a plugin omits `"hotkeys"` in `inf.json`, implementing a `.toggle` method causes `HotkeyManager` to expose `<plugin_id>.toggle_<plugin_id>` (`""` by default) so users can assign a shortcut in Hotkey Manager.
* **`"callback"` Dispatch & Thread Safety (`trigger_action`)**:
  1. Debounced at `150 ms` per action to prevent key-repeat storms.
  2. Looks up `getattr(plugin, callback_name)` and dispatches it via Qt `sig_trigger` onto the **main Qt UI thread**.
  3. If missing and `callback == f"toggle_{plugin_id}"`, falls back cleanly to calling `self.ktools.toggle_plugin(plugin_id)`.
* **Capture Mechanism & Conflicts**:
  * Installs a head-inserted active CoreGraphics tap (`CGEventTapCreate` / `kCGSessionEventTap`), **swallowing** matched key events so underlying apps don't receive them, and auto re-enabling on macOS `kCGEventTapDisabledByTimeout` / `UserInput`.
  * If macOS **Accessibility** / **Input Monitoring** permissions haven't been granted yet, falls back gracefully to passive `NSEvent` global/local monitors.
  * Collisions across plugins show a toast notification and flag both bindings red in **ktools settings → hotkeys**.

⠀

### 6. Complete Engine API Reference (`self.ktools`)

| Symbol / Method | Signature / Type | Description |
| :--- | :--- | :--- |
| `self.ktools.plugins` | `dict[str, Plugin]` | Live map of loaded plugin directory IDs to their `Plugin` instances. |
| `self.ktools.toggle_plugin` | `(plugin_name: str)` | Shows/hides `.shell`/`.window`/`.monitor` (or `"kmanager"`). Coordinates `request_show`, screen centering, and animation according to `plugin.layer`. |
| `self.ktools.request_show` | `(plugin_name: str) -> bool` | Saves `last_active_app`, sets `is_switching`, hides other visible `"overlay"` plugins + `PluginManager`. Returns `True` if another overlay was hidden. |
| `self.ktools.apply_global_native_flags` | `(window, retries=10, is_overlay=False)` | Applies AppKit window levels, `NSWindowCollectionBehavior`, and `apply_liquid_glass(window, radius=24.0)` (retries 20 ms up to 10× if `winId` isn't ready yet). |
| `self.ktools.restore_focus` | `()` | Reactivates `last_active_app` (or Finder if absent on Space), skipped once when `skip_focus_restore = True`. |
| `self.ktools.skip_focus_restore` | `bool` *(attr)* | Set to `True` right before closing your overlay to launch an external app/URL cleanly. |
| `self.ktools.notify` | `(text: str)` | Spawns a stacked `400x40` `KToast` pill (`Menlo 13px`, lowercased, `4000 ms` TTL). Keep messages under `~42` chars to prevent horizontal truncation. |
| `self.ktools.refresh_menu` | `()` | Rebuilds tray `QMenu` from every loaded plugin's `get_actions()`. (Prefer setting `self.ktools._menu_dirty = True` if deferring until next tray click.) |
| `self.ktools.reload_all` | `(on_done=None)` | Unloads all plugins, purges `ktools_plugins.*`, installs missing pip deps async, reloads plugins & hotkeys, refreshes UI, runs `gc.collect()`, and fires `on_done()`. |
| `self.ktools.get_plugins_info` | `() -> list[dict]` | Scans `PLUGINS_DIR/*/inf.json` returning parsed metadata (`id`, `name`, `author`, `version`, `ktools_v`, `desc`, `readme`, `preview`, `screenshots`, `deps`, `settings`, `dir`). |
| `self.ktools.remove_plugin` | `(plugin_id: str)` | Calls `unload()`, removes plugin dir cleanly, notifies, triggers unused pip dependency cleanup, and runs `reload_all()`. |
| `self.ktools.isolate_plugin_crash` | `(plugin_id: str, error_msg: str)` | Called automatically by `sys.excepthook` whenever an uncaught exception's traceback frames originate under `PLUGINS_DIR/<plugin_id>`. Unloads plugin, shows crash toast, logs traceback. |
| `self.ktools.hotkey_mgr` | `HotkeyManager` | Subsystems for `get_items()`, `get_conflicts()`, `reload()`, `unload()`. |
| `self.ktools.repo_mgr` | `RepositoryManager` | Subsystems for `get_core_version()`, `check_item_compatibility()`, `sync_installed_status()`, updates, and `ImageCache`. |
| `self.ktools.dep_mgr` | `DependencyManager` | Subsystems for `is_package_installed(pkg)`, `get_missing_plugin_dependencies()`, async pip helpers. |
| `self.ktools.manager` | `PluginManager` | Floating manager window (safe `QObject` parent for tray `QAction`s). |

⠀

### 7. Extending `kshell`, `kpaper`, and `kdash` (Plugin Addon Ecosystem)

`ktools` plugins can communicate safely via `self.ktools.plugins.get("<host_id>")`. Because plugin load order in `os.listdir(PLUGINS_DIR)` is arbitrary, always connect to host plugins asynchronously using a short `QTimer` retry loop (stopped immediately if `_unloaded = True` in `unload()`).

#### A. Writing a `kshell` Tab (`kshelladdon_*`)
Require `kshell` in `readme`, poll briefly until `kshell = self.ktools.plugins.get("kshell")` has `kshell.shell`, and register your `QWidget` tab:
* **Register / Unregister**:
  `kshell.shell.register_tab("my_tab_id", "tab label", self.widget)` and in `unload()`: `kshell.shell.unregister_tab("my_tab_id")`.
* **Jump directly to a tab**: `kshell.open_to_tab("my_tab_id")` (accepts tab ID, label, or index).
* **Tab widget integration hooks** (all optional):
  * Assign your primary `QLineEdit` / `QTextEdit` to **`self.input`** or **`self.display`** so `KShell.focus_current()` focuses it automatically when `kshell` opens.
  * **`reset_search(self)`**: Clears transient inputs/filters automatically when `kshell` hides.
  * **`update_display(self)`** or **`update_theme(self)`**: Restyles your tab when macOS Dark/Light appearance switches.
  * **Desktop Widget Mode input focus**: Whenever `kshell` is docked on the desktop (`kpaper`), widgets don't accept keyboard focus unless requested. On click/`focusInEvent`, call `self.window().request_keyboard_focus()`; on `focusOutEvent`/`Esc`, call `self.window().release_keyboard_focus()`.
  * **Dismiss cleanly after action**: Call `self.window().ktools.toggle_plugin("kshell")` (after setting `ktools.skip_focus_restore = True` if opening an external app/URL).
  * **Glass styling**: Keep `background: transparent;` and `setFrameShape(QFrame.Shape.NoFrame)` so `kshell`'s backdrop shows through. Leave `QScrollBar` unstyled unless customized.

#### B. Writing a `kpaper` Desktop Widget (`kpaperaddon_*`)
Poll briefly until `kp = self.ktools.plugins.get("kpaper")` exposes `spawn_widget`:
* **`kp.spawn_widget(factory, interactive=False)`**:
  * `interactive=False`: Creates your widget cleanly on desktop overlay level `-2147483622` with `setIgnoresMouseEvents_(True)` and `WindowDoesNotAcceptFocus` (ambient clocks/telemetry).
  * `interactive=True`: Places it at level `-2147483601` with `setIgnoresMouseEvents_(False)` and Space-auxiliary flags so users can click controls on the wallpaper.
* **`kp.get_target_screen_geometry()`**: Returns the `QRect` of whichever monitor `kpaper` currently targets.
* **`on_screen_changed(target_geom)`** on your spawned widget (plus `Plugin.on_screen_changed()`): Invoked automatically whenever displays reconfigure or the user clicks **change monitor** in `kpaper`.

#### C. Writing a `kdash` Dashboard Card (`kdashaddon_*`)
Name your plugin `kdashaddon_<name>` (legacy `kdashboardaddon_<name>` also discovered):
* **Supported card sizes**: `"2x2"` (`100x100` px), `"2x4"` (`100x215` px), `"4x2"` (`215x100` px), `"4x4"` (`215x215` px).
* **Registration contract**:
  * Implement `get_kdash_widgets(self) -> dict[widget_id, {"title", "size", "is_addon": True, "factory": lambda ktools, config, save_cb: MyCard(...)}]` (automatically discovered by `kshelladdon_kdash` ~600 ms after load), and optionally call `kdash.register_widget(widget_id, meta)` via `QTimer` when hot-reloaded.
  * Inside `unload()`, call `kdash.unregister_widget(widget_id)` (leaving `remove_from_config=False` by default so the user's card layout in `kdash.json` survives reloads!).
* **Widget card hooks (`DashboardWidgetCard`)**: `update_theme()`, `get_context_menu_actions(menu)` (returns custom `QAction`s placed above `"remove widget"`), `open_settings()` / `toggle_format()` (enables `⚙` button in Edit Mode), `cleanup()` (called before card removal/rebuild), and desktop-mode `request_keyboard_focus()`/`release_keyboard_focus()` for text inputs. See [`kdashaddon_knotes/README.md`](plugins/kdashaddon_knotes/README.md) for a full standalone example.

⠀

### 8. Distribution, Repositories (`repo.json`) & Releases

#### ZIP Archive Packaging & Clean Updates
* Package your plugin as `<plugin_id>.zip` with top-level folder `<plugin_id>/...` (flat archive root containing `inf.json` directly is also accepted during `.zip` import).
* **Never bundle personal config `.json` files, `__pycache__/`, `.pyc`, or `.DS_Store` inside release `.zip` archives** — keep user runtime settings listed in `"preserve"` inside `inf.json`.
* During updates, `SafeArchiveExtractor.extract`:
  1. Validates every zip entry for zip-slip (`..`), absolute paths, symlinks (`0o120000`), decompression ratio (`> 100x` over 1 MB), uncompressed size (`<= 250 MB`), file count (`<= 5000`), and `ktools_version` compatibility (`inf.json` inside `.zip`).
  2. Preserves files listed in old and new `"preserve"` arrays, replaces updated files atomically, and cleans up stale files not present in the new archive.

#### Repository Formats & `repo.json` Manifest
`RepositoryManager` supports four repository backends out of the box (HTTP/HTTPS, including `http(s)://user:pass@host/...` Basic Auth stripped safely across redirects):
1. **Direct JSON manifest** (`repo.json` or `index.json` at repository root, or a direct URL ending in `.json`).
2. **GitHub repository** (`https://github.com/<owner>/<repo>`, `<owner>/<repo>`, or `raw.githubusercontent.com`) scanning subdirectories for `<id>/inf.json` and `<id>/<id>.zip` if no `repo.json` exists.
3. **HTML directory index** serving `<id>/inf.json` and `<id>/<id>.zip`.
4. **Git Forge API** (`/api/v1/repos/<owner>/<repo>/contents` such as Forgejo/Gitea/Codeberg).

Example `repo.json`:

```json
{
  "name": "my-custom-repo",
  "ktools": {
    "id": "ktools",
    "name": "ktools",
    "version": "2.0.0",
    "ktools_version": "2.0.0",
    "download_url": "ktools/ktools.zip"
  },
  "plugins": {
    "my_plugin": {
      "id": "my_plugin",
      "name": "my plugin",
      "author": "yourname",
      "version": "1.0.0",
      "ktools_version": "2.0.0",
      "description": "short summary",
      "readme": "Markdown documentation rendered inside Plugin Manager.",
      "preview": "preview_dark.png",
      "screenshots": ["preview_light.png", "preview_dark.png"],
      "dependencies": [],
      "settings": [],
      "hotkeys": {},
      "preserve": ["my_plugin.json"],
      "download_url": "my_plugin/my_plugin.zip"
    }
  }
}
```

⠀

### 9. Complete Production Templates

#### Template A: Interactive Modal Overlay Plugin (`layer = "overlay"`)

```python
import json
import os
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QFrame, QLabel, QLineEdit, QPushButton, QVBoxLayout
from main import OverlayWindow, apply_liquid_glass, get_is_dark_mode


class MyOverlayWindow(OverlayWindow):
    def __init__(self, ktools, config, save_cb):
        super().__init__(ktools, width=420, height=220)
        self.config = config
        self.save_cb = save_cb
        self.auto_hide = True
        self.auto_center = True

        self.root = QFrame(self)
        self.root.setObjectName("MainContainer")
        self.setCentralWidget(self.root)

        layout = QVBoxLayout(self.root)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        self.title = QLabel("my overlay")
        self.input = QLineEdit()
        self.input.setPlaceholderText("type a note and press return...")
        self.input.setText(self.config.get("last_text", ""))
        self.input.returnPressed.connect(self._on_submit)

        self.close_btn = QPushButton("hide")
        self.close_btn.setObjectName("ActionBtn")
        self.close_btn.clicked.connect(self.hide_anim)

        layout.addWidget(self.title)
        layout.addWidget(self.input)
        layout.addWidget(self.close_btn)
        self.update_theme()

    def _on_submit(self):
        self.config["last_text"] = self.input.text()
        self.save_cb()
        self.ktools.notify("saved")
        self.hide_anim()

    def focus_current(self):
        self.input.setFocus()
        self.input.selectAll()

    def update_theme(self):
        is_dark = get_is_dark_mode()
        fg = "#ffffff" if is_dark else "#000000"
        border = "rgba(255, 255, 255, 25)" if is_dark else "rgba(0, 0, 0, 25)"
        input_bg = "rgba(255, 255, 255, 18)" if is_dark else "rgba(0, 0, 0, 12)"
        self.setStyleSheet(f"""
            QFrame#MainContainer {{ background: transparent; border-radius: 24px; border: 1px solid {border}; }}
            QLabel {{ color: {fg}; font-family: 'Menlo'; font-size: 16px; font-weight: bold; }}
            QLineEdit {{ background: {input_bg}; color: {fg}; border: 1px solid {border}; border-radius: 8px; padding: 8px; font-family: 'Menlo'; }}
            QPushButton#ActionBtn {{ background: {input_bg}; color: {fg}; border: 1px solid {border}; border-radius: 8px; padding: 6px 12px; font-family: 'Menlo'; }}
        """)
        apply_liquid_glass(self, radius=24.0, force=True)


class Plugin:
    def __init__(self, ktools):
        self.ktools = ktools
        self.name = "my_plugin"
        self.layer = "overlay"
        self.config_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "my_plugin.json")
        self.config = self._load_config()
        self.window = MyOverlayWindow(ktools, self.config, self._save_config)
        self.action = QAction("toggle my overlay", self.ktools.manager)
        self.action.triggered.connect(self.toggle_my_plugin)

    def _load_config(self):
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        cfg = {"last_text": ""}
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(cfg, f, indent=4)
        except Exception:
            pass
        return cfg

    def _save_config(self):
        try:
            with open(self.config_path, "w", encoding="utf-8") as f:
                json.dump(self.config, f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"my_plugin: save failed: {e}")

    def get_actions(self):
        return [self.action]

    def toggle_my_plugin(self):
        self.ktools.toggle_plugin("my_plugin")

    def reset_saved_text(self):
        self.config["last_text"] = ""
        self._save_config()
        if self.window:
            self.window.input.clear()
        self.ktools.notify("text cleared")

    def update_theme(self):
        if self.window:
            self.window.update_theme()

    def on_screen_changed(self):
        if self.window and self.window.isVisible():
            self.window.hide_anim()

    def unload(self):
        try:
            self.action.triggered.disconnect()
        except Exception:
            pass
        if self.window:
            if hasattr(self.window, "anim_group"):
                self.window.anim_group.stop()
            self.window.close()
            self.window.deleteLater()
            self.window = None
```

#### Template B: Fixed Floating Click-Through HUD (`layer = "fixed"`)

```python
import time
from AppKit import (
    NSStatusWindowLevel,
    NSWindowCollectionBehaviorCanJoinAllSpaces,
    NSWindowCollectionBehaviorIgnoresCycle,
    NSWindowCollectionBehaviorStationary,
)
from PyQt6.QtCore import QPoint, QTimer, Qt
from PyQt6.QtWidgets import QApplication, QFrame, QLabel, QVBoxLayout
from main import OverlayWindow, apply_liquid_glass, get_is_dark_mode
from modules.macosnative import get_ns_window


class MyHudWindow(OverlayWindow):
    def __init__(self, ktools):
        super().__init__(ktools, width=180, height=70)
        self.auto_center = False
        self.auto_hide = False
        self.setWindowFlags(self.windowFlags() | Qt.WindowType.WindowTransparentForInput)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self.root = QFrame(self)
        self.root.setObjectName("MainContainer")
        self.setCentralWidget(self.root)
        layout = QVBoxLayout(self.root)
        layout.setContentsMargins(14, 12, 14, 12)

        self.clock_label = QLabel("")
        self.clock_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.clock_label)

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.update_positions()
        self.update_theme()

    def showEvent(self, event):
        if not self.timer.isActive():
            self.timer.start(1000)
        self._tick()
        QTimer.singleShot(50, self._apply_hud_flags)
        super().showEvent(event)

    def hideEvent(self, event):
        if self.timer.isActive():
            self.timer.stop()
        super().hideEvent(event)

    def _apply_hud_flags(self):
        ns_win = get_ns_window(self)
        if ns_win:
            ns_win.setLevel_(NSStatusWindowLevel + 1)
            ns_win.setHidesOnDeactivate_(False)
            ns_win.setIgnoresMouseEvents_(True)
            ns_win.setCollectionBehavior_(
                NSWindowCollectionBehaviorCanJoinAllSpaces
                | NSWindowCollectionBehaviorStationary
                | NSWindowCollectionBehaviorIgnoresCycle
            )
        apply_liquid_glass(self, radius=20.0, force=True)

    def _tick(self):
        self.clock_label.setText(time.strftime("%H:%M:%S"))

    def update_positions(self):
        screen = QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else self.geometry()
        self.end_pos = QPoint(geo.x() + 20, geo.y() + 20)
        self.start_pos = QPoint(geo.x() - 220, geo.y() + 20)
        self.move(self.end_pos if self.isVisible() else self.start_pos)

    def update_theme(self):
        is_dark = get_is_dark_mode()
        fg = "#ffffff" if is_dark else "#000000"
        border = "rgba(255, 255, 255, 25)" if is_dark else "rgba(0, 0, 0, 25)"
        self.setStyleSheet(
            f"QFrame#MainContainer {{ background: transparent; border-radius: 20px; border: 1px solid {border}; }}"
            f"QLabel {{ color: {fg}; font-family: 'Menlo'; font-size: 16px; font-weight: bold; }}"
        )
        apply_liquid_glass(self, radius=20.0, force=True)


class Plugin:
    def __init__(self, ktools):
        self.ktools = ktools
        self.name = "my_hud"
        self.layer = "fixed"
        self.monitor = MyHudWindow(ktools)
        QTimer.singleShot(500, lambda: self.ktools.toggle_plugin("my_hud") if self.monitor else None)

    def get_actions(self):
        return []

    def toggle_my_hud(self):
        self.ktools.toggle_plugin("my_hud")

    def on_screen_changed(self):
        if self.monitor:
            self.monitor.update_positions()

    def update_theme(self):
        if self.monitor:
            self.monitor.update_theme()

    def unload(self):
        if self.monitor:
            self.monitor.timer.stop()
            self.monitor.anim_group.stop()
            self.monitor.close()
            self.monitor.deleteLater()
            self.monitor = None
```

⠀

### 10. Golden Rules for Addon Stability & Memory Safety

1. **Use Isolated Module Imports**: `ktools` imports every plugin under `ktools_plugins.<plugin_id>`. Never rely on `from plugins.<id> ...` or leave `sys.path` mutated.
2. **Never Block the Main Event Loop**: Offload HTTP calls, `osascript`, `ffmpeg`, Vision OCR, or shell commands to `QThread` or `QProcess`, communicating back to the UI solely via Qt signals.
3. **Wrap Tight PyObjC Loops in `objc.autorelease_pool()`**: Whenever calling AppKit, Foundation, Vision, or CoreGraphics APIs from timers or worker threads, wrap calls in `with objc.autorelease_pool():` so Objective-C objects release cleanly.
4. **Always Guard Deleted Qt Objects in Async Callbacks**: Before mutating a widget inside a timer or worker callback, check `not isdeleted(widget)` (`from PyQt6.sip import isdeleted`).
5. **Gate Timers by Visibility**: Start polling timers in `showEvent()` and stop them in `hideEvent()` (also verify `isVisible()` and `not is_hiding` inside timer ticks). Never burn CPU while a widget is hidden.
6. **Clean Unload Is Mandatory**: Inside `unload(self)`, stop every `QTimer`, wait/terminate every `QThread` and `QProcess`, remove every `NSWorkspace` / `NSNotificationCenter` observer, disconnect `QAction` signals, unregister hosted tabs/widgets from `kshell` / `kdash` / `kpaper`, stop window animations, and call `.close()` + `.deleteLater()` on windows.
7. **Keep User State Safe**: Store preferences in JSON files listed in `"preserve"` inside `inf.json` and keep `readme` strictly user-facing.
