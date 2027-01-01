import importlib.util
import re
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EXTENSION_DIR = REPO_ROOT / "extension"
PACKAGER_PATH = REPO_ROOT / "scripts" / "package_extension.py"


def _load_packager():
    spec = importlib.util.spec_from_file_location("package_extension", PACKAGER_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


package_extension = _load_packager()


class ExtensionPackageTests(unittest.TestCase):
    def test_extension_is_valid(self):
        self.assertEqual(package_extension.validate_extension(), [])

    def test_manifest_metadata_and_permissions(self):
        manifest = package_extension.load_manifest()
        self.assertEqual(manifest["manifest_version"], 3)
        self.assertEqual(manifest["version"], "1.3.0")
        self.assertLessEqual(len(manifest["description"]), 132)
        self.assertFalse(manifest.get("externally_connectable"))
        self.assertEqual(manifest.get("permissions"), ["storage"])
        self.assertEqual(manifest.get("background", {}).get("service_worker"), "background.js")
        for host in (
            "https://github.com/*",
            "http://127.0.0.1:8000/*",
            "http://localhost:8000/*",
        ):
            self.assertIn(host, manifest["host_permissions"])
        self.assertTrue(
            any(host.startswith("https://") and host.endswith("/*") for host in manifest["host_permissions"])
        )
        self.assertTrue(manifest.get("optional_host_permissions"))

    def test_self_hosted_backend_config_is_consistent_across_extension_files(self):
        manifest = package_extension.load_manifest()
        shared_js = (EXTENSION_DIR / "shared.js").read_text(encoding="utf-8")
        background_js = (EXTENSION_DIR / "background.js").read_text(encoding="utf-8")
        popup_js = (EXTENSION_DIR / "popup.js").read_text(encoding="utf-8")
        popup_html = (EXTENSION_DIR / "popup.html").read_text(encoding="utf-8")
        self.assertIn('LOCAL_API_BASE = "http://127.0.0.1:8000"', shared_js)
        self.assertIn(
            'SETUP_GUIDE_URL = "https://shreyavni.github.io/Revlo-PR/#setup-backend"',
            shared_js,
        )
        self.assertNotIn("DEFAULT_HOSTED_API_BASE", shared_js)
        self.assertIn("RevloShared", background_js)
        self.assertIn("RevloShared", popup_js)
        self.assertIn("SETUP_GUIDE_URL", background_js)
        self.assertIn("SETUP_GUIDE_URL", popup_js)
        self.assertIn('importScripts("shared.js")', background_js)
        self.assertIn('src="shared.js"', popup_html)
        self.assertIn("https://shreyavni.github.io/Revlo-PR/#setup-backend", popup_html)
        self.assertIn(f'v{manifest["version"]}', popup_html)
        self.assertEqual(
            manifest["host_permissions"],
            [
                "https://github.com/*",
                "http://127.0.0.1:8000/*",
                "http://localhost:8000/*",
            ],
        )
        for source in (shared_js, background_js, popup_js, popup_html):
            self.assertNotIn("DEFAULT_HOSTED_API_BASE", source)
            self.assertNotIn("onrender.com", source)

    def test_render_blueprint_is_free_lightweight_and_generic(self):
        render_yaml = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")
        requirements = (REPO_ROOT / "backend" / "requirements-hosted.txt").read_text(
            encoding="utf-8"
        )
        service_name = re.search(r"^\s*name:\s*(\S+)\s*$", render_yaml, re.MULTILINE).group(1)
        self.assertEqual(service_name, "revlo-pr-backend")
        self.assertNotIn("shreyavni-codera-backend", render_yaml)
        for expected in (
            "plan: free",
            "runtime: python",
            "REVLO_HOSTED_MODE",
            "REVLO_LIGHTWEIGHT_MODE",
            "backend/requirements-hosted.txt",
            "healthCheckPath: /health",
        ):
            self.assertIn(expected, render_yaml)
        requirement_lines = [
            line.strip().lower()
            for line in requirements.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        for banned in ("chromadb", "onnxruntime", "jina"):
            self.assertFalse(any(banned in line for line in requirement_lines))

    def test_manifest_referenced_files_exist(self):
        manifest = package_extension.load_manifest()
        refs = package_extension._referenced_files(manifest)
        self.assertIn("content.js", refs)
        self.assertIn("panel.css", refs)
        self.assertIn("background.js", refs)
        for rel in refs:
            self.assertTrue((EXTENSION_DIR / rel).is_file(), f"Missing {rel}")

    def test_popup_has_no_inline_handlers(self):
        popup_html = (EXTENSION_DIR / "popup.html").read_text(encoding="utf-8")
        self.assertNotRegex(popup_html, r"\son[a-z]+\s*=")
        self.assertIn('src="shared.js"', popup_html)
        self.assertIn('src="popup-feedback.js"', popup_html)
        self.assertIn('src="popup.js"', popup_html)
        self.assertIn('href="popup.css"', popup_html)

    def test_extension_js_does_not_use_dynamic_code(self):
        for js_file in EXTENSION_DIR.glob("*.js"):
            source = js_file.read_text(encoding="utf-8")
            for pattern in ("eval(", "new Function", "document.write("):
                self.assertNotIn(pattern, source, f"{pattern} found in {js_file.name}")

    def test_content_script_uses_background_worker(self):
        content_js = (EXTENSION_DIR / "content.js").read_text(encoding="utf-8")
        self.assertIn("revlo-review", content_js)
        self.assertIn("revlo:feedback", content_js)
        self.assertNotIn("http://127.0.0.1:8000/review", content_js)

    def test_feedback_dpo_ui_and_worker_wiring(self):
        popup_html = (EXTENSION_DIR / "popup.html").read_text(encoding="utf-8")
        popup_js = (EXTENSION_DIR / "popup.js").read_text(encoding="utf-8")
        popup_feedback_js = (EXTENSION_DIR / "popup-feedback.js").read_text(encoding="utf-8")
        background_js = (EXTENSION_DIR / "background.js").read_text(encoding="utf-8")
        content_js = (EXTENSION_DIR / "content.js").read_text(encoding="utf-8")

        for element_id in (
            "tabFeedback",
            "panelFeedback",
            "statAccepted",
            "statRejected",
            "statPairs",
            "exportDpoBtn",
            "feedbackList",
        ):
            self.assertIn(f'id="{element_id}"', popup_html)

        self.assertIn("false positive or bad fix", popup_html)
        self.assertIn("Reject (false positive or bad fix)", popup_feedback_js)
        self.assertIn("gemini-3.5-flash", popup_html)
        self.assertIn("gemini-3.5-flash-lite", popup_js)
        self.assertNotIn("gemini-2.5-flash-lite", popup_js)
        self.assertIn("Export DPO dataset", popup_html)
        self.assertIn("createFeedbackController", popup_js)
        for message_type in (
            "revlo:feedback-list",
            "revlo:feedback-remove",
            "revlo:feedback-export",
        ):
            self.assertIn(f'"{message_type}"', background_js)
            self.assertIn(f'"{message_type}"', popup_feedback_js)

        self.assertIn("Confirm reject", content_js)
        self.assertIn("Reject (false positive or bad fix)", content_js)
        self.assertIn("verified fix", content_js.lower())
        self.assertNotIn("sandbox-verified", content_js.lower())
        self.assertIn("chrome.storage.onChanged", content_js)

    def test_hosted_byok_extension_wiring(self):
        popup_html = (EXTENSION_DIR / "popup.html").read_text(encoding="utf-8")
        popup_js = (EXTENSION_DIR / "popup.js").read_text(encoding="utf-8")
        popup_feedback_js = (EXTENSION_DIR / "popup-feedback.js").read_text(encoding="utf-8")
        shared_js = (EXTENSION_DIR / "shared.js").read_text(encoding="utf-8")
        background_js = (EXTENSION_DIR / "background.js").read_text(encoding="utf-8")
        content_js = (EXTENSION_DIR / "content.js").read_text(encoding="utf-8")

        for element_id in ("apiBaseMode", "apiBaseCustom", "customApiBaseField", "setupGuideLink"):
            self.assertIn(f'id="{element_id}"', popup_html)
        self.assertIn('<option value="custom">Self-hosted URL</option>', popup_html)
        self.assertIn('<option value="local">Local (127.0.0.1:8000)</option>', popup_html)
        self.assertNotIn('value="hosted"', popup_html)
        self.assertIn("never stored by your backend", popup_html)
        self.assertIn("Backend not configured", popup_html)
        self.assertIn("Backend not configured", popup_js)
        self.assertIn("Backend connected", popup_js)
        self.assertIn("Backend offline", popup_js)

        self.assertIn("X-Revlo-Client-Id", background_js)
        self.assertIn("revloClientId", background_js)
        self.assertIn("crypto.randomUUID", background_js)
        self.assertIn("SETUP_GUIDE_URL", shared_js)
        self.assertNotIn("DEFAULT_HOSTED_API_BASE", shared_js)
        self.assertIn("resolveApiConfig", background_js)
        self.assertIn("UNCONFIGURED_ERROR", background_js)

        self.assertIn("RevloShared", popup_js)
        self.assertIn("resolveStoredApiConfig", popup_js)
        self.assertIn("apiBaseMode", popup_js)
        self.assertIn("ollamaTab", popup_js)
        self.assertIn("downloadTextFile", popup_feedback_js)
        self.assertIn("application/x-ndjson", popup_feedback_js)
        self.assertIn("data.content", popup_feedback_js)

        self.assertIn("apiKeys", content_js)
        self.assertIn("Self-hosted backend", content_js)
        self.assertIn("keys sent per request", content_js)
        self.assertIn("Provider keys never stored", content_js)
        self.assertNotIn("Revlo PR API", content_js)
        self.assertNotIn("Revlo PR API", popup_js)
        self.assertNotIn("Revlo PR API", popup_html)
        self.assertIn("Retry-After", background_js)
        self.assertIn("retryAfter", background_js)
        self.assertIn("retryAfter", content_js)
        self.assertIn("Try again in ", content_js)
        self.assertNotIn("Local backend · 127.0.0.1:8000", content_js)
        self.assertNotIn("Is it still running?", content_js)

    def test_build_zip_has_manifest_at_root(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir) / "revlo.zip"
            built = package_extension.build_zip(output)
            self.assertEqual(built, output)
            with zipfile.ZipFile(built) as archive:
                names = archive.namelist()
            self.assertIn("manifest.json", names)
            self.assertIn("background.js", names)
            self.assertIn("shared.js", names)
            self.assertIn("content.js", names)
            self.assertIn("panel.css", names)
            self.assertIn("popup.html", names)
            self.assertIn("popup-feedback.js", names)
            self.assertIn("icons/icon128.png", names)
            self.assertFalse(any(name.startswith("/") or ".." in name for name in names))
            self.assertFalse(any(name.endswith((".md", ".py", ".zip")) for name in names))

    def test_site_landing_page_and_download_are_current(self):
        version = package_extension.load_manifest()["version"]
        index_html = (REPO_ROOT / "docs" / "index.html").read_text(encoding="utf-8")
        self.assertIn(f"downloads/revlo-extension-v{version}.zip", index_html)
        self.assertIn('href="site.css"', index_html)
        self.assertIn('src="site.js"', index_html)
        for asset in ("site.css", "site.js", "privacy.html", f"downloads/revlo-extension-v{version}.zip"):
            self.assertTrue((REPO_ROOT / "docs" / asset).is_file(), f"Missing docs/{asset}")

        privacy_html = (REPO_ROOT / "docs" / "privacy.html").read_text(encoding="utf-8")
        self.assertIn('href="index.html"', privacy_html)
        self.assertIn(f'href="downloads/revlo-extension-v{version}.zip"', privacy_html)

        site_zip = REPO_ROOT / "docs" / "downloads" / f"revlo-extension-v{version}.zip"
        with zipfile.ZipFile(site_zip) as archive:
            self.assertIn("manifest.json", archive.namelist())
            self.assertEqual(
                archive.read("manifest.json").replace(b"\r\n", b"\n"),
                (EXTENSION_DIR / "manifest.json").read_bytes().replace(b"\r\n", b"\n"),
            )

        # The site must describe the self-hosted backend setup flow rather than claim there are no servers.
        self.assertIn('id="setup-backend"', index_html)
        for expected in (
            "Render Blueprint",
            "Docker",
            "Local Python",
            "Self-hosted URL",
            "Backend not configured",
        ):
            self.assertIn(expected, index_html)
        for stale in (
            "There are no Revlo PR servers",
            "Why do I need to run a local backend?",
            "Start the local backend",
            "Local-first",
            "No cloud account",
            "Local backend by design",
            "Hosted HTTPS API",
            "no localhost",
            "Hosted (recommended)",
        ):
            self.assertNotIn(stale, index_html)
        self.assertNotIn("no developer-operated servers", privacy_html)
        self.assertIn("hosted-safety", privacy_html.lower())
        self.assertNotIn("hf.space", index_html)
        self.assertIn("Render", index_html)
        self.assertNotIn("hf.space", privacy_html)

    def test_no_owner_hosted_backend_references(self):
        targets = [
            *EXTENSION_DIR.glob("*.js"),
            EXTENSION_DIR / "manifest.json",
            EXTENSION_DIR / "popup.html",
            REPO_ROOT / "render.yaml",
            REPO_ROOT / "README.md",
            REPO_ROOT / "docs" / "index.html",
            REPO_ROOT / "docs" / "privacy.html",
            REPO_ROOT / "docs" / "PRIVACY.md",
            REPO_ROOT / "docs" / "CHROME_WEB_STORE.md",
            REPO_ROOT / "docs" / "DPO_COLAB.md",
        ]
        for path in targets:
            self.assertNotIn(
                "shreyavni-codera-backend",
                path.read_text(encoding="utf-8"),
                f"Owner backend reference left in {path}",
            )

    def test_publish_site_download_removes_stale_versions(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            temp = Path(temp_dir)
            built = package_extension.build_zip(temp / "built.zip")
            site_dir = temp / "downloads"
            site_dir.mkdir()
            stale = site_dir / "revlo-extension-v0.0.1.zip"
            stale.write_bytes(b"old")
            published = package_extension.publish_site_download(built, site_dir)
            version = package_extension.load_manifest()["version"]
            self.assertEqual(published.name, f"revlo-extension-v{version}.zip")
            self.assertTrue(published.is_file())
            self.assertFalse(stale.exists())

    def test_validate_detects_missing_icon(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            copy_dir = Path(temp_dir) / "extension"
            shutil.copytree(EXTENSION_DIR, copy_dir)
            (copy_dir / "icons" / "icon48.png").unlink()
            errors = package_extension.validate_extension(copy_dir)
            self.assertTrue(any("icon48.png" in error for error in errors), errors)

    def test_validate_detects_missing_referenced_script(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            copy_dir = Path(temp_dir) / "extension"
            shutil.copytree(EXTENSION_DIR, copy_dir)
            (copy_dir / "background.js").unlink()
            errors = package_extension.validate_extension(copy_dir)
            self.assertTrue(any("background.js" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
