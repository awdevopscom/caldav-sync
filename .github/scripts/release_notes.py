"""Write the release notes for one version, as Markdown, to stdout.

Run by the release workflow after it has tagged the commit:

    python3 .github/scripts/release_notes.py VERSION [SUMMARY]

The notes list every commit since the previous final release (merges left
out), so a prerelease such as 1.2.0-rc.1 shows everything heading for 1.2.0.
SUMMARY is optional free text, shown above the commit list. The GitHub
repository and the image name come from GITHUB_SERVER_URL, GITHUB_REPOSITORY
and IMAGE, which Actions sets; without them those lines are left out.
"""
import os
import re
import subprocess
import sys

FINAL = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")


def previous_release(tags, version):
    """The highest final release tag (vX.Y.Z, no suffix) other than this
    version's own, or None if there is none. tags are the tags reachable from
    the release commit."""
    own = "v" + version
    finals = [t for t in tags if FINAL.match(t) and t != own]
    if not finals:
        return None
    return max(finals, key=lambda t: tuple(int(n) for n in FINAL.match(t).groups()))


def build_notes(version, previous, commits, summary="", repo_url="", image=""):
    """commits: (short sha, subject) pairs, newest first."""
    lines = ["## caldav-sync " + version, ""]
    summary = (summary or "").strip()
    if summary:
        lines += [summary, ""]
    if image:
        lines += ["```sh", "docker pull {}:{}".format(image, version), "```", ""]
    if previous:
        lines += ["### Changes since {}".format(previous), ""]
    else:
        lines += ["### Changes", "", "First release.", ""]
    if commits:
        lines += ["- {} ({})".format(subject, sha) for sha, subject in commits]
    else:
        lines.append("No code changes: the image was rebuilt from the same commits.")
    if previous and repo_url:
        lines += ["", "Full diff: {}/compare/{}...v{}".format(repo_url, previous, version)]
    return "\n".join(lines) + "\n"


def git(*args):
    return subprocess.run(("git",) + args, check=True, capture_output=True, text=True).stdout


def main(argv):
    if len(argv) not in (2, 3):
        sys.exit("usage: release_notes.py VERSION [SUMMARY]")
    version = argv[1]
    summary = argv[2] if len(argv) == 3 else ""
    head = "v" + version
    previous = previous_release(git("tag", "--merged", head, "--list", "v*").split(), version)
    span = "{}..{}".format(previous, head) if previous else head
    commits = []
    for line in git("log", "--no-merges", "--format=%h %s", span).splitlines():
        sha, _, subject = line.partition(" ")
        commits.append((sha, subject))
    server, repo = os.environ.get("GITHUB_SERVER_URL"), os.environ.get("GITHUB_REPOSITORY")
    repo_url = "{}/{}".format(server, repo) if server and repo else ""
    sys.stdout.write(build_notes(version, previous, commits, summary, repo_url, os.environ.get("IMAGE", "")))


if __name__ == "__main__":
    main(sys.argv)
