import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from PyQt6.QtCore import QObject, QThread, QTimer, Qt, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import QApplication
from modules.initiator import BASE_DIR, PLUGINS_DIR
from modules.securityman import SafeArchiveExtractor, SecurityError, SecurityValidator, SemVer


def read_core_version(core_dir):
    inf_path = os.path.join(core_dir, "inf.json")
    if os.path.isfile(inf_path):
        try:
            with open(inf_path, "r", encoding="utf-8") as f:
                d = json.load(f)
                return d.get("version", "2.0.0")
        except Exception:
            pass
    return "2.0.0"


class ImageCache:
    _instance = None

    def __init__(self):
        self.cache_dir = os.path.expanduser("~/.cache/ktools/img_cache")
        os.makedirs(self.cache_dir, exist_ok=True)
        self.memory_cache = {}
        self.max_memory_items = 24

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            cls._instance = ImageCache()
        return cls._instance

    def clear_memory(self):
        self.memory_cache.clear()

    def get_local_path(self, url):
        if not url:
            return ""
        if os.path.isfile(url):
            return url
        url_hash = hashlib.sha256(url.encode("utf-8")).hexdigest()
        ext = os.path.splitext(urllib.parse.urlparse(url).path)[1]
        if not ext or len(ext) > 5:
            ext = ".png"
        return os.path.join(self.cache_dir, f"{url_hash}{ext}")

    def get_pixmap(self, url, max_w=None, max_h=None):
        if not url:
            return None
        cache_key = f"{url}_{max_w}_{max_h}"
        if cache_key in self.memory_cache:
            pix = self.memory_cache.pop(cache_key)
            self.memory_cache[cache_key] = pix
            return pix

        local_path = self.get_local_path(url)
        if os.path.isfile(local_path):
            pix = QPixmap(local_path)
            if not pix.isNull():
                if max_w or max_h:
                    target_w = max_w if max_w is not None else 10000
                    target_h = max_h if max_h is not None else 10000
                    pix = pix.scaled(target_w, target_h, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
                while len(self.memory_cache) >= self.max_memory_items:
                    oldest_key = next(iter(self.memory_cache))
                    del self.memory_cache[oldest_key]
                self.memory_cache[cache_key] = pix
                return pix
        return None


class DownloadWorker(QThread):
    progress = pyqtSignal(int, int, float, str)
    finished = pyqtSignal(bool, str, str)

    def __init__(self, url, label="downloading"):
        super().__init__()
        self.url = url
        self.label = label
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    def run(self):
        temp_file = None
        try:
            valid_url = SecurityValidator.validate_url(self.url, check_dns=False)
            req = urllib.request.Request(
                valid_url,
                headers={"User-Agent": "ktools-updater/1.0"}
            )
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".ktools_download")
            temp_path = temp_file.name

            with SecurityValidator.open_url(req, timeout=30) as response:
                total_bytes = int(response.headers.get("Content-Length", 0))
                bytes_downloaded = 0
                start_time = time.time()
                last_update_time = start_time
                last_bytes = 0

                while not self._is_cancelled:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    temp_file.write(chunk)
                    bytes_downloaded += len(chunk)

                    now = time.time()
                    if now - last_update_time >= 0.1 or bytes_downloaded == total_bytes:
                        elapsed = now - last_update_time
                        speed = (bytes_downloaded - last_bytes) / max(elapsed, 0.001)
                        last_update_time = now
                        last_bytes = bytes_downloaded

                        if total_bytes > 0:
                            percent = int((bytes_downloaded / total_bytes) * 100)
                            mb_done = bytes_downloaded / (1024 * 1024)
                            mb_total = total_bytes / (1024 * 1024)
                            mb_speed = speed / (1024 * 1024)
                            status_text = (
                                f"{self.label}: {mb_done:.1f} MB / {mb_total:.1f} MB ({percent}%) • {mb_speed:.1f} MB/s"
                            )
                        else:
                            mb_done = bytes_downloaded / (1024 * 1024)
                            mb_speed = speed / (1024 * 1024)
                            status_text = f"{self.label}: {mb_done:.1f} MB • {mb_speed:.1f} MB/s"

                        self.progress.emit(bytes_downloaded, total_bytes, speed, status_text)

            temp_file.close()

            if self._is_cancelled:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
                self.finished.emit(False, "Download cancelled", "")
                return

            self.finished.emit(True, "", temp_path)
        except Exception as e:
            if temp_file and os.path.exists(temp_file.name):
                try:
                    os.remove(temp_file.name)
                except Exception:
                    pass
            self.finished.emit(False, str(e), "")


class ImageDownloadWorker(QThread):
    image_loaded = pyqtSignal(str, str)

    def __init__(self, urls):
        super().__init__()
        self.urls = urls

    def run(self):
        cache = ImageCache.get_instance()
        for url in self.urls:
            if not url or not url.startswith("http"):
                continue
            local_path = cache.get_local_path(url)
            if not os.path.exists(local_path):
                tmp_path = local_path + f".tmp_{int(time.time() * 1000)}"
                try:
                    valid_url = SecurityValidator.validate_url(url, check_dns=False)
                    req = urllib.request.Request(valid_url, headers={"User-Agent": "ktools-updater/1.0"})
                    with SecurityValidator.open_url(req, timeout=10) as resp, open(tmp_path, "wb") as out_f:
                        shutil.copyfileobj(resp, out_f)
                    os.replace(tmp_path, local_path)
                    self.image_loaded.emit(url, local_path)
                except Exception:
                    if os.path.exists(tmp_path):
                        try:
                            os.remove(tmp_path)
                        except Exception:
                            pass
                    continue
            else:
                self.image_loaded.emit(url, local_path)


class RepoCheckWorker(QThread):
    finished = pyqtSignal(bool, str, dict, list)

    def __init__(self, repo_url, installed_plugins, core_version, repo_name=""):
        super().__init__()
        self.repo_url = repo_url
        self.installed_plugins = installed_plugins
        self.core_version = core_version
        self.repo_name = repo_name

    def _parse_github_repo(self, repo_url):
        clean_url = repo_url.strip().rstrip("/")
        parsed = urllib.parse.urlparse(clean_url)
        if parsed.scheme.lower() in ("http", "https") and (parsed.hostname or "").lower() in ("github.com", "www.github.com"):
            parts = [p for p in parsed.path.strip("/").split("/") if p]
            if len(parts) >= 2:
                owner = parts[0]
                repo = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
                userinfo = parsed.netloc.rsplit("@", 1)[0] + "@" if "@" in parsed.netloc else ""
                return owner, repo, userinfo
        match_short = re.match(r"^([a-zA-Z0-9_-]+)/([a-zA-Z0-9_.-]+)$", clean_url)
        if match_short:
            return match_short.group(1), match_short.group(2), ""
        return None

    def _resolve_raw_root(self, repo_url):
        clean_url = repo_url.strip().rstrip("/")
        parsed = urllib.parse.urlparse(clean_url)
        if parsed.scheme.lower() == "https" and (parsed.hostname or "").lower() == "raw.githubusercontent.com":
            return clean_url
        gh = self._parse_github_repo(clean_url)
        if gh:
            owner, repo, userinfo = gh
            return f"https://{userinfo}raw.githubusercontent.com/{owner}/{repo}/main"
        return clean_url

    def _fetch_text(self, url):
        valid_url = SecurityValidator.validate_url(url, check_dns=False)
        req = urllib.request.Request(valid_url, headers={"User-Agent": "ktools-updater/1.0"})
        with SecurityValidator.open_url(req, timeout=10) as resp:
            return resp.read().decode("utf-8", errors="replace")

    def _fetch_json(self, url):
        return json.loads(self._fetch_text(url))

    def _parse_manifest_items(self, repo_manifest, raw_root):
        parsed_items = {}
        if not isinstance(repo_manifest, dict):
            return parsed_items
        raw_plugins = repo_manifest.get("plugins")
        if raw_plugins is None:
            raw_plugins = repo_manifest.get("items")
        if isinstance(raw_plugins, dict):
            for k, v in raw_plugins.items():
                if isinstance(v, dict):
                    parsed_items[k] = dict(v)
        elif isinstance(raw_plugins, list):
            for entry in raw_plugins:
                if isinstance(entry, dict):
                    key = entry.get("id") or entry.get("name")
                    if key:
                        parsed_items[str(key)] = dict(entry)
        ktools_core = repo_manifest.get("ktools")
        if isinstance(ktools_core, dict):
            parsed_items["ktools"] = dict(ktools_core)
        for _, item_data in parsed_items.items():
            dl = item_data.get("download_url")
            if isinstance(dl, str) and dl and not dl.startswith(("http://", "https://")):
                item_data["download_url"] = urllib.parse.urljoin(raw_root.rstrip("/") + "/", dl)
        return parsed_items

    def _discover_from_html_index(self, base_root):
        items = {}
        try:
            body = self._fetch_text(base_root + "/")
        except Exception:
            try:
                body = self._fetch_text(base_root)
            except Exception:
                return items
        stripped = body.lstrip()
        if stripped.startswith("{"):
            try:
                manifest = json.loads(stripped)
                return self._parse_manifest_items(manifest, base_root)
            except Exception:
                pass
        base_slash = base_root.rstrip("/") + "/"
        base_parsed = urllib.parse.urlparse(base_slash)
        hrefs = re.findall(r'href\s*=\s*["\']([^"\']+)["\']', body, flags=re.IGNORECASE)
        seen_dirs = []
        seen_set = set()
        for href in hrefs:
            if not href or href.startswith(("#", "?", "mailto:", "javascript:")):
                continue
            joined = urllib.parse.urljoin(base_slash, href)
            child_parsed = urllib.parse.urlparse(joined)
            if child_parsed.scheme != base_parsed.scheme or child_parsed.netloc != base_parsed.netloc:
                continue
            if not child_parsed.path.startswith(base_parsed.path):
                continue
            rel = child_parsed.path[len(base_parsed.path):].strip("/")
            if not rel or "/" in rel or rel in (".", "..") or rel.startswith("."):
                continue
            if not child_parsed.path.endswith("/") and "." in rel:
                continue
            if rel not in seen_set:
                seen_set.add(rel)
                seen_dirs.append(rel)
        for item_name in seen_dirs:
            try:
                inf = self._fetch_json(f"{base_root}/{item_name}/inf.json")
                if isinstance(inf, dict):
                    if "download_url" not in inf:
                        inf["download_url"] = f"{base_root}/{item_name}/{item_name}.zip"
                    elif isinstance(inf["download_url"], str) and not inf["download_url"].startswith(("http://", "https://")):
                        inf["download_url"] = urllib.parse.urljoin(f"{base_root}/{item_name}/", inf["download_url"])
                    items[item_name] = inf
            except Exception:
                pass
        return items

    def _discover_from_git_forge(self, repo_url):
        items = {}
        clean = repo_url.strip().rstrip("/")
        parsed = urllib.parse.urlparse(clean)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            return items
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if len(parts) < 2:
            return items
        owner, repo = parts[0], parts[1]
        if repo.endswith(".git"):
            repo = repo[:-4]
        origin = f"{parsed.scheme}://{parsed.netloc}"
        api_url = f"{origin}/api/v1/repos/{owner}/{repo}/contents"
        try:
            contents = self._fetch_json(api_url)
        except Exception:
            return items
        if not isinstance(contents, list):
            return items
        branch = "main"
        try:
            repo_meta = self._fetch_json(f"{origin}/api/v1/repos/{owner}/{repo}")
            if isinstance(repo_meta, dict) and repo_meta.get("default_branch"):
                branch = str(repo_meta["default_branch"])
        except Exception:
            pass
        raw_base = f"{origin}/{owner}/{repo}/raw/branch/{branch}"
        for entry in contents:
            if isinstance(entry, dict) and entry.get("type") == "dir":
                item_name = entry.get("name")
                if not item_name or item_name.startswith("."):
                    continue
                try:
                    inf = self._fetch_json(f"{raw_base}/{item_name}/inf.json")
                    if isinstance(inf, dict):
                        if "download_url" not in inf:
                            inf["download_url"] = f"{raw_base}/{item_name}/{item_name}.zip"
                        items[item_name] = inf
                except Exception:
                    pass
        return items, raw_base

    def run(self):
        try:
            raw_root = self._resolve_raw_root(self.repo_url)
            repo_manifest = None
            manifest_base = raw_root
            if raw_root.lower().endswith(".json"):
                manifest_base = raw_root.rsplit("/", 1)[0]
                try:
                    repo_manifest = self._fetch_json(raw_root)
                except Exception:
                    repo_manifest = None
            else:
                for cand_name in ("repo.json", "index.json"):
                    try:
                        repo_manifest = self._fetch_json(f"{raw_root}/{cand_name}")
                        break
                    except Exception:
                        repo_manifest = None

            items = {}
            if repo_manifest and isinstance(repo_manifest, dict):
                items = self._parse_manifest_items(repo_manifest, manifest_base)
                raw_root = manifest_base
            else:
                gh = self._parse_github_repo(self.repo_url)
                if gh:
                    owner, repo, userinfo = gh
                    api_url = f"https://{userinfo}api.github.com/repos/{owner}/{repo}/contents"
                    contents = self._fetch_json(api_url)
                    if isinstance(contents, list):
                        for entry in contents:
                            if entry.get("type") == "dir":
                                item_name = entry.get("name")
                                try:
                                    inf = self._fetch_json(f"{raw_root}/{item_name}/inf.json")
                                    inf["download_url"] = f"{raw_root}/{item_name}/{item_name}.zip"
                                    items[item_name] = inf
                                except Exception:
                                    pass
                else:
                    items = self._discover_from_html_index(raw_root)
                    if not items:
                        forge_res = self._discover_from_git_forge(self.repo_url)
                        if isinstance(forge_res, tuple) and forge_res[0]:
                            items, raw_root = forge_res

            if not items:
                self.finished.emit(False, "Repository structure is empty or invalid", {}, [])
                return

            updates_available = []
            sanitized_items = {}
            for raw_id, item_data in items.items():
                if not isinstance(item_data, dict):
                    continue
                if raw_id == "ktools":
                    item_id = "ktools"
                else:
                    try:
                        item_id = SecurityValidator.sanitize_name(raw_id)
                    except SecurityError:
                        continue
                sanitized_items[item_id] = item_data
                remote_ver = item_data.get("version", "1.0.0")
                item_data["id"] = item_id
                item_data["raw_root"] = raw_root
                if "download_url" not in item_data:
                    item_data["download_url"] = f"{raw_root}/{item_id}/{item_id}.zip"

                if item_id == "ktools":
                    if SemVer.is_newer(remote_ver, self.core_version):
                        item_data["current_version"] = self.core_version
                        item_data["update_available"] = True
                        updates_available.append(item_data)
                    else:
                        item_data["current_version"] = self.core_version
                        item_data["update_available"] = False
                else:
                    installed_ver = self.installed_plugins.get(item_id, None)
                    if installed_ver is not None:
                        item_data["current_version"] = installed_ver
                        if SemVer.is_newer(remote_ver, installed_ver):
                            item_data["update_available"] = True
                            updates_available.append(item_data)
                        else:
                            item_data["update_available"] = False
                    else:
                        item_data["current_version"] = None
                        item_data["update_available"] = False

            repo_result = {
                "name": self.repo_name,
                "url": self.repo_url,
                "raw_root": raw_root,
                "items": sanitized_items
            }
            self.finished.emit(True, "", repo_result, updates_available)
        except Exception as e:
            self.finished.emit(False, str(e), {}, [])


class BatchUpdateWorker(QThread):
    queue_progress = pyqtSignal(int, int, str, int, int, float, str)
    plugin_updated = pyqtSignal(str, bool, str)
    all_finished = pyqtSignal(list)

    def __init__(self, updates_queue, plugins_dir, core_dir, core_version=None):
        super().__init__()
        self.queue = updates_queue
        self.plugins_dir = plugins_dir
        self.core_dir = core_dir
        self.core_version = core_version
        self._is_cancelled = False

    def cancel(self):
        self._is_cancelled = True

    def _download_file(self, url, label, idx, total_items, item_id):
        temp_file = None
        try:
            valid_url = SecurityValidator.validate_url(url, check_dns=False)
            req = urllib.request.Request(
                valid_url,
                headers={"User-Agent": "ktools-updater/1.0"}
            )
            temp_file = tempfile.NamedTemporaryFile(delete=False, suffix=".ktools_download")
            temp_path = temp_file.name

            with SecurityValidator.open_url(req, timeout=30) as response:
                total_bytes = int(response.headers.get("Content-Length", 0))
                bytes_downloaded = 0
                start_time = time.time()
                last_update_time = start_time
                last_bytes = 0

                while not self._is_cancelled:
                    chunk = response.read(65536)
                    if not chunk:
                        break
                    temp_file.write(chunk)
                    bytes_downloaded += len(chunk)

                    now = time.time()
                    if now - last_update_time >= 0.1 or bytes_downloaded == total_bytes:
                        elapsed = now - last_update_time
                        speed = (bytes_downloaded - last_bytes) / max(elapsed, 0.001)
                        last_update_time = now
                        last_bytes = bytes_downloaded

                        if total_bytes > 0:
                            percent = int((bytes_downloaded / total_bytes) * 100)
                            mb_done = bytes_downloaded / (1024 * 1024)
                            mb_total = total_bytes / (1024 * 1024)
                            mb_speed = speed / (1024 * 1024)
                            status_text = (
                                f"{label}: {mb_done:.1f} MB / {mb_total:.1f} MB ({percent}%) • {mb_speed:.1f} MB/s"
                            )
                        else:
                            mb_done = bytes_downloaded / (1024 * 1024)
                            mb_speed = speed / (1024 * 1024)
                            status_text = f"{label}: {mb_done:.1f} MB • {mb_speed:.1f} MB/s"

                        self.queue_progress.emit(idx + 1, total_items, item_id, bytes_downloaded, total_bytes, speed, status_text)

            temp_file.close()

            if self._is_cancelled:
                if os.path.exists(temp_path):
                    try:
                        os.remove(temp_path)
                    except Exception:
                        pass
                return False, "Download cancelled", ""

            return True, "", temp_path
        except Exception as e:
            if temp_file and os.path.exists(temp_file.name):
                try:
                    os.remove(temp_file.name)
                except Exception:
                    pass
            return False, str(e), ""

    def run(self):
        results = []
        ordered_queue = [item for item in self.queue if item.get("id") == "ktools"] + [
            item for item in self.queue if item.get("id") != "ktools"
        ]
        total_items = len(ordered_queue)
        effective_core_ver = self.core_version or read_core_version(self.core_dir)

        for idx, item in enumerate(ordered_queue):
            if self._is_cancelled:
                break

            item_id = item.get("id")
            if not item_id or not isinstance(item_id, str):
                continue

            is_core = (item_id == "ktools")
            if not is_core:
                try:
                    item_id = SecurityValidator.sanitize_name(item_id)
                except SecurityError:
                    results.append({"id": str(item_id), "success": False, "error": "Invalid plugin id"})
                    continue
                target_dir = os.path.abspath(os.path.join(self.plugins_dir, item_id))
                if os.path.commonpath([self.plugins_dir, target_dir]) != self.plugins_dir:
                    results.append({"id": item_id, "success": False, "error": "Path traversal detected"})
                    continue
                ok, compat_err = SemVer.check_ktools_requirement(item_id, item.get("ktools_version"), effective_core_ver)
                if not ok:
                    results.append({"id": item_id, "success": False, "error": compat_err, "error_code": "ktools_too_old"})
                    self.plugin_updated.emit(item_id, False, compat_err)
                    continue
            else:
                target_dir = self.core_dir

            download_url = item.get("download_url")
            label = f"downloading {item_id}"

            download_success, err_msg, temp_path = self._download_file(download_url, label, idx, total_items, item_id)

            if not download_success or not temp_path:
                results.append({"id": item_id, "success": False, "error": err_msg})
                self.plugin_updated.emit(item_id, False, err_msg)
                continue

            try:
                self.queue_progress.emit(idx + 1, total_items, item_id, 100, 100, 0.0, f"extracting & verifying {item_id}...")
                if not is_core:
                    _, zip_inf = SecurityValidator.read_zip_manifest(temp_path)
                    ok, compat_err = SemVer.check_ktools_requirement(item_id, zip_inf.get("ktools_version"), effective_core_ver)
                    if not ok:
                        results.append({"id": item_id, "success": False, "error": compat_err, "error_code": "ktools_too_old"})
                        self.plugin_updated.emit(item_id, False, compat_err)
                        continue
                    if os.path.isdir(self.plugins_dir) and not os.path.exists(target_dir):
                        for entry in os.listdir(self.plugins_dir):
                            if entry.startswith(".") or entry == "__MACOSX":
                                continue
                            edir = os.path.join(self.plugins_dir, entry)
                            if not os.path.isdir(edir) or edir == target_dir:
                                continue
                            inf_p = os.path.join(edir, "inf.json")
                            if os.path.isfile(inf_p):
                                try:
                                    with open(inf_p, "r", encoding="utf-8") as f:
                                        d = json.load(f)
                                        if d.get("id") == item_id or d.get("name") == item_id:
                                            os.rename(edir, target_dir)
                                            break
                                except Exception:
                                    pass

                SafeArchiveExtractor.extract(temp_path, target_dir, is_core=is_core)
                if is_core:
                    effective_core_ver = read_core_version(self.core_dir)
                results.append({"id": item_id, "success": True, "error": ""})
                self.plugin_updated.emit(item_id, True, "")
            except Exception as e:
                results.append({"id": item_id, "success": False, "error": str(e)})
                self.plugin_updated.emit(item_id, False, str(e))
            finally:
                if os.path.exists(temp_path):
                    try:
                        os.remove(temp_path)
                    except Exception:
                        pass

        self.all_finished.emit(results)


class RepositoryManager(QObject):
    updates_found = pyqtSignal(list)
    check_started = pyqtSignal()
    check_finished = pyqtSignal(list, str)
    repo_list_changed = pyqtSignal()
    core_update_ready = pyqtSignal(dict)

    DEFAULT_OFFICIAL_REPO = {
        "name": "official",
        "url": "https://github.com/kriaiss/ktools-official-repository",
        "is_default": True
    }

    def __init__(self, ktools):
        super().__init__()
        self.ktools = ktools
        self.base_dir = BASE_DIR
        self.plugins_dir = PLUGINS_DIR
        self.settings_path = os.path.join(self.base_dir, "ktools_settings.json")
        self.cache_dir = os.path.expanduser("~/.cache/ktools")
        os.makedirs(self.cache_dir, exist_ok=True)

        self.settings = {}
        self.cached_repos_data = {}
        self.available_updates = []
        self.core_update = None
        self._active_worker = None
        self._batch_worker = None

        self._load_settings()

        self.check_timer = QTimer(self)
        self.check_timer.setInterval(1800 * 1000)
        self.check_timer.timeout.connect(self._on_timer_check)
        self.check_timer.start()

        QTimer.singleShot(2500, self._startup_check)

    def _load_settings(self):
        default_settings = {
            "repositories": [dict(self.DEFAULT_OFFICIAL_REPO)],
            "auto_check_updates": True,
            "check_interval_hours": 24,
            "last_update_check_timestamp": 0
        }
        if os.path.exists(self.settings_path):
            try:
                with open(self.settings_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        self.settings = {**default_settings, **data}
                    else:
                        self.settings = default_settings
            except Exception:
                self.settings = default_settings
        else:
            self.settings = default_settings
            self._save_settings()

        repos = self.settings.get("repositories", [])
        if not any(r.get("name") == "official" for r in repos):
            repos.insert(0, dict(self.DEFAULT_OFFICIAL_REPO))
            self.settings["repositories"] = repos
            self._save_settings()

    def _save_settings(self):
        try:
            with open(self.settings_path, "w", encoding="utf-8") as f:
                json.dump(self.settings, f, indent=4, ensure_ascii=False)
        except Exception as e:
            print(f"ktools: failed to save ktools_settings.json: {e}")

    def get_repositories(self):
        return list(self.settings.get("repositories", []))

    def get_installed_plugins_dict(self):
        installed = {}
        if not os.path.isdir(self.plugins_dir):
            return installed
        for name in os.listdir(self.plugins_dir):
            if name.startswith(".") or name == "__MACOSX":
                continue
            p_path = os.path.join(self.plugins_dir, name)
            if os.path.isdir(p_path):
                inf_path = os.path.join(p_path, "inf.json")
                if os.path.isfile(inf_path):
                    try:
                        with open(inf_path, "r", encoding="utf-8") as f:
                            d = json.load(f)
                            ver = d.get("version", "1.0.0")
                            for key in [name, d.get("id"), d.get("name")]:
                                if key:
                                    if key in installed:
                                        if SemVer.is_newer(ver, installed[key]):
                                            installed[key] = ver
                                    else:
                                        installed[key] = ver
                    except Exception:
                        if name not in installed:
                            installed[name] = "1.0.0"
        return installed

    def sync_installed_status(self):
        installed = self.get_installed_plugins_dict()
        core_ver = self.get_core_version()
        new_updates = []

        for _, repo_data in self.cached_repos_data.items():
            items = repo_data.get("items", {})
            for item_id, item_data in items.items():
                remote_ver = item_data.get("version", "1.0.0")
                if item_id == "ktools":
                    item_data["current_version"] = core_ver
                    if SemVer.is_newer(remote_ver, core_ver):
                        item_data["update_available"] = True
                        if not any(u.get("id") == "ktools" for u in new_updates):
                            new_updates.append(item_data)
                    else:
                        item_data["update_available"] = False
                else:
                    cur_ver = installed.get(item_id, None)
                    if cur_ver is None and item_data.get("id"):
                        cur_ver = installed.get(item_data.get("id"), None)
                    if cur_ver is None and item_data.get("name"):
                        cur_ver = installed.get(item_data.get("name"), None)
                    item_data["current_version"] = cur_ver
                    if cur_ver is not None:
                        if SemVer.is_newer(remote_ver, cur_ver):
                            item_data["update_available"] = True
                            if not any(u.get("id") == item_id for u in new_updates):
                                new_updates.append(item_data)
                        else:
                            item_data["update_available"] = False
                    else:
                        item_data["update_available"] = False

        self.available_updates = [u for u in new_updates if u.get("id") != "ktools"]
        core_up = next((u for u in new_updates if u.get("id") == "ktools"), None)
        self.core_update = core_up

    def get_core_version(self):
        return read_core_version(self.base_dir)

    def check_item_compatibility(self, item_data, core_version=None):
        if not isinstance(item_data, dict):
            return True, ""
        item_id = item_data.get("id") or item_data.get("name") or ""
        cur_core = core_version if core_version is not None else self.get_core_version()
        return SemVer.check_ktools_requirement(item_id, item_data.get("ktools_version"), cur_core)

    def add_repository(self, name, url, on_done=None):
        name = SecurityValidator.sanitize_name(name)
        url = SecurityValidator.validate_url(url, check_dns=False)

        repos = self.settings.get("repositories", [])
        for r in repos:
            if r["name"].lower() == name.lower() or r["url"].lower() == url.lower():
                raise SecurityError("Repository with this name or URL already exists")

        installed = self.get_installed_plugins_dict()
        worker = RepoCheckWorker(url, installed, self.get_core_version(), repo_name=name)

        def on_check_finished(success, err, repo_data, updates):
            if success:
                repos.append({
                    "name": name,
                    "url": url,
                    "is_default": False
                })
                self.settings["repositories"] = repos
                self._save_settings()
                self.cached_repos_data[name] = repo_data
                self.sync_installed_status()
                self.repo_list_changed.emit()
                if on_done:
                    on_done(True, "")
            else:
                if on_done:
                    on_done(False, err)
            worker.deleteLater()

        worker.finished.connect(on_check_finished)
        worker.start()

    def remove_repository(self, name):
        repos = self.settings.get("repositories", [])
        new_repos = [r for r in repos if r["name"].lower() != name.lower() or r.get("is_default", False)]
        self.settings["repositories"] = new_repos
        self._save_settings()
        if name in self.cached_repos_data:
            del self.cached_repos_data[name]
        self.sync_installed_status()
        self.repo_list_changed.emit()

    def _startup_check(self):
        if not self.settings.get("auto_check_updates", True):
            return
        if self.settings.get("check_interval_hours", 24) <= 0:
            return
        self.check_all_repositories(notify_if_found=True)

    def _on_timer_check(self):
        if not self.settings.get("auto_check_updates", True):
            return
        interval_hours = self.settings.get("check_interval_hours", 24)
        if interval_hours <= 0:
            return
        last_check = self.settings.get("last_update_check_timestamp", 0)
        interval_sec = interval_hours * 3600
        if time.time() - last_check >= interval_sec:
            self.check_all_repositories(notify_if_found=True)

    def set_check_interval(self, hours):
        if hours <= 0:
            self.settings["auto_check_updates"] = False
            self.settings["check_interval_hours"] = 0
        else:
            self.settings["auto_check_updates"] = True
            self.settings["check_interval_hours"] = hours
        self._save_settings()

    def check_all_repositories(self, notify_if_found=False, on_complete=None):
        if self._active_worker and self._active_worker.isRunning():
            if on_complete:
                on_complete(self.get_all_pending_updates(), "already checking")
            return

        self.check_started.emit()
        repos = self.get_repositories()
        if not repos:
            self.check_finished.emit([], "")
            if on_complete:
                on_complete([], "")
            return

        installed = self.get_installed_plugins_dict()
        core_ver = self.get_core_version()
        all_updates = []
        repo_errors = []
        repo_idx = 0

        def check_next_repo():
            nonlocal repo_idx
            if repo_idx >= len(repos):
                self.settings["last_update_check_timestamp"] = int(time.time())
                self._save_settings()
                self.sync_installed_status()
                total_updates = self.get_all_pending_updates()

                if total_updates and notify_if_found:
                    self.ktools.notify("updates found")
                    self.updates_found.emit(total_updates)

                err_summary = "; ".join(repo_errors) if len(repo_errors) == len(repos) else ""
                self.check_finished.emit(total_updates, err_summary)
                if on_complete:
                    on_complete(total_updates, err_summary)
                return

            repo_info = repos[repo_idx]
            repo_idx += 1
            worker = RepoCheckWorker(repo_info["url"], installed, core_ver, repo_name=repo_info["name"])
            self._active_worker = worker

            def on_sub_finished(success, err, data, updates):
                if success:
                    self.cached_repos_data[repo_info["name"]] = data
                    for u in updates:
                        if not any(x["id"] == u["id"] for x in all_updates):
                            all_updates.append(u)
                else:
                    repo_errors.append(f"{repo_info['name']}: {err}")
                worker.deleteLater()
                self._active_worker = None
                check_next_repo()

            worker.finished.connect(on_sub_finished)
            worker.start()

        check_next_repo()

    def get_all_pending_updates(self):
        queue = list(self.available_updates)
        if self.core_update and not any(u.get("id") == "ktools" for u in queue):
            queue.append(self.core_update)
        return queue

    def update_plugin(self, plugin_data, on_progress=None, on_done=None):
        queue = [plugin_data]
        self._run_batch(queue, on_progress=on_progress, on_done=on_done)

    def update_all(self, on_progress=None, on_done=None):
        queue = self.get_all_pending_updates()
        if not queue:
            if on_done:
                on_done([])
            return
        self._run_batch(queue, on_progress=on_progress, on_done=on_done)

    def _run_batch(self, queue, on_progress=None, on_done=None):
        if self._batch_worker and self._batch_worker.isRunning():
            return

        worker = BatchUpdateWorker(queue, self.plugins_dir, self.base_dir, core_version=self.get_core_version())
        self._batch_worker = worker

        if on_progress:
            worker.queue_progress.connect(on_progress)

        def on_all_done(results):
            has_core_update = any(r["id"] == "ktools" and r["success"] for r in results)
            self._batch_worker.deleteLater()
            self._batch_worker = None
            self.sync_installed_status()

            if has_core_update:
                if on_done:
                    on_done(results)
                QTimer.singleShot(1200, self.restart_ktools)
            elif any(r.get("success") for r in results):
                def after_reload():
                    if on_done:
                        on_done(results)
                self.ktools.reload_all(on_done=after_reload)
            else:
                if on_done:
                    on_done(results)

        worker.all_finished.connect(on_all_done)
        worker.start()

    def restart_ktools(self):
        try:
            if hasattr(self, "check_timer"):
                self.check_timer.stop()
            if hasattr(self.ktools, "cleanup_timer"):
                self.ktools.cleanup_timer.stop()
            if hasattr(self.ktools, "screen_change_timer"):
                self.ktools.screen_change_timer.stop()
            if hasattr(self.ktools, "hotkey_mgr"):
                self.ktools.hotkey_mgr.unload()
            if hasattr(self.ktools, "screen_notif_center") and hasattr(self.ktools, "notif_observer"):
                self.ktools.screen_notif_center.removeObserver_(self.ktools.notif_observer)
            if hasattr(self.ktools, "dist_center") and hasattr(self.ktools, "notif_observer"):
                self.ktools.dist_center.removeObserver_(self.ktools.notif_observer)
            for p in list(self.ktools.plugins.values()):
                if hasattr(p, "unload"):
                    p.unload()
            if hasattr(self.ktools, "tray") and self.ktools.tray:
                self.ktools.tray.hide()
            if hasattr(self.ktools, "manager") and self.ktools.manager:
                self.ktools.manager.hide()
        except Exception:
            pass

        os.environ.pop("_KTOOLS_DEP_CHECKED", None)

        env = os.environ.copy()
        python = sys.executable
        entry_rel = "main.py"
        inf_path = os.path.join(self.base_dir, "inf.json")
        if os.path.isfile(inf_path):
            try:
                with open(inf_path, "r", encoding="utf-8") as f:
                    inf_d = json.load(f)
                    cand = str(inf_d.get("entrypoint") or inf_d.get("entry") or "main.py").strip()
                    if cand and not os.path.isabs(cand):
                        cand_abs = os.path.abspath(os.path.join(self.base_dir, cand))
                        if os.path.commonpath([self.base_dir, cand_abs]) == self.base_dir and os.path.isfile(cand_abs):
                            entry_rel = cand
            except Exception:
                pass
        main_script = os.path.abspath(os.path.join(self.base_dir, entry_rel))
        if os.path.isfile(main_script) and (not sys.argv or os.path.basename(sys.argv[0]) == "main.py" or not os.path.exists(sys.argv[0])):
            cmd = [python, main_script] + sys.argv[1:]
            launch_cwd = self.base_dir
        else:
            cmd = [python, os.path.abspath(sys.argv[0]) if sys.argv else main_script] + sys.argv[1:]
            launch_cwd = os.getcwd()

        subprocess.Popen(cmd, cwd=launch_cwd, env=env, start_new_session=True)

        app = QApplication.instance()
        if app:
            app.processEvents()
            app.quit()
        QTimer.singleShot(300, lambda: os._exit(0))
