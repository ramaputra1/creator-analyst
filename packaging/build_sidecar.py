"""Build the analyst-backend sidecar and copy it where Tauri expects it (BLUEPRINT section 14.1).

  python packaging/build_sidecar.py               web build + PyInstaller + copy
  python packaging/build_sidecar.py --skip-web    reuse the existing web/dist
  python packaging/build_sidecar.py --placeholder only write a stub so `cargo build` works in dev mode
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BINARIES = ROOT / "desktop" / "src-tauri" / "binaries"
NAME = "analyst-backend"
CLOUD_CLIENT = ROOT / "analyst" / "cloud_client.json"  # git-ignored; never committed (AGENTS.md rule 14)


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


def write_cloud_client() -> bool:
    """Put the cloud history OAuth client (BLUEPRINT 24.1) into the build from the environment.

    release.yml fills ANALYST_CLOUD_CLIENT_ID / _SECRET / _WEB_URL from repository secrets and
    variables. Without them the file is removed and the app is built without cloud history."""
    client_id = os.environ.get("ANALYST_CLOUD_CLIENT_ID", "").strip()
    if not client_id:
        CLOUD_CLIENT.unlink(missing_ok=True)
        print("No ANALYST_CLOUD_CLIENT_ID: this build has no cloud history.")
        return False
    CLOUD_CLIENT.write_text(json.dumps({
        "client_id": client_id,
        "client_secret": os.environ.get("ANALYST_CLOUD_CLIENT_SECRET", "").strip() or None,
        "web_url": os.environ.get("ANALYST_CLOUD_WEB_URL", "").strip() or None,
    }))
    print("Cloud history client added to the build.")
    return True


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
    write_cloud_client()
    run([sys.executable, "-m", "PyInstaller", "packaging/analyst-backend.spec", "--noconfirm", "--clean"])

    built = ROOT / "dist" / (NAME + (".exe" if os.name == "nt" else ""))
    shutil.copy2(built, dest)
    print(f"Sidecar ready: {dest.relative_to(ROOT)} ({dest.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
