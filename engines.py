"""Opt-in Windows x64 llama.cpp packages. Only pinned GitHub assets are accepted."""
import hashlib
import http.client
import os
from pathlib import Path, PureWindowsPath
import platform
import shutil
import stat
import tempfile
import threading
import urllib.parse
import urllib.request
import zipfile

import portable

# https://github.com/ggml-org/llama.cpp/attestations/86098722
TAG = "b13678"
BASE = f"https://github.com/ggml-org/llama.cpp/releases/download/{TAG}/"
PACKAGES = {
    "CPU": [("llama-b13678-bin-win-cpu-x64.zip",
             "54a63d12104ac940440d5c662f6a0f10ff42fa2b06ec927a46fa49b5372669aa")],
    "Vulkan": [("llama-b13678-bin-win-vulkan-x64.zip",
                "4e82d3af94b8f50085916fd837c54f2e1b9f5d15a3aba3fceeaec718d0e2d6ae")],
    "CUDA 12.4": [("llama-b13678-bin-win-cuda-12.4-x64.zip",
                   "4baecd119d4386e7582b7934d0564c29e56c8e5dfd7e236e001ca34cbbd0c6c7"),
                  ("cudart-llama-bin-win-cuda-12.4-x64.zip",
                   "8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6")],
}
LIMIT = 1024**3


def supported():
    return platform.system() == "Windows" and platform.machine().lower() in ("amd64", "x86_64")


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urllib.parse.urlsplit(newurl)
        if url.scheme != "https" or url.netloc not in (
                "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"):
            raise ValueError("Unexpected release redirect.")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def digest(stream):
    h = hashlib.sha256()
    for chunk in iter(lambda: stream.read(1024**2), b""):
        h.update(chunk)
    stream.seek(0)
    return h.hexdigest()


def space(folder, needed):
    if shutil.disk_usage(folder).free < needed + 32 * 1024**2:
        raise ValueError("Insufficient SSD space for this runtime.")


def download(folder, name, expected):
    target = folder / name
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        part = Path(temp) / "download"
        with urllib.request.build_opener(Redirect()).open(BASE + name, timeout=60) as response:
            size = int(response.headers.get("Content-Length", 0))
            if not 0 < size <= LIMIT:
                raise ValueError("Missing or excessive archive size.")
            space(folder, size)
            with part.open("xb") as out:
                while chunk := response.read(1024**2):
                    if out.tell() + len(chunk) > size:
                        raise ValueError("Oversized download.")
                    out.write(chunk)
        with part.open("rb") as stream:
            if part.stat().st_size != size or digest(stream) != expected:
                raise ValueError("Runtime download failed SHA-256 verification.")
        # Windows rename refuses an existing destination.
        part.rename(target)


def unpack(stream, dest):
    with zipfile.ZipFile(stream) as archive:
        total = sum(item.file_size for item in archive.infolist())
        if total > 3 * LIMIT or len(archive.infolist()) > 4096:
            raise ValueError("Runtime archive exceeds limits.")
        space(dest, total)
        for item in archive.infolist():
            parts = item.filename.rstrip("/").split("/")
            if (item.orig_filename != item.filename or any(p in ("", ".", "..") or p.endswith((" ", "."))
                    or ":" in p or "\\" in p or PureWindowsPath(p).is_reserved()
                    for p in parts) or stat.S_ISLNK(item.external_attr >> 16)):
                raise ValueError("Unsafe runtime archive entry.")
            if item.is_dir():
                continue
            path = dest.joinpath(*parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as src, path.open("xb") as out:
                shutil.copyfileobj(src, out)


def directory(path):
    if portable.linked(path.lstat()) or not path.is_dir():
        raise ValueError("Use a regular Engines directory.")


class Manager:
    def __init__(self):
        self.lock = threading.Lock()
        self.sessions = {}

    def catalog(self, root):
        if not supported():
            return []
        folder = root / "Engines" / TAG
        return [dict(name=name, tag=TAG, assets=assets,
                     cached=all((folder / file).is_file() for file, _ in assets))
                for name, assets in PACKAGES.items()]

    def install(self, root, name, cached):
        if not supported() or not isinstance(name, str) or name not in PACKAGES:
            raise ValueError("Choose a supported Windows x64 package.")
        if type(cached) is not bool:
            raise ValueError("Confirm the download first.")
        if not self.lock.acquire(False):
            raise ValueError("Another runtime is being prepared.")
        try:
            if name in self.sessions:
                return self.sessions[name][1]
            folder = root / "Engines"
            folder.mkdir(exist_ok=True)
            directory(folder)
            folder = folder / TAG
            folder.mkdir(exist_ok=True)
            directory(folder)
            temp = tempfile.TemporaryDirectory(prefix=name + "-", dir=folder)
            try:
                dest = Path(temp.name)
                for file, expected in PACKAGES[name]:
                    path = folder / file
                    if not os.path.lexists(path):
                        if cached:
                            raise ValueError("Cache changed. Rescan before downloading.")
                        download(folder, file, expected)
                    if portable.linked(path.lstat()) or not path.is_file() or path.stat().st_size > LIMIT:
                        raise ValueError("Invalid cached runtime file.")
                    with path.open("rb") as stream:
                        if digest(stream) != expected:
                            raise ValueError(f"SHA-256 mismatch. Move {file} out of Engines/{TAG} and retry.")
                        unpack(stream, dest)
                servers = list(dest.rglob("llama-server.exe"))
                if len(servers) != 1:
                    raise ValueError("Expected one llama-server executable.")
                self.sessions[name] = temp, servers[0]
                return servers[0]
            except BaseException:
                temp.cleanup()
                raise
        except (OSError, http.client.HTTPException, zipfile.BadZipFile) as exc:
            raise ValueError("Runtime unavailable. Check GitHub access, SSD permissions and space.") from exc
        finally:
            self.lock.release()

    def close(self):
        with self.lock:
            for temp, _ in self.sessions.values():
                temp.cleanup()
            self.sessions.clear()
