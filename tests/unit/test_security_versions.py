"""SECURITY.md's supported-version table, updated by the release workflow
(.github/scripts/security_versions.py)."""
import importlib.util
import os
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_spec = importlib.util.spec_from_file_location(
    "security_versions", os.path.join(ROOT, ".github", "scripts", "security_versions.py"))
security_versions = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(security_versions)

LAYOUT = """# Security Policy

## Supported Versions

| Version | Supported          |
| ------- | ------------------ |
| 0.1.2   | :white_check_mark: |
| < 0.1.2 | :x:                |

Only the latest release (currently 0.1.2) receives security fixes. Please update to it before reporting an issue.
"""


class SecurityVersionsTests(unittest.TestCase):
    def test_a_new_minor_version_becomes_the_supported_row(self):
        text = security_versions.update(LAYOUT, "0.2.0")
        self.assertIn("| 0.2.x   | :white_check_mark: |", text)
        self.assertIn("| < 0.2   | :x:                |", text)
        self.assertIn("Only the latest minor version (currently 0.2.x) receives security fixes", text)
        self.assertNotIn("0.1.2", text)

    def test_a_patch_release_of_the_same_minor_changes_nothing(self):
        once = security_versions.update(LAYOUT, "0.1.5")
        self.assertEqual(security_versions.update(once, "0.1.5"), once)
        self.assertEqual(security_versions.update(once, "0.1.6"), once)

    def test_an_unexpected_layout_is_refused(self):
        with self.assertRaises(ValueError):
            security_versions.update("# Security Policy\n", "0.2.0")

    def test_only_final_versions_are_accepted(self):
        with self.assertRaises(ValueError):
            security_versions.update(LAYOUT, "0.2.0-rc.1")


if __name__ == "__main__":
    unittest.main()
