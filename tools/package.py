"""Build the manual installation archive from the integration files."""
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
COMPONENT = ROOT / "custom_components/trimlight_select_plus"


def build():
    manifest = json.loads((COMPONENT / "manifest.json").read_text())
    assert manifest["domain"] == COMPONENT.name
    assert json.loads((ROOT / "hacs.json").read_text())["name"] == manifest["name"]
    paths = [p for p in sorted(COMPONENT.rglob("*"))
             if p.is_file() and p.suffix in {".py", ".json", ".yaml", ".png", ".js"}]
    archive = ROOT / "trimlight-select-plus.zip"
    with ZipFile(archive, "w", ZIP_DEFLATED) as release:
        for path in paths:
            if path.suffix == ".py":
                compile(path.read_bytes(), str(path), "exec")
            if path.suffix == ".json":
                json.loads(path.read_text())
            release.write(path, path.relative_to(ROOT))
    with ZipFile(archive) as release:
        assert release.testzip() is None
        assert "custom_components/trimlight_select_plus/brand/icon.png" in release.namelist()
        for name in ("trimlight-status.js", "select.py", "text.py", "number.py", "control.py"):
            assert f"custom_components/trimlight_select_plus/{name}" in release.namelist()
        assert all(release.read(name) == (ROOT / name).read_bytes() for name in release.namelist())
    print(f"Verified {archive.name} {manifest['version']} ({len(paths)} files)")


if __name__ == "__main__":
    build()
