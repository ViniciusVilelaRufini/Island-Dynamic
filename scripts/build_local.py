"""Build the personal package: portable Python, service, models, lock-screen DLL, installer.

    python scripts/build_local.py <FaceHelloCP.dll>

Uses upstream's packaging steps. The console GUI and Qt are left out: the service needs neither.
Writes to %FACEHELLO_BUILD%\\FaceHello and installs nothing.
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

import build_release as br

VERSION = "1.0.11"  # upstream release this is based on


def main() -> None:
    dll = Path(sys.argv[1]).resolve(strict=True)
    br.step_prepare_build()
    br.step_portable_python()
    br.step_install_deps()
    br.step_slim()
    expected = br.ROOT / "cp" / "x64" / "Release" / "FaceHelloCP.dll"
    expected.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(dll, expected)
    br.step_copy_payload(VERSION)

    site = br.PYDIR / "Lib" / "site-packages"
    for unused in (site / "PySide6", site / "shiboken6", br.BUILD / "app"):
        shutil.rmtree(unused)
    for unused in ("install_maintenance.py", "doctor.py"):
        (br.BUILD / unused).unlink()
    (br.BUILD / "faceid").mkdir()
    for name in ("__init__.py", "session.py", "secure_auth.py", "setup.py"):
        shutil.copy(br.ROOT / "faceid" / name, br.BUILD / "faceid" / name)
    for script in (br.ROOT / "faceid" / "installer").glob("*.ps1"):
        # Windows PowerShell reads scripts without a BOM in the ANSI code page.
        (br.BUILD / script.name).write_text(script.read_text(encoding="utf-8-sig"), encoding="utf-8-sig")

    check = ("import face_hello.service as s, faceid.setup, faceid.secure_auth as a, winservice_main;"
             "from face_hello.antispoof import get_antispoof; from face_hello.liveness import FaceMeshTracker;"
             "assert s.authenticate_blocking is a.authenticate_blocking; s.FaceDetector().load();"
             "assert get_antispoof(); FaceMeshTracker(); print('package ok', flush=True);"
             "import os; os._exit(0)")
    br.run(br.PYDIR / "python.exe", "-E", "-s", "-X", "utf8", "-c", check, cwd=br.BUILD)
    shutil.rmtree(br.BUILD / "data", ignore_errors=True)  # created by the check above
    shutil.rmtree(br.BUILD / "__pycache__", ignore_errors=True)
    print("ready:", br.BUILD)


if __name__ == "__main__":
    main()
