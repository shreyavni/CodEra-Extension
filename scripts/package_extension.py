"""Validate the Chrome extension and build a Chrome Web Store upload zip.

Usage:
    python scripts/package_extension.py --check-only
    python scripts/package_extension.py
    python scripts/package_extension.py --output dist/custom.zip
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import struct
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXTENSION_DIR = ROOT / "extension"
DIST_DIR = ROOT / "dist"
SITE_DOWNLOAD_DIR = ROOT / "docs" / "downloads"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
VERSION_PATTERN = re.compile(r"^\d+(?:\.\d+){0,3}$")
SKIP_PARTS = {"__pycache__", ".DS_Store", "Thumbs.db"}


def load_manifest(extension_dir: Path = EXTENSION_DIR) -> dict:
    manifest_path = extension_dir / "manifest.json"
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def _png_size(path: Path) -> tuple[int, int] | None:
    data = path.read_bytes()[:24]
    if len(data) < 24 or not data.startswith(PNG_SIGNATURE) or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


def _referenced_files(manifest: dict) -> set[str]:
    refs: set[str] = set()

    def add_path(value: object) -> None:
        if isinstance(value, str) and value:
            refs.add(value)

    icons = manifest.get("icons", {})
    if isinstance(icons, dict):
        for value in icons.values():
            add_path(value)

    action = manifest.get("action", {})
    if isinstance(action, dict):
        add_path(action.get("default_popup"))
        default_icon = action.get("default_icon")
        if isinstance(default_icon, dict):
            for value in default_icon.values():
                add_path(value)
        else:
            add_path(default_icon)

    background = manifest.get("background", {})
    if isinstance(background, dict):
        add_path(background.get("service_worker"))

    for script in manifest.get("content_scripts", []):
        if not isinstance(script, dict):
            continue
        for key in ("js", "css"):
            for value in script.get(key, []):
                add_path(value)

    for resource in manifest.get("web_accessible_resources", []):
        if not isinstance(resource, dict):
            continue
        for value in resource.get("resources", []):
            add_path(value)

    options_ui = manifest.get("options_ui", {})
    if isinstance(options_ui, dict):
        add_path(options_ui.get("page"))
    add_path(manifest.get("options_page"))

    return refs


def validate_extension(extension_dir: Path = EXTENSION_DIR) -> list[str]:
    """Returns a list of human-readable validation errors (empty list means valid)."""
    extension_dir = Path(extension_dir)
    manifest_path = extension_dir / "manifest.json"
    if not manifest_path.is_file():
        return [f"Missing manifest: {manifest_path}"]

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"manifest.json is not valid JSON: {exc}"]

    errors: list[str] = []
    if manifest.get("manifest_version") != 3:
        errors.append("manifest_version must be 3.")
    if not str(manifest.get("name", "")).strip():
        errors.append("name is required.")
    version = str(manifest.get("version", ""))
    if not VERSION_PATTERN.match(version):
        errors.append(f"version must look like 1.2.3 (got {version!r}).")

    description = str(manifest.get("description", ""))
    if not description.strip():
        errors.append("description is required.")
    elif len(description) > 132:
        errors.append(f"description is {len(description)} characters (max 132 for the Chrome Web Store).")

    icons = manifest.get("icons")
    if not isinstance(icons, dict) or "128" not in icons:
        errors.append("icons must include a 128x128 PNG for the Chrome Web Store.")

    refs = _referenced_files(manifest)
    if not refs:
        errors.append("manifest does not reference any files.")

    resolved_root = extension_dir.resolve()
    for rel in sorted(refs):
        if rel.startswith("/") or ".." in Path(rel).parts:
            errors.append(f"Unsafe path in manifest: {rel}")
            continue
        path = (extension_dir / rel).resolve()
        if resolved_root not in path.parents:
            errors.append(f"Referenced file escapes the extension folder: {rel}")
            continue
        if not path.is_file():
            errors.append(f"Referenced file is missing: {rel}")
            continue
        if path.suffix.lower() == ".png":
            size = _png_size(path)
            if size is None:
                errors.append(f"Not a valid PNG: {rel}")
            elif rel.startswith("icons/icon") and size[0] != size[1]:
                errors.append(f"Icon must be square: {rel} is {size[0]}x{size[1]}")
            elif rel.startswith("icons/icon") and rel[len("icons/icon") :].split(".")[0].isdigit():
                expected = int(rel[len("icons/icon") :].split(".")[0])
                if size != (expected, expected):
                    errors.append(f"{rel} is {size[0]}x{size[1]}, expected {expected}x{expected}")

    for key, expected in (("16", 16), ("32", 32), ("48", 48), ("128", 128)):
        if isinstance(icons, dict) and key in icons and (extension_dir / icons[key]).is_file():
            size = _png_size(extension_dir / icons[key])
            if size != (expected, expected):
                errors.append(f"icons[{key}] must be {expected}x{expected} (got {size}).")

    for html_path in extension_dir.rglob("*.html"):
        html = html_path.read_text(encoding="utf-8")
        if re.search(r"<script(?![^>]*\bsrc=)[^>]*>", html, flags=re.IGNORECASE):
            errors.append(f"Inline <script> is not allowed by MV3 CSP: {html_path.name}")

    for js_path in extension_dir.rglob("*.js"):
        source = js_path.read_text(encoding="utf-8")
        for pattern in (r"\beval\s*\(", r"\bnew\s+Function\s*\(", r"\bdocument\.write\s*\("):
            if re.search(pattern, source):
                errors.append(f"Disallowed dynamic-code pattern {pattern!r} in {js_path.name}")

    return errors


def build_zip(
    output_path: Path | None = None,
    extension_dir: Path = EXTENSION_DIR,
) -> Path:
    """Validates the extension and writes an upload-ready zip (manifest at archive root)."""
    extension_dir = Path(extension_dir)
    errors = validate_extension(extension_dir)
    if errors:
        raise ValueError("Extension validation failed:\n" + "\n".join(f" - {e}" for e in errors))

    manifest = load_manifest(extension_dir)
    if output_path is None:
        output_path = DIST_DIR / f"codera-extension-v{manifest['version']}.zip"
    else:
        output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    files = sorted(
        path
        for path in extension_dir.rglob("*")
        if path.is_file()
        and not any(
            part in SKIP_PARTS or part.startswith(".")
            for part in path.relative_to(extension_dir).parts
        )
    )
    with zipfile.ZipFile(output_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in files:
            archive.write(path, arcname=path.relative_to(extension_dir).as_posix())
    return output_path


def publish_site_download(
    zip_path: Path,
    site_download_dir: Path = SITE_DOWNLOAD_DIR,
    extension_dir: Path = EXTENSION_DIR,
) -> Path:
    """Copies the current extension zip into docs/downloads for the GitHub Pages site."""
    version = load_manifest(extension_dir)["version"]
    site_download_dir = Path(site_download_dir)
    site_download_dir.mkdir(parents=True, exist_ok=True)
    target = site_download_dir / f"codera-extension-v{version}.zip"
    for stale in site_download_dir.glob("codera-extension-v*.zip"):
        if stale.name != target.name:
            stale.unlink()
    shutil.copy2(zip_path, target)
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path, default=None, help="Output zip path (default: dist/...).")
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Validate the extension without building a zip.",
    )
    args = parser.parse_args(argv)

    errors = validate_extension()
    if errors:
        print("Extension validation failed:")
        for error in errors:
            print(f" - {error}")
        return 1

    if args.check_only:
        print("Extension is valid.")
        return 0

    output = build_zip(args.output)
    print(f"Built {output} ({output.stat().st_size:,} bytes)")
    site_download = publish_site_download(output)
    print(f"Published website download {site_download} ({site_download.stat().st_size:,} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
