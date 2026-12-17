import base64
import json
import os
import posixpath
import re
import shutil
import sys
import time
import urllib.parse
import urllib.request
import zipfile


class SecurityError(Exception):
    pass


class SemVer:
    @staticmethod
    def parse(version_str):
        if not version_str:
            return (0, 0, 0)
        s = str(version_str).strip()
        if s.startswith("v") or s.startswith("V"):
            s = s[1:]
        main_part = s.split("-")[0].split("+")[0]
        parts = []
        for x in main_part.split("."):
            digits = re.match(r"^(\d+)", x)
            if digits:
                parts.append(int(digits.group(1)))
            else:
                parts.append(0)
        while len(parts) < 3:
            parts.append(0)
        return tuple(parts[:3])

    @classmethod
    def compare(cls, v1, v2):
        p1 = cls.parse(v1)
        p2 = cls.parse(v2)
        if p1 < p2:
            return -1
        elif p1 > p2:
            return 1
        return 0

    @classmethod
    def is_newer(cls, remote_version, local_version):
        return cls.compare(remote_version, local_version) > 0

    @classmethod
    def check_ktools_requirement(cls, item_id, required_version, current_version):
        if str(item_id or "").strip() == "ktools" or not required_version:
            return True, ""
        req_str = str(required_version).strip()
        if not req_str:
            return True, ""
        if cls.is_newer(req_str, current_version):
            req_disp = req_str[1:] if req_str.lower().startswith("v") else req_str
            return False, f"your ktools is too old (needs v{req_disp}+)"
        return True, ""


class SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        valid_newurl = SecurityValidator.validate_url(newurl)
        clean_newurl, new_auth = SecurityValidator._split_url_auth(valid_newurl)
        new_req = super().redirect_request(req, fp, code, msg, headers, clean_newurl)
        if new_req is None:
            return None
        if new_auth:
            new_req.add_unredirected_header("Authorization", new_auth)
        else:
            old_auth = req.get_header("Authorization") or req.unredirected_hdrs.get("Authorization")
            old_p = urllib.parse.urlparse(req.full_url)
            new_p = urllib.parse.urlparse(clean_newurl)
            if old_auth and (old_p.scheme.lower(), (old_p.hostname or "").lower(), old_p.port) == (new_p.scheme.lower(), (new_p.hostname or "").lower(), new_p.port):
                new_req.add_unredirected_header("Authorization", old_auth)
            else:
                new_req.headers.pop("Authorization", None)
                new_req.unredirected_hdrs.pop("Authorization", None)
        return new_req


class SecurityValidator:
    @classmethod
    def validate_url(cls, url, check_dns=True):
        if not url or not isinstance(url, str):
            raise SecurityError("URL must be a non-empty string")
        parsed = urllib.parse.urlparse(url.strip())
        if parsed.scheme.lower() not in ("http", "https"):
            raise SecurityError("Only HTTP and HTTPS protocols are allowed")
        host = (parsed.hostname or "").lower()
        if not host:
            raise SecurityError("Invalid host in URL")
        try:
            _ = parsed.port
        except ValueError:
            raise SecurityError("Invalid port in URL")
        return parsed.geturl()

    @staticmethod
    def _split_url_auth(url):
        parsed = urllib.parse.urlparse(url)
        if parsed.username is None and parsed.password is None:
            return url, None
        user = urllib.parse.unquote(parsed.username or "")
        pwd = urllib.parse.unquote(parsed.password or "")
        token = base64.b64encode(f"{user}:{pwd}".encode("utf-8")).decode("ascii")
        host = parsed.hostname or ""
        if ":" in host and not host.startswith("["):
            host = f"[{host}]"
        netloc = f"{host}:{parsed.port}" if parsed.port is not None else host
        clean_url = urllib.parse.urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment))
        return clean_url, f"Basic {token}"

    @classmethod
    def open_url(cls, req_or_url, timeout=10):
        if isinstance(req_or_url, str):
            valid_url = cls.validate_url(req_or_url)
            clean_url, auth_header = cls._split_url_auth(valid_url)
            req = urllib.request.Request(clean_url, headers={"User-Agent": "ktools-updater/1.0"})
        else:
            valid_url = cls.validate_url(req_or_url.full_url)
            clean_url, auth_header = cls._split_url_auth(valid_url)
            if clean_url != req_or_url.full_url:
                headers = dict(req_or_url.header_items())
                req = urllib.request.Request(clean_url, data=req_or_url.data, headers=headers, method=req_or_url.get_method())
            else:
                req = req_or_url
            if not req.has_header("User-agent"):
                req.add_header("User-Agent", "ktools-updater/1.0")
        if auth_header and not req.has_header("Authorization"):
            req.add_unredirected_header("Authorization", auth_header)
        opener = urllib.request.build_opener(SafeRedirectHandler())
        return opener.open(req, timeout=timeout)

    @staticmethod
    def sanitize_name(name):
        clean = str(name).strip()
        if not re.match(r"^[a-zA-Z0-9_\-]+$", clean):
            raise SecurityError("Invalid name format: only alphanumeric, dash and underscore allowed")
        return clean

    @staticmethod
    def read_zip_manifest(zip_path):
        inf_data = {}
        detected_id = None
        with zipfile.ZipFile(zip_path, "r") as zf:
            names = [
                n for n in zf.namelist()
                if not n.startswith("__MACOSX/") and not os.path.basename(n).startswith("._")
            ]
            if "inf.json" in names:
                try:
                    info = zf.getinfo("inf.json")
                    if info.file_size <= 2 * 1024 * 1024:
                        parsed = json.loads(zf.read(info).decode("utf-8"))
                        if isinstance(parsed, dict):
                            inf_data = parsed
                            detected_id = inf_data.get("id") or inf_data.get("name")
                except Exception:
                    pass
            else:
                inf_matches = [n for n in names if n.endswith("/inf.json") and n.count("/") == 1]
                if len(inf_matches) == 1:
                    top_dir = inf_matches[0].split("/")[0]
                    try:
                        info = zf.getinfo(inf_matches[0])
                        if info.file_size <= 2 * 1024 * 1024:
                            parsed = json.loads(zf.read(info).decode("utf-8"))
                            if isinstance(parsed, dict):
                                inf_data = parsed
                                detected_id = inf_data.get("id") or inf_data.get("name") or top_dir
                            else:
                                detected_id = top_dir
                        else:
                            detected_id = top_dir
                    except Exception:
                        detected_id = top_dir

            if not detected_id:
                clean_top = [n.split("/")[0] for n in names if n and not n.startswith(".") and not n.startswith("__MACOSX")]
                unique_top = list(dict.fromkeys(clean_top))
                if len(unique_top) == 1:
                    detected_id = unique_top[0]
                else:
                    detected_id = os.path.splitext(os.path.basename(zip_path))[0]
        return detected_id, inf_data

    @classmethod
    def inspect_zip_archive(cls, zip_path, target_dir):
        if not os.path.isfile(zip_path):
            raise SecurityError("Archive file does not exist")

        max_files = 5000
        max_uncompressed = 250 * 1024 * 1024
        max_ratio = 100

        target_dir_abs = os.path.abspath(target_dir)
        total_uncompressed = 0
        file_count = 0

        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                infolist = zf.infolist()
                for member in infolist:
                    file_count += 1
                    if file_count > max_files:
                        raise SecurityError(f"Zip archive exceeds maximum file count limit ({max_files})")

                    if member.filename.startswith("__MACOSX/") or "/__MACOSX/" in member.filename:
                        continue
                    if os.path.basename(member.filename).startswith("._"):
                        continue

                    mode = (member.external_attr >> 16) & 0o170000
                    if mode == 0o120000:
                        raise SecurityError(f"Symbolic links are forbidden inside archive: {member.filename}")

                    if member.filename.startswith("/") or member.filename.startswith("\\"):
                        raise SecurityError(f"Absolute path forbidden in archive: {member.filename}")

                    norm_member = os.path.normpath(member.filename)
                    if ".." in norm_member.split(os.sep) or norm_member.startswith(".."):
                        raise SecurityError(f"Path traversal forbidden in archive: {member.filename}")

                    target_member_path = os.path.abspath(os.path.join(target_dir_abs, norm_member))
                    if os.path.commonpath([target_dir_abs, target_member_path]) != target_dir_abs:
                        raise SecurityError(f"Archive path escapes target directory: {member.filename}")

                    total_uncompressed += member.file_size
                    if total_uncompressed > max_uncompressed:
                        raise SecurityError("Zip archive exceeds maximum uncompressed size limit (250 MB)")

                    if member.compress_size > 0:
                        ratio = member.file_size / member.compress_size
                        if ratio > max_ratio and member.file_size > 1024 * 1024:
                            raise SecurityError(f"Zip bomb detected (high compression ratio) in: {member.filename}")
        except zipfile.BadZipFile:
            raise SecurityError("Corrupted or invalid zip archive")


class SafeArchiveExtractor:
    CORE_ALWAYS_PROTECTED = {
        "plugins"
    }

    CORE_PROTECTED_ENTRIES = {
        "plugins",
        ".venv",
        ".venv_test",
        "venv",
        ".git",
        "hotkeys.json",
        "ktools_settings.json",
        "dev_logs",
        "dev_scripts",
        "scratch",
        ".DS_Store"
    }

    @staticmethod
    def _normalize_rel_entry(raw_entry, base_dir):
        if not isinstance(raw_entry, str):
            return None
        s = raw_entry.strip().replace("\\", "/")
        if not s or s.startswith("/") or os.path.isabs(raw_entry.strip()):
            return None
        if len(s) >= 2 and s[1] == ":":
            return None
        while s.startswith("./"):
            s = s[2:]
        s = s.rstrip("/")
        if not s:
            return None
        norm = posixpath.normpath(s)
        if norm in ("", ".", "..", "inf.json") or norm.startswith("../"):
            return None
        base_abs = os.path.abspath(base_dir)
        target_abs = os.path.abspath(os.path.join(base_abs, norm.replace("/", os.sep)))
        try:
            if os.path.commonpath([base_abs, target_abs]) != base_abs or target_abs == base_abs:
                return None
        except ValueError:
            return None
        return norm

    @classmethod
    def _read_preserve_spec(cls, inf_path, base_dir):
        if not os.path.isfile(inf_path):
            return False, []
        try:
            with open(inf_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return False, []
        if not isinstance(data, dict):
            return False, []
        has_field = ("preserve" in data) or ("preserve_files" in data)
        if not has_field:
            return False, []
        raw_val = data.get("preserve") if "preserve" in data else data.get("preserve_files")
        if isinstance(raw_val, str):
            raw_list = [raw_val]
        elif isinstance(raw_val, list):
            raw_list = raw_val
        else:
            raw_list = []
        rules = []
        seen = set()
        for item in raw_list:
            norm = cls._normalize_rel_entry(item, base_dir)
            if norm and norm != "inf.json" and norm not in seen:
                seen.add(norm)
                rules.append(norm)
        return True, rules

    @classmethod
    def _resolve_preserve_rules(cls, staging_dir, destination_dir, is_core=False):
        new_has, new_rules = cls._read_preserve_spec(os.path.join(staging_dir, "inf.json"), destination_dir)
        old_has, old_rules = cls._read_preserve_spec(os.path.join(destination_dir, "inf.json"), destination_dir)
        explicit = new_has or old_has
        rules = list(new_rules if new_has else (old_rules if old_has else []))

        if is_core:
            mandatory = list(cls.CORE_ALWAYS_PROTECTED)
            if sys.prefix and sys.prefix != sys.base_prefix:
                dest_abs = os.path.abspath(destination_dir)
                prefix_abs = os.path.abspath(sys.prefix)
                try:
                    if os.path.commonpath([dest_abs, prefix_abs]) == dest_abs and prefix_abs != dest_abs:
                        rel_venv = os.path.relpath(prefix_abs, dest_abs).replace(os.sep, "/")
                        norm_venv = cls._normalize_rel_entry(rel_venv, destination_dir)
                        if norm_venv and norm_venv not in mandatory:
                            mandatory.append(norm_venv)
                except ValueError:
                    pass
            base_rules = rules if explicit else list(cls.CORE_PROTECTED_ENTRIES)
            merged = []
            seen = set()
            for r in mandatory + base_rules:
                if r not in seen:
                    seen.add(r)
                    merged.append(r)
            return explicit, merged

        return explicit, rules

    @staticmethod
    def _is_rel_preserved(rel_posix, rules):
        if rel_posix == "inf.json":
            return False
        for rule in rules:
            if rel_posix == rule or rel_posix.startswith(rule + "/"):
                return True
        return False

    @classmethod
    def _is_dir_needed_by_preserved(cls, dir_rel_posix, rules):
        if cls._is_rel_preserved(dir_rel_posix, rules):
            return True
        prefix = dir_rel_posix + "/"
        return any(rule.startswith(prefix) for rule in rules)

    @classmethod
    def extract(cls, zip_path, destination_dir, is_core=False):
        destination_dir = os.path.abspath(destination_dir)
        SecurityValidator.inspect_zip_archive(zip_path, destination_dir)

        if not is_core:
            if os.path.isdir(os.path.join(destination_dir, "plugins")):
                if os.path.isfile(os.path.join(destination_dir, "main.py")):
                    is_core = True
                else:
                    inf_file = os.path.join(destination_dir, "inf.json")
                    if os.path.isfile(inf_file):
                        try:
                            with open(inf_file, "r", encoding="utf-8") as f:
                                is_core = json.load(f).get("name") == "ktools"
                        except Exception:
                            pass

        if is_core:
            return cls._extract_core(zip_path, destination_dir)
        return cls._extract_plugin(zip_path, destination_dir)

    @classmethod
    def _unpack_zip(cls, zip_path, staging_dir):
        with zipfile.ZipFile(zip_path, "r") as zf:
            for member in zf.infolist():
                if member.filename.startswith("__MACOSX/") or "/__MACOSX/" in member.filename:
                    continue
                if os.path.basename(member.filename).startswith("._"):
                    continue
                target_path = os.path.abspath(os.path.join(staging_dir, member.filename))
                if os.path.commonpath([staging_dir, target_path]) != staging_dir:
                    raise SecurityError("Extraction path boundary violation")
                if member.is_dir() or member.filename.endswith("/"):
                    os.makedirs(target_path, exist_ok=True)
                    continue

                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                bytes_written = 0
                with zf.open(member) as source_f, open(target_path, "wb") as dest_f:
                    while True:
                        chunk = source_f.read(65536)
                        if not chunk:
                            break
                        dest_f.write(chunk)
                        bytes_written += len(chunk)
                        if bytes_written > member.file_size:
                            raise SecurityError("Member wrote more bytes than declared (stream overflow)")

    @classmethod
    def _unwrap_single_root(cls, staging_dir, base_parent, dir_name):
        macosx_dir = os.path.join(staging_dir, "__MACOSX")
        if os.path.exists(macosx_dir):
            shutil.rmtree(macosx_dir, ignore_errors=True)

        staging_items = [i for i in os.listdir(staging_dir) if not i.startswith(".") and i != "__MACOSX"]
        if len(staging_items) == 1:
            single_item = os.path.join(staging_dir, staging_items[0])
            if os.path.isdir(single_item):
                temp_inner = os.path.join(base_parent, f".temp_inner_{dir_name}_{int(time.time() * 1000)}")
                os.rename(single_item, temp_inner)
                shutil.rmtree(staging_dir)
                os.rename(temp_inner, staging_dir)
                macosx_inner = os.path.join(staging_dir, "__MACOSX")
                if os.path.exists(macosx_inner):
                    shutil.rmtree(macosx_inner, ignore_errors=True)

    @classmethod
    def _extract_core(cls, zip_path, destination_dir):
        base_parent = os.path.dirname(destination_dir)
        dir_name = os.path.basename(destination_dir)
        staging_dir = os.path.join(base_parent, f".staging_{dir_name}_{int(time.time() * 1000)}")

        if os.path.exists(staging_dir):
            shutil.rmtree(staging_dir, ignore_errors=True)
        os.makedirs(staging_dir, exist_ok=True)

        backup_dir = os.path.join(base_parent, f".backup_core_{int(time.time() * 1000)}")
        copied_backup_paths = []
        new_paths = []
        current_tmp_file = None

        try:
            cls._unpack_zip(zip_path, staging_dir)
            cls._unwrap_single_root(staging_dir, base_parent, dir_name)

            _, preserve_rules = cls._resolve_preserve_rules(staging_dir, destination_dir, is_core=True)

            staging_plugins = os.path.join(staging_dir, "plugins")
            if os.path.exists(staging_plugins):
                if os.path.isdir(staging_plugins):
                    shutil.rmtree(staging_plugins, ignore_errors=True)
                else:
                    os.remove(staging_plugins)

            for root, dirs, files in os.walk(staging_dir, topdown=False):
                rel_dir = os.path.relpath(root, staging_dir)
                for f in files:
                    src_f = os.path.join(root, f)
                    rel_f = f if rel_dir == "." else os.path.join(rel_dir, f)
                    rel_posix = rel_f.replace(os.sep, "/")
                    dest_f = os.path.join(destination_dir, rel_f)
                    if cls._is_rel_preserved(rel_posix, preserve_rules) and os.path.exists(dest_f):
                        try:
                            os.remove(src_f)
                        except Exception:
                            pass
                if rel_dir != "." and os.path.isdir(root) and not os.listdir(root):
                    try:
                        os.rmdir(root)
                    except Exception:
                        pass

            os.makedirs(backup_dir, exist_ok=True)
            os.makedirs(destination_dir, exist_ok=True)

            staging_files_rel = set()
            for root, dirs, files in os.walk(staging_dir):
                rel_dir = os.path.relpath(root, staging_dir)
                for f in files:
                    rel_f = f if rel_dir == "." else os.path.join(rel_dir, f)
                    staging_files_rel.add(rel_f.replace(os.sep, "/"))

            non_preserved_existing = []
            for root, dirs, files in os.walk(destination_dir, topdown=True):
                rel_dir = os.path.relpath(root, destination_dir)
                kept_dirs = []
                for d in dirs:
                    d_rel_posix = d if rel_dir == "." else f"{rel_dir.replace(os.sep, '/')}/{d}"
                    if not cls._is_rel_preserved(d_rel_posix, preserve_rules):
                        kept_dirs.append(d)
                dirs[:] = kept_dirs

                for f in files:
                    rel_f = f if rel_dir == "." else os.path.join(rel_dir, f)
                    rel_posix = rel_f.replace(os.sep, "/")
                    if cls._is_rel_preserved(rel_posix, preserve_rules):
                        continue
                    dest_f = os.path.join(destination_dir, rel_f)
                    bup_f = os.path.join(backup_dir, rel_f)
                    os.makedirs(os.path.dirname(bup_f), exist_ok=True)
                    shutil.copy2(dest_f, bup_f)
                    copied_backup_paths.append((dest_f, bup_f))
                    non_preserved_existing.append((rel_posix, dest_f))

            for rel_posix, dest_f in non_preserved_existing:
                if rel_posix not in staging_files_rel and os.path.isfile(dest_f):
                    os.remove(dest_f)

            for root, dirs, files in os.walk(destination_dir, topdown=False):
                rel_dir = os.path.relpath(root, destination_dir)
                if rel_dir == ".":
                    continue
                rel_posix = rel_dir.replace(os.sep, "/")
                if not cls._is_dir_needed_by_preserved(rel_posix, preserve_rules):
                    if os.path.isdir(root) and not os.listdir(root):
                        os.rmdir(root)

            backed_up_targets = {dest_f for dest_f, _ in copied_backup_paths}
            for root, dirs, files in os.walk(staging_dir):
                rel_dir = os.path.relpath(root, staging_dir)
                dest_dir = destination_dir if rel_dir == "." else os.path.join(destination_dir, rel_dir)
                if os.path.isfile(dest_dir):
                    os.remove(dest_dir)
                os.makedirs(dest_dir, exist_ok=True)

                for f in files:
                    src_f = os.path.join(root, f)
                    rel_f = f if rel_dir == "." else os.path.join(rel_dir, f)
                    dest_f = os.path.join(destination_dir, rel_f)

                    if os.path.isdir(dest_f):
                        shutil.rmtree(dest_f)
                    if dest_f not in backed_up_targets and not os.path.exists(dest_f):
                        new_paths.append(dest_f)

                    current_tmp_file = dest_f + f".kupdate_{int(time.time() * 1000)}.tmp"
                    shutil.copy2(src_f, current_tmp_file)
                    os.replace(current_tmp_file, dest_f)
                    current_tmp_file = None

            if os.path.exists(backup_dir):
                shutil.rmtree(backup_dir, ignore_errors=True)

            return True

        except Exception as e:
            if current_tmp_file and os.path.exists(current_tmp_file):
                try:
                    os.remove(current_tmp_file)
                except Exception:
                    pass

            if os.path.exists(backup_dir):
                for nf in new_paths:
                    try:
                        if os.path.isfile(nf):
                            os.remove(nf)
                        elif os.path.isdir(nf):
                            shutil.rmtree(nf, ignore_errors=True)
                    except Exception:
                        pass
                for dest_f, bup_f in copied_backup_paths:
                    try:
                        if os.path.exists(bup_f):
                            if os.path.isdir(dest_f):
                                shutil.rmtree(dest_f, ignore_errors=True)
                            os.makedirs(os.path.dirname(dest_f), exist_ok=True)
                            shutil.copy2(bup_f, dest_f)
                    except Exception:
                        pass
                shutil.rmtree(backup_dir, ignore_errors=True)
            raise e

        finally:
            if os.path.exists(staging_dir):
                shutil.rmtree(staging_dir, ignore_errors=True)

    @classmethod
    def _extract_plugin(cls, zip_path, destination_dir):
        base_parent = os.path.dirname(destination_dir)
        dir_name = os.path.basename(destination_dir)
        staging_dir = os.path.join(base_parent, f".staging_{dir_name}_{int(time.time() * 1000)}")

        if os.path.exists(staging_dir):
            shutil.rmtree(staging_dir, ignore_errors=True)
        os.makedirs(staging_dir, exist_ok=True)

        try:
            cls._unpack_zip(zip_path, staging_dir)
            cls._unwrap_single_root(staging_dir, base_parent, dir_name)

            explicit, preserve_rules = cls._resolve_preserve_rules(staging_dir, destination_dir, is_core=False)

            backup_dir = os.path.join(base_parent, f".backup_{dir_name}_{int(time.time() * 1000)}")
            if os.path.exists(destination_dir):
                os.rename(destination_dir, backup_dir)

            try:
                os.rename(staging_dir, destination_dir)

                if os.path.exists(backup_dir):
                    for b_root, b_dirs, b_files in os.walk(backup_dir):
                        rel_path = os.path.relpath(b_root, backup_dir)
                        target_sub = destination_dir if rel_path == "." else os.path.join(destination_dir, rel_path)
                        for bf in b_files:
                            rel_f = bf if rel_path == "." else os.path.join(rel_path, bf)
                            rel_posix = rel_f.replace(os.sep, "/")
                            if rel_posix == "inf.json":
                                continue
                            src_bf = os.path.join(b_root, bf)
                            dest_bf = os.path.join(target_sub, bf)
                            if explicit:
                                if cls._is_rel_preserved(rel_posix, preserve_rules):
                                    if os.path.isdir(dest_bf):
                                        shutil.rmtree(dest_bf)
                                    os.makedirs(target_sub, exist_ok=True)
                                    shutil.copy2(src_bf, dest_bf)
                            else:
                                if not os.path.exists(dest_bf):
                                    if bf.endswith(".json"):
                                        os.makedirs(target_sub, exist_ok=True)
                                        shutil.copy2(src_bf, dest_bf)
                                    elif not bf.endswith((".py", ".pyc", ".c", ".so", ".dylib")):
                                        os.makedirs(target_sub, exist_ok=True)
                                        shutil.copy2(src_bf, dest_bf)

                    shutil.rmtree(backup_dir, ignore_errors=True)

            except Exception as e:
                if os.path.exists(backup_dir):
                    if os.path.exists(destination_dir):
                        shutil.rmtree(destination_dir, ignore_errors=True)
                    os.rename(backup_dir, destination_dir)
                raise e

            return True

        finally:
            if os.path.exists(staging_dir):
                shutil.rmtree(staging_dir, ignore_errors=True)
