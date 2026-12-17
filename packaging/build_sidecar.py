"""Build the analyst-backend sidecar and copy it where Tauri expects it (BLUEPRINT section 14.1).

  python packaging/build_sidecar.py               web build + PyInstaller + copy
  python packaging/build_sidecar.py --skip-web    reuse the existing web/dist
  python packaging/build_sidecar.py --placeholder only write a stub so `cargo build` works in dev mode
"""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BINARIES = ROOT / "desktop" / "src-tauri" / "binaries"
NAME = "analyst-backend"


def run(cmd: list[str]) -> None:
    print("$", " ".join(cmd), flush=True)
    subprocess.run(cmd, cwd=ROOT, check=True)


def target_triple() -> str:
    env = os.environ.get("TARGET_TRIPLE")
    if env:
        return env
    out = subprocess.run(["rustc", "--print", "host-tuple"], capture_output=True, text=True, check=True)
    return out.stdout.strip()


def destination(triple: str) -> Path:
    suffix = ".exe" if "windows" in triple else ""
    return BINARIES / f"{NAME}-{triple}{suffix}"


def write_placeholder(dest: Path) -> None:
    dest.write_text("#!/bin/sh\necho 'placeholder sidecar: run python packaging/build_sidecar.py' >&2\nexit 1\n")
    dest.chmod(dest.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skip-web", action="store_true")
    ap.add_argument("--placeholder", action="store_true")
    args = ap.parse_args()

    triple = target_triple()
    dest = destination(triple)
    BINARIES.mkdir(parents=True, exist_ok=True)
    if args.placeholder:
        write_placeholder(dest)
        print(f"Placeholder written: {dest.relative_to(ROOT)}")
        return

    npm = shutil.which("npm") or "npm"
    if not args.skip_web:
        run([npm, "--prefix", "web", "ci"])
        run([npm, "--prefix", "web", "run", "build"])
    if not (ROOT / "web" / "dist" / "index.html").exists():
        sys.exit("web/dist is missing. Run without --skip-web.")
    run([sys.executable, "-m", "PyInstaller", "packaging/analyst-backend.spec", "--noconfirm", "--clean"])

    built = ROOT / "dist" / (NAME + (".exe" if os.name == "nt" else ""))
    shutil.copy2(built, dest)
    print(f"Sidecar ready: {dest.relative_to(ROOT)} ({dest.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
