"""The next version to release, worked out from the last final release tag.

The last final tag (v0.1.6, not v0.1.6-alpine.1 or v0.2.0-rc.1) is the source of
truth. A patch release adds one to the patch number, except that when the patch
would reach 10 the minor number goes up and the patch goes back to 0 (0.1.9 is
followed by 0.2.0). A minor or major bump is asked for by name.

Usage: next_version.py patch|minor|major   (run in a checkout with its tags)
Prints the version without a "v".
"""

import re
import subprocess
import sys

FINAL = re.compile(r"^v(\d+)\.(\d+)\.(\d+)$")
BUMPS = ("patch", "minor", "major")


def last_final(tags):
    """The highest final release among the tags, as (major, minor, patch)."""
    found = [tuple(int(n) for n in m.groups()) for m in map(FINAL.match, tags) if m]
    return max(found, default=(0, 0, 0))


def next_version(last, bump):
    major, minor, patch = last
    if bump == "major":
        return (major + 1, 0, 0)
    if bump == "minor":
        return (major, minor + 1, 0)
    if bump == "patch":
        if patch + 1 >= 10:  # the patch would reach 10: roll over to the next minor
            return (major, minor + 1, 0)
        return (major, minor, patch + 1)
    raise ValueError(f"bump must be one of {', '.join(BUMPS)}, not {bump!r}")


def format_version(version):
    return "%d.%d.%d" % version


def main(argv):
    if len(argv) != 2 or argv[1] not in BUMPS:
        print(f"usage: next_version.py {'|'.join(BUMPS)}", file=sys.stderr)
        return 2
    tags = subprocess.run(
        ["git", "tag", "--list", "v*"], capture_output=True, text=True, check=True
    ).stdout.split()
    print(format_version(next_version(last_final(tags), argv[1])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
