"""One app version in every file that carries it (BLUEPRINT section 14.5).

  python packaging/version.py                 print the version, fail if the files disagree
  python packaging/version.py --tag v0.3.0    also fail unless the tag is v<version> (release.yml)
  python packaging/version.py --bump 0.4.0    write a new version into every file
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEMVER = re.compile(r"^\d+\.\d+\.\d+$")

# file -> (regex with one group around the version, how many matches to expect)
FILES: dict[str, tuple[str, int]] = {
    "analyst/__init__.py": (r'^__version__ = "([^"]+)"', 1),
    "desktop/src-tauri/tauri.conf.json": (r'^  "version": "([^"]+)"', 1),
    "desktop/src-tauri/Cargo.toml": (r'^\[package\]\nname = "social-analyst"\nversion = "([^"]+)"', 1),
    "desktop/src-tauri/Cargo.lock": (r'^name = "social-analyst"\nversion = "([^"]+)"', 1),
    "desktop/package.json": (r'^  "version": "([^"]+)"', 1),
    "desktop/package-lock.json": (r'^(?:  |      )"version": "([^"]+)"', 2),  # the root and its "" package
}


def read_versions(root: Path = ROOT) -> dict[str, list[str]]:
    out = {}
    for rel, (pattern, expected) in FILES.items():
        text = (root / rel).read_text(encoding="utf-8")
        found = re.findall(pattern, text, flags=re.MULTILINE)[:expected]
        if len(found) != expected:
            raise SystemExit(f"{rel}: expected {expected} version line(s), found {len(found)}")
        out[rel] = found
    return out


def current(root: Path = ROOT) -> str:
    versions = read_versions(root)
    distinct = {v for vs in versions.values() for v in vs}
    if len(distinct) != 1:
        lines = "\n".join(f"  {rel}: {', '.join(vs)}" for rel, vs in versions.items())
        raise SystemExit(f"The version differs between files:\n{lines}\nFix it with --bump X.Y.Z.")
    return distinct.pop()


def _replace_group(m: re.Match, new: str) -> str:
    """The whole match with its first group (the version) replaced."""
    start, end = m.span(1)
    return m.group(0)[: start - m.start()] + new + m.group(0)[end - m.start():]


def bump(new: str, root: Path = ROOT) -> None:
    if not SEMVER.match(new):
        raise SystemExit(f"{new} is not a version like 1.2.3")
    for rel, (pattern, expected) in FILES.items():
        path = root / rel
        text = re.sub(pattern, lambda m: _replace_group(m, new), path.read_text(encoding="utf-8"),
                      count=expected, flags=re.MULTILINE)
        path.write_text(text, encoding="utf-8")
    current(root)  # every file must now agree


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--tag", help="the git tag being released, for example v0.3.0")
    ap.add_argument("--bump", metavar="X.Y.Z", help="write this version into every file")
    args = ap.parse_args(argv)
    if args.bump:
        bump(args.bump)
    version = current()
    if args.tag is not None and args.tag != f"v{version}":
        raise SystemExit(f"Tag {args.tag} does not match the app version {version}. Expected v{version}.")
    print(version)


if __name__ == "__main__":
    main(sys.argv[1:])
