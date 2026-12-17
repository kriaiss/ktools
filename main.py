import os
import sys

if __name__ == "__main__":
    sys.modules.setdefault("main", sys.modules[__name__])

from modules.initiator import BASE_DIR, PLUGINS_DIR
from modules.dependencyman import (
    base_deps,
    core_deps,
    DependencyManager,
    ensure_dependencies_headless,
    extract_package_name,
    get_all_plugin_dependencies,
    get_installed_distributions,
    get_missing_core_dependencies,
    InstallWorker,
    is_system_package,
    normalize_name,
    resolve_transitive_dependencies,
    UninstallWorker,
)

ensure_dependencies_headless()
os.environ.pop("_KTOOLS_DEP_CHECKED", None)

from modules.engine import ktools
from modules.hotkeyman import (
    ALL_MODS_MASK,
    code_and_mask_to_hotkey,
    format_display_hotkey,
    hotkey_to_code_and_mask,
    HotkeyManager,
    KEY_ALIASES,
    KEY_TO_KEYCODE,
    KEYCODE_TO_KEY,
    MOD_MASKS,
    normalize_hotkey,
    parse_hotkey,
)
from modules.logman import LogEmitter, LogStream
from modules.macosnative import (
    apply_liquid_glass,
    KToolsNotificationObserver,
    NativeAnimGroupProxy,
    NativeAnimPropProxy,
)
from modules.pluginman import PluginCard, PluginManager, RepoPluginCardWidget
from modules.repositoryman import (
    BatchUpdateWorker,
    DownloadWorker,
    ImageCache,
    ImageDownloadWorker,
    RepoCheckWorker,
    RepositoryManager,
)
from modules.securityman import (
    SafeArchiveExtractor,
    SafeRedirectHandler,
    SecurityError,
    SecurityValidator,
    SemVer,
)
from modules.thememan import get_is_dark_mode, get_manager_extra_styles, get_theme
from modules.windowman import (
    FixedWindow,
    KToast,
    KToolsMenuFilter,
    OverlayWindow,
    WallpaperWindow,
)

if __name__ == "__main__":
    ktools().run()
