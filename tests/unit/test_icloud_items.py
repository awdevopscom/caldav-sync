"""Tests for the rewrite that lets iCloud accept zero-length events
(scripts/icloud_items.py) and the vdirsyncer storage that applies it
(scripts/run_vdirsyncer.py)."""
import asyncio
import unittest
from unittest import mock

import support  # noqa: F401  (puts scripts/ on sys.path)

from icloud_items import add_end, drop_added_end  # noqa: E402

try:
    import run_vdirsyncer  # noqa: E402
except ImportError:  # vdirsyncer is only installed in the image
    run_vdirsyncer = None


def calendar(*event_lines, extra=""):
    return (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//test//EN\r\n"
        "BEGIN:VEVENT\r\nUID:e1\r\n"
        + "".join(line + "\r\n" for line in event_lines)
        + "SUMMARY:Call\r\nEND:VEVENT\r\n"
        + extra
        + "END:VCALENDAR\r\n"
    )


def lines_named(text, name):
    return [l for l in text.splitlines() if l.startswith((name + ":", name + ";"))]


class AddEndTests(unittest.TestCase):
    def test_a_timed_event_with_no_end_gets_an_end_equal_to_its_start(self):
        raw = calendar("DTSTART:20270103T100000Z")
        self.assertEqual(lines_named(add_end(raw), "DTEND"), ["DTEND:20270103T100000Z"])

    def test_the_end_keeps_the_start_time_zone(self):
        raw = calendar("DTSTART;TZID=Europe/London:20270103T100000")
        self.assertEqual(lines_named(add_end(raw), "DTEND"), ["DTEND;TZID=Europe/London:20270103T100000"])

    def test_the_end_is_placed_right_after_the_start(self):
        out = add_end(calendar("DTSTART:20270103T100000Z")).splitlines()
        self.assertEqual(out[out.index("DTSTART:20270103T100000Z") + 1], "DTEND:20270103T100000Z")

    def test_quoted_parameters_with_colons_are_kept_whole(self):
        raw = calendar('DTSTART;TZID="/example.org/Europe:London":20270103T100000')
        self.assertEqual(lines_named(add_end(raw), "DTEND"),
                         ['DTEND;TZID="/example.org/Europe:London":20270103T100000'])

    def test_events_with_an_end_or_a_duration_are_left_byte_for_byte(self):
        for raw in (calendar("DTSTART:20270103T100000Z", "DTEND:20270103T110000Z"),
                    calendar("DTSTART:20270103T100000Z", "DURATION:PT1H")):
            self.assertIs(add_end(raw), raw)

    def test_all_day_events_are_left_alone(self):
        raw = calendar("DTSTART;VALUE=DATE:20270103")
        self.assertIs(add_end(raw), raw)

    def test_explicit_date_time_value_counts_as_timed(self):
        raw = calendar("DTSTART;VALUE=DATE-TIME:20270103T100000Z")
        self.assertEqual(lines_named(add_end(raw), "DTEND"), ["DTEND;VALUE=DATE-TIME:20270103T100000Z"])

    def test_every_event_in_a_recurring_series_is_fixed(self):
        override = ("BEGIN:VEVENT\r\nUID:e1\r\nRECURRENCE-ID:20270110T100000Z\r\n"
                    "DTSTART:20270110T120000Z\r\nSUMMARY:Moved\r\nEND:VEVENT\r\n")
        raw = calendar("DTSTART:20270103T100000Z", "RRULE:FREQ=WEEKLY", extra=override)
        self.assertEqual(lines_named(add_end(raw), "DTEND"),
                         ["DTEND:20270103T100000Z", "DTEND:20270110T120000Z"])

    def test_an_alarm_inside_the_event_is_not_mistaken_for_the_event(self):
        alarm = "BEGIN:VALARM\r\nACTION:DISPLAY\r\nTRIGGER:-PT5M\r\nDURATION:PT5M\r\nREPEAT:1\r\nEND:VALARM"
        raw = calendar("DTSTART:20270103T100000Z", alarm)
        self.assertEqual(lines_named(add_end(raw), "DTEND"), ["DTEND:20270103T100000Z"])

    def test_time_zone_definitions_are_not_touched(self):
        tz = ("BEGIN:VTIMEZONE\r\nTZID:Europe/London\r\nBEGIN:STANDARD\r\nDTSTART:19701025T020000\r\n"
              "TZOFFSETFROM:+0100\r\nTZOFFSETTO:+0000\r\nEND:STANDARD\r\nEND:VTIMEZONE\r\n")
        raw = calendar("DTSTART;TZID=Europe/London:20270103T100000", extra=tz)
        self.assertEqual(len(lines_named(add_end(raw), "DTEND")), 1)

    def test_folded_lines_elsewhere_are_kept(self):
        raw = calendar("DTSTART:20270103T100000Z", "DESCRIPTION:a long line that is\r\n  folded")
        self.assertIn("DESCRIPTION:a long line that is\r\n  folded\r\n", add_end(raw))

    def test_lowercase_property_names_are_recognised(self):
        raw = calendar("dtstart:20270103T100000Z", "duration:PT1H")
        self.assertIs(add_end(raw), raw)


class DropAddedEndTests(unittest.TestCase):
    def test_round_trip_gives_back_the_original(self):
        for start in ("DTSTART:20270103T100000Z", "DTSTART;TZID=Europe/London:20270103T100000"):
            raw = calendar(start)
            self.assertEqual(drop_added_end(add_end(raw)), raw)

    def test_a_real_end_is_kept(self):
        raw = calendar("DTSTART:20270103T100000Z", "DTEND:20270103T110000Z")
        self.assertIs(drop_added_end(raw), raw)

    def test_an_end_in_another_time_zone_is_kept(self):
        raw = calendar("DTSTART;TZID=Europe/London:20270103T100000", "DTEND;TZID=Europe/Paris:20270103T100000")
        self.assertIs(drop_added_end(raw), raw)

    def test_all_day_events_keep_their_end(self):
        raw = calendar("DTSTART;VALUE=DATE:20270103", "DTEND;VALUE=DATE:20270103")
        self.assertIs(drop_added_end(raw), raw)


@unittest.skipIf(run_vdirsyncer is None, "vdirsyncer is not installed (it is in the image)")
class StorageTests(unittest.TestCase):
    """The iCloud storage writes the fixed event and reads back the original."""

    def setUp(self):
        from vdirsyncer.storage.dav import CalDAVStorage
        from vdirsyncer.vobject import Item
        self.Item = Item
        self.base = CalDAVStorage
        self.storage = run_vdirsyncer.ICloudCalDAVStorage.__new__(run_vdirsyncer.ICloudCalDAVStorage)

    def test_writes_go_out_with_an_end(self):
        sent = []

        async def fake_put(storage, href, item, etag):
            sent.append(item.raw)
            return href, '"etag"'

        with mock.patch.object(self.base, "_put", fake_put):
            asyncio.run(self.storage._put("/e1.ics", self.Item(calendar("DTSTART:20270103T100000Z")), None))
        self.assertEqual(lines_named(sent[0], "DTEND"), ["DTEND:20270103T100000Z"])

    def test_reads_come_back_as_the_original(self):
        original = calendar("DTSTART:20270103T100000Z")

        async def fake_get_multi(storage, hrefs):
            yield "/e1.ics", self.Item(add_end(original)), '"etag"'

        async def read():
            return [x async for x in self.storage.get_multi(["/e1.ics"])]

        with mock.patch.object(self.base, "get_multi", fake_get_multi):
            ((_, item, _),) = asyncio.run(read())
        self.assertEqual(item.raw, original)

    def test_discovery_recognises_the_storage_as_caldav(self):
        # vdirsyncer's discovery picks storages that need a connection by class name.
        self.assertEqual(run_vdirsyncer.ICloudCalDAVStorage.__name__, "CalDAVStorage")

    def test_the_storage_type_is_registered_for_the_rendered_config(self):
        from vdirsyncer.cli.utils import storage_names
        run_vdirsyncer.register()
        self.assertIs(storage_names["icloud_caldav"], run_vdirsyncer.ICloudCalDAVStorage)


if __name__ == "__main__":
    unittest.main()
