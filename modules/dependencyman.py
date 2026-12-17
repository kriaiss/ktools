import importlib
import importlib.metadata
import json
import os
import re
import subprocess
import sys
from PyQt6.QtCore import QThread, pyqtSignal
from modules.initiator import PLUGINS_DIR

core_deps = [
    "pyqt6",
    "pyobjc-core",
    "pyobjc-framework-cocoa",
    "pyobjc-framework-quartz"
]

base_deps = [
    "pip",
    "setuptools",
    "wheel"
]


def extract_package_name(spec):
    match = re.match(r"^([A-Za-z0-9._-]+)", spec.strip())
    if match:
        return match.group(1)
    return spec.strip()


def normalize_name(name):
    return re.sub(r"[-_.]+", "-", extract_package_name(name)).lower()


def is_system_package(name):
    norm = normalize_name(name)
    if norm in {normalize_name(p) for p in core_deps + base_deps}:
        return True
    if norm.startswith("pyobjc") or norm.startswith("pyqt"):
        return True
    return False


def resolve_transitive_dependencies(root_packages):
    resolved = set()
    queue = [normalize_name(p) for p in root_packages]
    visited = set()

    dists_by_norm = {}
    for dist in importlib.metadata.distributions():
        if dist.metadata and "Name" in dist.metadata:
            dists_by_norm[normalize_name(dist.metadata["Name"])] = dist

    while queue:
        curr = queue.pop(0)
        if curr in visited:
            continue
        visited.add(curr)
        resolved.add(curr)

        dist = dists_by_norm.get(curr)
        if dist and dist.requires:
            for req_str in dist.requires:
                if ";" in req_str and "extra ==" in req_str:
                    continue
                req_pkg = normalize_name(req_str)
                if req_pkg not in visited:
                    queue.append(req_pkg)

    return resolved


def get_installed_distributions():
    installed = {}
    for dist in importlib.metadata.distributions():
        if dist.metadata and "Name" in dist.metadata:
            real_name = dist.metadata["Name"]
            installed[normalize_name(real_name)] = real_name
    return installed


def get_missing_core_dependencies():
    installed = get_installed_distributions()
    missing = []
    for d in core_deps:
        if normalize_name(d) not in installed:
            missing.append(d)
    return missing


def get_all_plugin_dependencies(plugins_dir):
    all_deps = []
    if not os.path.exists(plugins_dir):
        return all_deps
    for name in os.listdir(plugins_dir):
        if name.startswith(".") or name == "__MACOSX":
            continue
        inf_path = os.path.join(plugins_dir, name, "inf.json")
        if os.path.exists(inf_path):
            try:
                with open(inf_path, "r", encoding="utf-8") as f:
                    inf = json.load(f)
                    deps = inf.get("dependencies", [])
                    if isinstance(deps, list):
                        for d in deps:
                            d_str = str(d).strip()
                            if d_str and d_str.lower() != "no deps" and d_str not in all_deps:
                                all_deps.append(d_str)
            except Exception:
                continue
    return all_deps


def ensure_dependencies_headless():
    if os.environ.get("_KTOOLS_DEP_CHECKED") == "1":
        return

    installed = get_installed_distributions()
    missing_core = [d for d in core_deps if normalize_name(d) not in installed]
    plugin_deps = get_all_plugin_dependencies(PLUGINS_DIR)
    missing_plugins = [p for p in plugin_deps if normalize_name(p) not in installed]

    all_missing = missing_core + [p for p in missing_plugins if p not in missing_core]
    if not all_missing:
        return

    os.environ["_KTOOLS_DEP_CHECKED"] = "1"
    print(f"ktools: missing dependencies detected: {all_missing}")
    print("ktools: launching headless dependency manager...")
    cmd = [sys.executable, "-m", "pip", "install"] + all_missing
    if sys.prefix == sys.base_prefix:
        cmd.extend(["--user", "--break-system-packages"])

    try:
        res = subprocess.run(cmd)
        if res.returncode != 0:
            print("ktools: failed to install required dependencies")
            return
    except Exception as e:
        print(f"ktools: dependency install error: {e}")
        return

    print("ktools: dependencies installed, starting engine...")
    importlib.invalidate_caches()
    os.execv(sys.executable, [sys.executable] + sys.argv)


class InstallWorker(QThread):
    package_started = pyqtSignal(str, int, int)
    package_finished = pyqtSignal(str, bool)
    finished = pyqtSignal(list, list)

    def __init__(self, dep_mgr, packages):
        super().__init__()
        self.dep_mgr = dep_mgr
        self.packages = packages

    def run(self):
        installed_pkgs = []
        failed_pkgs = []
        total = len(self.packages)
        for idx, pkg in enumerate(self.packages):
            self.package_started.emit(pkg, idx + 1, total)
            print(f"dependency manager: installing ({idx + 1}/{total}): {pkg}")
            cmd = self.dep_mgr.pip_cmd + ["install", pkg]
            if sys.prefix == sys.base_prefix:
                cmd.extend(["--user", "--break-system-packages"])
            res = subprocess.run(cmd, capture_output=True, text=True)
            if res.returncode == 0:
                installed_pkgs.append(pkg)
                self.package_finished.emit(pkg, True)
            else:
                failed_pkgs.append(pkg)
                self.package_finished.emit(pkg, False)
                print(f"dependency manager: failed to install {pkg}: {res.stderr}")
        self.finished.emit(installed_pkgs, failed_pkgs)


class UninstallWorker(QThread):
    finished = pyqtSignal(list, bool, str)

    def __init__(self, pip_cmd, packages):
        super().__init__()
        self.pip_cmd = list(pip_cmd)
        self.packages = list(packages)

    def run(self):
        cmd = self.pip_cmd + ["uninstall", "-y"] + self.packages
        try:
            res = subprocess.run(cmd, capture_output=True, text=True)
            importlib.invalidate_caches()
            self.finished.emit(self.packages, res.returncode == 0, res.stderr or "")
        except Exception as e:
            self.finished.emit(self.packages, False, str(e))


class DepsScanWorker(QThread):
    finished = pyqtSignal(list)

    def __init__(self, dep_mgr):
        super().__init__()
        self.dep_mgr = dep_mgr

    def run(self):
        items_to_display = self.dep_mgr.compute_deps_display_items()
        self.finished.emit(items_to_display)


class DependencyManager:
    def __init__(self, ktools_instance):
        self.ktools = ktools_instance
        self.pip_cmd = [sys.executable, "-m", "pip"]
        self.is_installing = False
        self.worker = None
        self._uninstall_workers = []
        self._scan_worker = None
        self._cached_deps_items = None
        self._install_callbacks = []

    def get_plugin_dependencies_map(self):
        plugin_deps_map = {}
        if not os.path.exists(PLUGINS_DIR):
            return {}
        for name in os.listdir(PLUGINS_DIR):
            if name.startswith(".") or name == "__MACOSX":
                continue
            inf_path = os.path.join(PLUGINS_DIR, name, "inf.json")
            if os.path.exists(inf_path):
                try:
                    with open(inf_path, "r", encoding="utf-8") as f:
                        inf = json.load(f)
                        deps = inf.get("dependencies", [])
                        if isinstance(deps, list):
                            clean = [str(d).strip() for d in deps if str(d).strip() and str(d).lower() != "no deps"]
                            plugin_deps_map[name] = clean
                except Exception:
                    continue
        return plugin_deps_map

    def get_all_plugin_dependencies(self):
        deps_map = self.get_plugin_dependencies_map()
        all_deps = set()
        for deps in deps_map.values():
            for d in deps:
                all_deps.add(d)
        return all_deps

    def get_missing_plugin_dependencies(self):
        all_deps = self.get_all_plugin_dependencies()
        installed = get_installed_distributions()
        missing = []
        for d in all_deps:
            if normalize_name(d) not in installed:
                missing.append(d)
        return sorted(list(set(missing)))

    def is_package_installed(self, pkg_name):
        installed = get_installed_distributions()
        return normalize_name(pkg_name) in installed

    def check_and_install_missing(self, on_done=None):
        missing = self.get_missing_plugin_dependencies()
        if not missing:
            if on_done:
                on_done()
            return
        self.install_packages(missing, on_done=on_done)

    def compute_deps_display_items(self):
        plugin_deps_map = self.get_plugin_dependencies_map()
        direct_plugin_deps = set()
        for deps in plugin_deps_map.values():
            for d in deps:
                direct_plugin_deps.add(normalize_name(d))

        all_plugin_needed = resolve_transitive_dependencies(direct_plugin_deps)
        installed = get_installed_distributions()

        items_to_display = []
        seen = set()

        primary_core = ["pyqt6", "pyobjc-framework-cocoa", "pyobjc-framework-quartz"]
        for c in primary_core:
            norm = normalize_name(c)
            if norm in installed and norm not in seen:
                seen.add(norm)
                items_to_display.append({
                    "name": installed[norm].lower(),
                    "real_name": installed[norm],
                    "status": "core",
                    "can_delete": False
                })

        for p in sorted(direct_plugin_deps):
            norm = normalize_name(p)
            if norm in seen:
                continue
            seen.add(norm)
            if norm in installed:
                items_to_display.append({
                    "name": installed[norm].lower(),
                    "real_name": installed[norm],
                    "status": "in use",
                    "can_delete": True
                })
            else:
                items_to_display.append({
                    "name": p.lower(),
                    "real_name": p,
                    "status": "missing",
                    "can_delete": False
                })

        for norm, real_name in sorted(installed.items()):
            if norm in seen or is_system_package(norm):
                continue
            if norm not in all_plugin_needed:
                seen.add(norm)
                items_to_display.append({
                    "name": real_name.lower(),
                    "real_name": real_name,
                    "status": "unused",
                    "can_delete": True
                })

        items_to_display.sort(key=lambda x: x["name"])
        self._cached_deps_items = items_to_display
        return items_to_display

    def scan_deps_async(self, on_done):
        if self._scan_worker and self._scan_worker.isRunning():
            return
        worker = DepsScanWorker(self)
        self._scan_worker = worker

        def _done(items):
            self._scan_worker = None
            worker.deleteLater()
            on_done(items)

        worker.finished.connect(_done)
        worker.start()

    def _flush_callbacks(self):
        cbs = list(self._install_callbacks)
        self._install_callbacks.clear()
        for cb in cbs:
            try:
                cb()
            except Exception as e:
                print(f"dependency manager callback error: {e}")

    def install_packages(self, to_install, on_done=None):
        if on_done:
            self._install_callbacks.append(on_done)
        if self.is_installing:
            return
        if not to_install:
            self._flush_callbacks()
            return
        self.is_installing = True
        print(f"dependency manager: starting installation of: {to_install}")
        self.ktools.notify(f"installing {len(to_install)} dependencies...")

        if hasattr(self.ktools, "manager"):
            self.ktools.manager.show_install_progress(len(to_install))

        self.worker = InstallWorker(self, to_install)
        if hasattr(self.ktools, "manager"):
            self.worker.package_started.connect(self.ktools.manager.update_install_progress)
        self.worker.finished.connect(self._on_install_finished)
        self.worker.finished.connect(self.worker.deleteLater)
        self.worker.start()

    def _on_install_finished(self, installed_pkgs, failed_pkgs):
        self.is_installing = False
        importlib.invalidate_caches()
        if hasattr(self.ktools, "manager"):
            self.ktools.manager.hide_install_progress()
            self.ktools.manager._deps_dirty = True
        if installed_pkgs:
            print(f"dependency manager: {len(installed_pkgs)} pkgs installed")
        if failed_pkgs:
            print(f"dependency manager: failed to install: {failed_pkgs}")
            self.ktools.notify(f"failed to install: {', '.join(failed_pkgs)}")
        self._flush_callbacks()

    def uninstall_packages_async(self, packages, on_done=None):
        if not packages:
            if on_done:
                on_done(False, "")
            return
        worker = UninstallWorker(self.pip_cmd, packages)
        self._uninstall_workers.append(worker)

        def _done(pkgs, ok, err):
            if worker in self._uninstall_workers:
                self._uninstall_workers.remove(worker)
            worker.deleteLater()
            if hasattr(self.ktools, "manager") and self.ktools.manager:
                self.ktools.manager._deps_dirty = True
            if on_done:
                on_done(ok, err)

        worker.finished.connect(_done)
        worker.start()

    def cleanup_unused(self, async_exec=True):
        if sys.prefix == sys.base_prefix:
            print("dependency manager: outside venv, skipping cleanup")
            return

        installed_map = get_installed_distributions()
        protected = {normalize_name(p) for p in core_deps + base_deps}
        plugin_deps = self.get_all_plugin_dependencies()

        root_needed = list(protected) + list(plugin_deps)
        all_needed = resolve_transitive_dependencies(root_needed)

        unused_to_uninstall = []
        for norm_name, real_name in installed_map.items():
            if is_system_package(norm_name):
                continue
            if norm_name not in all_needed:
                unused_to_uninstall.append(real_name)

        if unused_to_uninstall:
            print(f"dependency manager: cleanup of unused packages: {unused_to_uninstall}")
            if async_exec:
                def _on_cleanup(ok, err):
                    if ok:
                        print("dependency manager: cleanup finished")
                        if hasattr(self.ktools, "manager") and self.ktools.manager:
                            self.ktools.manager.refresh_deps_tab()
                    else:
                        print(f"dependency manager: cleanup error: {err}")
                self.uninstall_packages_async(unused_to_uninstall, on_done=_on_cleanup)
            else:
                cmd = self.pip_cmd + ["uninstall", "-y"] + unused_to_uninstall
                res = subprocess.run(cmd, capture_output=True, text=True)
                if res.returncode == 0:
                    print("dependency manager: cleanup finished")
                else:
                    print(f"dependency manager: cleanup error: {res.stderr}")
                importlib.invalidate_caches()
