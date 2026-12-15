"""Mark the minor version of a release as supported in SECURITY.md.

Run by the release workflow with the version and the path to SECURITY.md:

    python3 .github/scripts/security_versions.py VERSION SECURITY.md

The supported row becomes the minor version (0.1.5 gives 0.1.x), the row below
it says that everything before the minor version is unsupported, and the policy
sentence names the minor version. The file is rewritten in place. A text that
doesn't match the layout raises, so a change to the table is noticed.
"""
import re
import sys

VERSION = re.compile(r"^(\d+)\.(\d+)\.\d+$")


def minor_of(version):
    m = VERSION.match(version)
    if not m:
        raise ValueError("not a final version like 1.2.0: {!r}".format(version))
    return "{}.{}".format(m.group(1), m.group(2))


def update(text, version):
    minor = minor_of(version)
    rules = [
        # The cells keep the widths the table is laid out with (7 and 18 characters).
        (r"\| (?:\d+\.\d+\.\d+|\d+\.\d+\.x) +\| :white_check_mark: \|",
         "| {} | :white_check_mark: |".format(("{}.x".format(minor)).ljust(7))),
        (r"\| < (?:\d+\.\d+\.\d+|\d+\.\d+) +\| :x: +\|",
         "| {} | {} |".format(("< {}".format(minor)).ljust(7), ":x:".ljust(18))),
        (r"Only the latest (?:release|minor version) \(currently [\d.x]+\) receives security fixes(?:, in its newest patch release)?\.",
         "Only the latest minor version (currently {}.x) receives security fixes, in its newest patch release.".format(minor)),
    ]
    for pattern, replacement in rules:
        text, count = re.subn(pattern, replacement, text)
        if count != 1:
            raise ValueError("SECURITY.md has no single match for {!r}".format(pattern))
    return text


def main(argv):
    if len(argv) != 3:
        sys.exit("usage: security_versions.py VERSION SECURITY.md")
    version, path = argv[1], argv[2]
    with open(path, encoding="utf-8") as f:
        text = f.read()
    new = update(text, version)
    if new != text:
        with open(path, "w", encoding="utf-8") as f:
            f.write(new)


if __name__ == "__main__":
    main(sys.argv)
