"""The next release version (.github/scripts/next_version.py)."""

import importlib.util
import os
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_spec = importlib.util.spec_from_file_location(
    "next_version", os.path.join(ROOT, ".github", "scripts", "next_version.py"))
next_version = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(next_version)


class NextVersionTests(unittest.TestCase):
    def test_a_patch_adds_one_to_the_last_final_release(self):
        tags = ["v0.1.0", "v0.1.6"]
        last = next_version.last_final(tags)
        self.assertEqual(next_version.format_version(next_version.next_version(last, "patch")), "0.1.7")

    def test_patch_nine_rolls_over_to_the_next_minor(self):
        self.assertEqual(next_version.next_version((0, 1, 9), "patch"), (0, 2, 0))

    def test_patch_eight_still_goes_to_nine(self):
        self.assertEqual(next_version.next_version((0, 1, 8), "patch"), (0, 1, 9))

    def test_minor_and_major_bumps_reset_the_lower_numbers(self):
        self.assertEqual(next_version.next_version((0, 1, 6), "minor"), (0, 2, 0))
        self.assertEqual(next_version.next_version((0, 1, 6), "major"), (1, 0, 0))

    def test_an_unknown_bump_is_refused(self):
        with self.assertRaises(ValueError):
            next_version.next_version((0, 1, 6), "huge")

    def test_prereleases_and_other_tags_are_never_the_starting_point(self):
        tags = ["v0.1.2", "v0.1.2-alpine.1", "v0.2.0-rc.1", "v0.1.6", "release-1"]
        self.assertEqual(next_version.last_final(tags), (0, 1, 6))

    def test_the_highest_version_is_picked_by_number_not_by_text(self):
        self.assertEqual(next_version.last_final(["v0.9.0", "v0.10.0"]), (0, 10, 0))

    def test_no_tags_starts_at_zero(self):
        self.assertEqual(next_version.next_version(next_version.last_final([]), "patch"), (0, 0, 1))


if __name__ == "__main__":
    unittest.main()
