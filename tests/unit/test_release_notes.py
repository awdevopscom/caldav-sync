"""The release notes the release workflow publishes (.github/scripts/release_notes.py)."""
import importlib.util
import os
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
_spec = importlib.util.spec_from_file_location(
    "release_notes", os.path.join(ROOT, ".github", "scripts", "release_notes.py"))
release_notes = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_notes)

COMMITS = [("b2b2b2b", "Second change"), ("a1a1a1a", "First change")]
REPO = "https://github.com/example/caldav-sync"


class PreviousReleaseTests(unittest.TestCase):
    def test_picks_the_highest_final_release_by_number_not_by_text(self):
        tags = ["v0.9.0", "v0.10.0", "v0.2.0"]
        self.assertEqual(release_notes.previous_release(tags, "0.11.0"), "v0.10.0")

    def test_prereleases_are_never_the_starting_point(self):
        tags = ["v0.1.2", "v0.1.2-alpine.1", "v0.2.0-rc.1"]
        self.assertEqual(release_notes.previous_release(tags, "0.2.0-rc.2"), "v0.1.2")

    def test_the_version_being_released_is_not_its_own_previous_release(self):
        self.assertEqual(release_notes.previous_release(["v0.1.0", "v0.2.0"], "0.2.0"), "v0.1.0")

    def test_first_release_has_none(self):
        self.assertIsNone(release_notes.previous_release(["v0.1.0-rc.1"], "0.1.0"))


class BuildNotesTests(unittest.TestCase):
    def test_lists_every_commit_with_its_sha_newest_first(self):
        notes = release_notes.build_notes("1.2.0", "v1.1.0", COMMITS)
        self.assertIn("### Changes since v1.1.0", notes)
        self.assertLess(notes.index("- Second change (b2b2b2b)"), notes.index("- First change (a1a1a1a)"))

    def test_summary_comes_before_the_commit_list(self):
        notes = release_notes.build_notes("1.2.0", "v1.1.0", COMMITS, summary="  Faster sync.  ")
        self.assertIn("\nFaster sync.\n", notes)
        self.assertLess(notes.index("Faster sync."), notes.index("### Changes"))

    def test_no_summary_leaves_no_gap(self):
        notes = release_notes.build_notes("1.2.0", "v1.1.0", COMMITS, summary="   ")
        self.assertTrue(notes.startswith("## caldav-sync 1.2.0\n\n### Changes since v1.1.0\n"))

    def test_links_the_full_diff_and_shows_the_pull_command(self):
        notes = release_notes.build_notes("1.2.0", "v1.1.0", COMMITS, repo_url=REPO, image="me/caldav-sync")
        self.assertIn(REPO + "/compare/v1.1.0...v1.2.0", notes)
        self.assertIn("docker pull me/caldav-sync:1.2.0", notes)

    def test_first_release_says_so_and_has_no_diff_link(self):
        notes = release_notes.build_notes("0.1.0", None, COMMITS, repo_url=REPO)
        self.assertIn("First release.", notes)
        self.assertNotIn("/compare/", notes)

    def test_a_rebuild_with_no_new_commits_says_so(self):
        self.assertIn("No code changes", release_notes.build_notes("1.2.1", "v1.2.0", []))


if __name__ == "__main__":
    unittest.main()
