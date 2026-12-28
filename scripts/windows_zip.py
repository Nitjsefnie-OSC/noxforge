"""Build a Windows x64 distribution from an explicit list of public files."""
import hashlib
import io
from pathlib import Path
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "3.14.11"
URL = f"https://www.python.org/ftp/python/{VERSION}/python-{VERSION}-embed-amd64.zip"
# https://www.python.org/downloads/release/python-31411/
SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
FILES = (
    "LICENSE", "MODELS.md", "PORTABLE.md", "gui.py", "local_tools.py",
    "portable.py", "gpu_memory.py", "ssd.py", "noxforge.py", "ui.html",
    "examples/forward.json", "examples/reverse.json", "docs/index.html",
)
LAUNCHER = r"""@echo off
setlocal
cd /d "%~dp0" || exit /b 1
"%~dp0runtime\python.exe" -B "%~dp0gui.py" --portable %*
if errorlevel 1 (
    echo NoxForge failed. Extract the complete ZIP to a writable folder.
    pause
    exit /b 1
)
"""


def build(runtime, output):
    if hashlib.sha256(runtime).hexdigest() != SHA256:
        raise ValueError("Unexpected Python archive digest")
    with zipfile.ZipFile(io.BytesIO(runtime)) as source, zipfile.ZipFile(
            output, "x", compression=zipfile.ZIP_DEFLATED) as target:
        for name in FILES:
            target.write(ROOT / name, name)
        # Never package a user's results or SSD contents.
        for side in ("forward", "reverse"):
            target.write(ROOT / "examples" / f"{side}.json", f"results/{side}.json")
        target.writestr("Start-SSD.cmd", LAUNCHER.replace("\n", "\r\n"))
        for name in source.namelist():
            if name == "python314._pth":
                target.writestr("runtime/" + name, "python314.zip\n.\n..\n")
            else:
                target.writestr("runtime/" + name, source.read(name))


if __name__ == "__main__":
    with urllib.request.urlopen(URL, timeout=60) as response:
        payload = response.read(32 * 1024 * 1024)
    output = Path("NoxForge-Windows-x64.zip")
    build(payload, output)
    print(output, output.stat().st_size, "bytes", hashlib.sha256(output.read_bytes()).hexdigest())
