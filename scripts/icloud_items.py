"""Rewrites events that iCloud refuses into an equivalent form it accepts.

iCloud refuses a timed event with no DTEND or DURATION (it answers the PUT with
404). RFC 5545 says such an event ends when it starts, and Fastmail stores every
zero-length event that way, so these failed at every sync until the event was
edited by hand.

add_end() writes the implied end out: it adds a DTEND equal to DTSTART, with the
same parameters (time zone), so the event means exactly the same. iCloud accepts
that form (vdirsyncer issue #1200).

drop_added_end() undoes it when an event is read back from iCloud. Without that,
vdirsyncer would see the iCloud copy differ from the Fastmail one and copy it
back to Fastmail, which drops the DTEND again: the event would bounce between
the two at every sync.

Only the lines of the affected VEVENTs change; everything else, including line
folding, is kept byte for byte. Standard library only.
"""


def _logical_lines(raw):
    """Split iCalendar text into logical lines: lists of the physical lines
    that make up each property (a folded property spans several)."""
    lines = []
    for physical in raw.splitlines():
        if physical[:1] in (" ", "\t") and lines:
            lines[-1].append(physical)
        else:
            lines.append([physical])
    return lines


def _split(logical):
    """Return (NAME, params, value) of one logical line. params is the text
    between the name and the value separator, such as ';TZID=Europe/London'."""
    text = logical[0] + "".join(part[1:] for part in logical[1:])
    in_quotes = False
    name_end = None
    for i, char in enumerate(text):
        if char == '"':
            in_quotes = not in_quotes
        elif not in_quotes and char in ";:" and name_end is None:
            name_end = i
            if char == ":":
                return text[:i].upper(), "", text[i + 1:]
        elif not in_quotes and char == ":":
            return text[:name_end].upper(), text[name_end:i], text[i + 1:]
    return text.upper(), "", ""


def _is_date_time(params, value):
    """True for a DATE-TIME start. All-day events (VALUE=DATE) are left alone:
    with no end they last one day, and iCloud accepts them."""
    if "VALUE=DATE" in params.upper().replace('"', "") and "VALUE=DATE-TIME" not in params.upper():
        return False
    return "T" in value.upper()


def _events(lines):
    """Yield (start, end) index ranges of the properties that belong directly to
    each VEVENT (not to a VALARM inside it)."""
    stack = []
    for i, logical in enumerate(lines):
        name, _, value = _split(logical)
        if name == "BEGIN":
            stack.append((value.strip().upper(), i))
        elif name == "END" and stack:
            component, begin = stack.pop()
            if component == "VEVENT":
                yield begin, i


def _own_props(lines, begin, end):
    """Indexes of the properties of the VEVENT at lines[begin:end], skipping
    any nested component."""
    depth = 0
    for i in range(begin + 1, end):
        name, _, _ = _split(lines[i])
        if name == "BEGIN":
            depth += 1
        elif name == "END":
            depth -= 1
        elif depth == 0:
            yield i


def _rewrite(raw, change):
    lines = _logical_lines(raw)
    edits = {}  # index -> replacement list of logical lines
    for begin, end in _events(lines):
        props = {}
        for i in _own_props(lines, begin, end):
            props.setdefault(_split(lines[i])[0], i)
        change(lines, props, edits)
    if not edits:
        return raw
    out = []
    for i, logical in enumerate(lines):
        for new in edits.get(i, [logical]):
            out.extend(new)
    return "\r\n".join(out) + "\r\n"


def add_end(raw):
    """Return raw with DTEND:<start> added to every timed VEVENT that has no
    DTEND and no DURATION. Returns raw unchanged when nothing needs adding."""

    def change(lines, props, edits):
        start = props.get("DTSTART")
        if start is None or "DTEND" in props or "DURATION" in props:
            return
        _, params, value = _split(lines[start])
        if _is_date_time(params, value):
            edits[start] = [lines[start], [f"DTEND{params}:{value}"]]

    return _rewrite(raw, change)


def drop_added_end(raw):
    """Undo add_end(): remove DTEND from every timed VEVENT whose DTEND is
    identical to its DTSTART (same parameters, same value)."""

    def change(lines, props, edits):
        start, stop = props.get("DTSTART"), props.get("DTEND")
        if start is None or stop is None:
            return
        _, start_params, start_value = _split(lines[start])
        _, stop_params, stop_value = _split(lines[stop])
        if (_is_date_time(start_params, start_value)
                and (start_params, start_value) == (stop_params, stop_value)):
            edits[stop] = []

    return _rewrite(raw, change)
