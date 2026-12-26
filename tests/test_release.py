"""Release plumbing (M7): one version everywhere, the release workflow's required steps."""

import importlib.util
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("version", ROOT / "packaging" / "version.py")
version = importlib.util.module_from_spec(spec)
spec.loader.exec_module(version)


def copy_repo_files(tmp_path: Path) -> Path:
    for rel in version.FILES:
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, tmp_path / rel)
    return tmp_path


def test_every_file_has_the_same_version():
    from analyst import __version__
    assert version.current() == __version__


def test_bump_changes_only_the_app_version(tmp_path):
    root = copy_repo_files(tmp_path)
    old = version.current(root)
    lock_before = (root / "desktop/src-tauri/Cargo.lock").read_text()
    version.bump("9.8.7", root)
    assert version.current(root) == "9.8.7"
    lock_after = (root / "desktop/src-tauri/Cargo.lock").read_text()
    # only the social-analyst entry changed; other crates that share the old version number did not
    changed = [(a, b) for a, b in zip(lock_before.splitlines(), lock_after.splitlines(), strict=True) if a != b]
    assert changed == [(f'version = "{old}"', 'version = "9.8.7"')]
    pkg_lock = (root / "desktop/package-lock.json").read_text()
    assert pkg_lock.count('"version": "9.8.7"') == 2


def test_mismatch_and_bad_input_fail(tmp_path):
    root = copy_repo_files(tmp_path)
    pkg = root / "desktop/package.json"
    pkg.write_text(pkg.read_text().replace(f'"version": "{version.current(ROOT)}"', '"version": "0.0.1"'))
    with pytest.raises(SystemExit, match="differs"):
        version.current(root)
    with pytest.raises(SystemExit, match="not a version"):
        version.bump("v1.2", root)


def test_tag_must_match(capsys):
    current = version.current()
    version.main(["--tag", f"v{current}"])
    assert capsys.readouterr().out.strip() == current
    with pytest.raises(SystemExit, match="does not match"):
        version.main(["--tag", "v0.0.0"])


def test_release_workflow_steps():
    wf = (ROOT / ".github/workflows/release.yml").read_text()
    for needed in ("tags:", '"v*"', "contents: write", "macos-latest", "windows-latest",
                   "packaging/version.py --tag", "packaging/build_sidecar.py", "packaging/smoke_test.py",
                   "tauri-apps/tauri-action@v1", "projectPath: desktop", "releaseDraft: true", "python -m pytest",
                   "Social Analyst.app/Contents/MacOS/analyst-backend"):
        assert needed in wf, needed


def test_cloud_client_comes_from_secrets_and_is_never_committed():
    wf = (ROOT / ".github/workflows/release.yml").read_text()
    for needed in ("ANALYST_CLOUD_CLIENT_ID: ${{ secrets.CLOUD_DESKTOP_CLIENT_ID }}",
                   "ANALYST_CLOUD_CLIENT_SECRET: ${{ secrets.CLOUD_DESKTOP_CLIENT_SECRET }}"):
        assert needed in wf, needed
    assert "analyst/cloud_client.json" in (ROOT / ".gitignore").read_text().splitlines()
    assert "cloud_client.json" in (ROOT / "packaging/analyst-backend.spec").read_text()


def test_pages_workflow_builds_the_cloud_page():
    wf = (ROOT / ".github/workflows/pages.yml").read_text()
    for needed in ("branches: [main]", "pages: write", "id-token: write", "vars.CLOUD_WEB_CLIENT_ID",
                   "npm run build:cloud", "VITE_CLOUD_CLIENT_ID", "actions/upload-pages-artifact@v4",
                   "path: web/dist-cloud", "actions/deploy-pages@v4", "name: github-pages"):
        assert needed in wf, needed


def test_cloud_page_ships_a_privacy_policy():
    """Google keeps Publish app disabled without a privacy policy link (BLUEPRINT 24.1)."""
    page = (ROOT / "web/cloud-public/privacy.html").read_text()
    for needed in ("default-src 'none'", "drive.appdata", "Never stored there", "Limited Use",
                   "api-services-user-data-policy", "Delete hidden app data", "Delete cloud history"):
        assert needed in page, needed
    assert "<script" not in page
    assert 'publicDir: cloud ? "cloud-public" : false' in (ROOT / "web/vite.config.ts").read_text()
    assert "./privacy.html" in (ROOT / "web/src/cloud/CloudApp.tsx").read_text()


def test_build_writes_the_cloud_client_only_from_the_environment(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("build_sidecar", ROOT / "packaging" / "build_sidecar.py")
    build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(build)
    target = tmp_path / "cloud_client.json"
    monkeypatch.setattr(build, "CLOUD_CLIENT", target)
    target.write_text("{}")
    assert build.write_cloud_client() is False and not target.exists()
    monkeypatch.setenv("ANALYST_CLOUD_CLIENT_ID", "abc.apps.googleusercontent.com")
    assert build.write_cloud_client() is True
    import json
    assert json.loads(target.read_text()) == {"client_id": "abc.apps.googleusercontent.com", "client_secret": None,
                                              "web_url": None}


def test_mac_bundle_has_no_hardened_runtime():
    """Hardened runtime + ad-hoc signing makes macOS refuse the sidecar's bundled Python library
    ("different Team IDs"), so the engine dies inside the installed app. Turn it back on only together
    with real signing, notarization, and the disable-library-validation entitlement."""
    import json
    conf = json.loads((ROOT / "desktop/src-tauri/tauri.conf.json").read_text())
    assert conf["bundle"]["macOS"] == {"signingIdentity": "-", "hardenedRuntime": False}
