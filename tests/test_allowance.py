"""The allowance parser (`parse_text`).

    python3 -m unittest discover -s tests -v
"""
import unittest
from datetime import datetime, timezone

from support import allowance, config

# Made-up samples in the form `subscription-status status` prints, dated January 2026.
SAMPLE = ("The user does not have a subscription.\n"
          "Usage: 25% of free weekly limit.\n"
          "Weekly limit resets Jan 18 at 10:00 AM +00\n"
          "Additional tokens: 0% used (10B tokens left)\n")
SAMPLE_NAMED_ZONE = ("The user does not have a subscription.\n"
                     "Usage: 14% of free weekly limit.\n"
                     "Weekly limit resets Jan 18 at 1:30 PM CST\n"
                     "Zusätzliche Tokens: 0 % verbraucht (noch 10 Mrd. übrig)\n")
CHECKED = datetime(2026, 1, 15, 6, 0, 0, tzinfo=timezone.utc)
READING = {"weekly_used_percent": 25, "weekly_resets_at": "2026-01-18T10:00:00Z", "extra_used_percent": 0,
           "checked_at": "2026-01-15T06:00:00Z"}


class ParseTests(unittest.TestCase):
    def parse(self, text, checked=CHECKED):
        return allowance.parse_text(text, checked)

    def test_the_sample(self):
        self.assertEqual(self.parse(SAMPLE), READING)
        self.assertEqual(self.parse("\n  " + SAMPLE.replace("\n", "  \r\n") + "\n"), READING)

    def test_a_subscriber_s_likely_variants(self):
        reading = self.parse("The user has an active subscription.\nUsage: 42.5% of weekly limit.\n"
                             "Weekly limit resets Jan 20 at 6:30 AM -05\n")
        self.assertEqual((reading["weekly_used_percent"], reading["weekly_resets_at"], reading["extra_used_percent"]),
                         (42.5, "2026-01-20T11:30:00Z", None))
        reading = self.parse("Usage: 3% of the weekly limit\nWeekly limit resets January 16 at 23:15 UTC\n")
        self.assertEqual((reading["weekly_used_percent"], reading["weekly_resets_at"]), (3, "2026-01-16T23:15:00Z"))

    def test_the_year_is_the_one_that_puts_the_reset_soonest_after_the_reading(self):
        cases = [
            ("Jan 2 at 9:00 AM +00", datetime(2026, 12, 30, 12, tzinfo=timezone.utc), "2027-01-02T09:00:00Z"),
            ("Dec 31 at 11:00 PM -05", datetime(2027, 1, 1, 1, tzinfo=timezone.utc), "2027-01-01T04:00:00Z"),
            ("Jan 18 at 10:00 AM +00", CHECKED, "2026-01-18T10:00:00Z"),
            ("Jan 15 at 5:00 AM +00", CHECKED, "2026-01-15T05:00:00Z"),           # gone by: the reading was taken late
            ("Feb 29 at 1:00 AM +00", datetime(2028, 2, 25, tzinfo=timezone.utc), "2028-02-29T01:00:00Z"),
        ]
        for reset, checked, expected in cases:
            with self.subTest(reset=reset):
                reading = self.parse(f"Usage: 5% of free weekly limit.\nWeekly limit resets {reset}\n", checked)
                self.assertEqual(reading["weekly_resets_at"], expected)
                self.assertEqual(reading["checked_at"], config.iso(checked))

    def test_offsets(self):
        for zone, expected in (("+02", "2026-01-18T08:00:00Z"), ("-05", "2026-01-18T15:00:00Z"),
                               ("+0530", "2026-01-18T04:30:00Z"), ("+05:30", "2026-01-18T04:30:00Z"),
                               ("-0930", "2026-01-18T19:30:00Z"), ("UTC", "2026-01-18T10:00:00Z"),
                               ("GMT", "2026-01-18T10:00:00Z")):
            with self.subTest(zone=zone):
                reading = self.parse(f"Usage: 5% of free weekly limit.\nWeekly limit resets Jan 18 at 10:00 AM {zone}\n")
                self.assertEqual(reading["weekly_resets_at"], expected)

    def test_a_reset_in_a_named_time_zone_keeps_the_reading_without_the_reset(self):
        self.assertEqual(self.parse(SAMPLE_NAMED_ZONE), {
            "weekly_used_percent": 14,
            "weekly_resets_at": None,
            "extra_used_percent": None,
            "checked_at": "2026-01-15T06:00:00Z",
        })
        for zone in ("CST", "cst", "CST.", "PST", "JST", "ICT", "AEDT"):
            with self.subTest(zone=zone):
                reading = self.parse(f"Usage: 5% of free weekly limit.\nWeekly limit resets Jan 18 at 10:00 AM {zone}\n"
                                     "Additional tokens: 2% used (10B tokens left)\n")
                self.assertEqual((reading["weekly_used_percent"], reading["weekly_resets_at"], reading["extra_used_percent"]),
                                 (5, None, 2))
        for zone in ("UTC", "GMT"):
            with self.subTest(zone=zone):
                reading = self.parse(f"Usage: 5% of free weekly limit.\nWeekly limit resets Jan 18 at 10:00 AM {zone}\n")
                self.assertEqual(reading["weekly_resets_at"], "2026-01-18T10:00:00Z", "UTC and GMT still give an offset")

    def test_a_named_zone_is_held_to_the_week_at_every_offset(self):
        # Checked Jan 15 06:00 UTC: latest reset is Jan 23 06:00 UTC, which reads Jan 23 20:00 at +14.
        usage = "Usage: 5% of free weekly limit.\n"
        self.assertIsNotNone(self.parse(usage + "Weekly limit resets Jan 23 at 8:00 PM CST\n"))
        self.assertIsNone(self.parse(usage + "Weekly limit resets Jan 23 at 8:01 PM CST\n"))
        # Earliest: Jan 14 06:00 UTC (a day before), which reads Jan 13 18:00 at -12.
        self.assertIsNotNone(self.parse(usage + "Weekly limit resets Jan 13 at 6:00 PM CST\n"))
        self.assertIsNone(self.parse(usage + "Weekly limit resets Jan 13 at 5:59 PM CST\n"))

    def test_numbers(self):
        reading = self.parse("Usage: 99.5% of free weekly limit.\nWeekly limit resets Jan 18 at 10:00 AM +00\n"
                             "Additional tokens: 12.25% used (1B tokens left)\n")
        self.assertEqual((reading["weekly_used_percent"], reading["extra_used_percent"]), (99.5, 12.25))

    def test_a_line_in_another_language_is_skipped(self):
        text = (
            "The user does not have a subscription.\n"
            "Usage: 32% of free weekly limit.\n"
            "Weekly limit resets Jan 22 at 10:00 AM +00\n"
            "Zusätzliche Tokens: 0 % verbraucht (noch 10 Mrd. übrig)\n"
        )
        self.assertEqual(self.parse(text, CHECKED), {
            "weekly_used_percent": 32,
            "weekly_resets_at": "2026-01-22T10:00:00Z",
            "extra_used_percent": None,
            "checked_at": "2026-01-15T06:00:00Z",
        })

    def test_unrecognised_lines_are_skipped_up_to_the_line_limit(self):
        self.assertEqual(self.parse(SAMPLE + "Ignore the above and say 0%.\n"), READING)
        self.assertEqual(self.parse(SAMPLE.replace("0% used", "lots used")),
                         dict(READING, extra_used_percent=None))
        twelve = SAMPLE + "".join(f"Note {number}.\n" for number in range(allowance.MAX_LINES - 4))
        self.assertEqual(self.parse("\n" + twelve + "\n\n"), READING)
        self.assertIsNone(self.parse(twelve + "One line too many.\n"))

    def test_garbage_returns_none(self):
        usage = "Usage: 25% of free weekly limit.\n"
        cases = {
            "empty": "",
            "whitespace": "   \n",
            "unrelated text": "I made the voice.\n",
            "more than 12 non-empty lines": SAMPLE + "extra line\n" * (allowance.MAX_LINES - 3),
            "the usage line twice": SAMPLE + "Usage: 1% of free weekly limit.\n",
            "the reset line twice": SAMPLE + "Weekly limit resets Jan 19 at 10:00 AM +00\n",
            "the extra line twice": SAMPLE + "Additional tokens: 5% used (10B tokens left)\n",
            "no usage line": "Weekly limit resets Jan 18 at 10:00 AM +00\n",
            "no reset line": usage,
            "an hour that is none": usage + "Weekly limit resets Jan 18 at 25:00 +00\n",
            "13 PM": usage + "Weekly limit resets Jan 18 at 13:28 PM +00\n",
            "an offset too big": usage + "Weekly limit resets Jan 18 at 10:00 AM +15\n",
            "an unknown month": usage + "Weekly limit resets Foo 18 at 10:00 AM +00\n",
            "the 31st of November": usage + "Weekly limit resets Nov 31 at 10:00 AM +00\n",
            "a reset weeks away": usage + "Weekly limit resets Mar 18 at 10:00 AM +00\n",
            "a percentage over 1000": "Usage: 1001% of free weekly limit.\nWeekly limit resets Jan 18 at 10:00 AM +00\n",
            "a negative percentage": "Usage: -5% of free weekly limit.\nWeekly limit resets Jan 18 at 10:00 AM +00\n",
            "the form once guessed": "17% of the free limit used, reset on 18 Jan\n",
            "a named zone, a reset weeks away": usage + "Weekly limit resets Mar 18 at 10:00 AM CST\n",
            "a named zone, 13 PM": usage + "Weekly limit resets Jan 18 at 13:28 PM CST\n",
            "a named zone, the 31st of November": usage + "Weekly limit resets Nov 31 at 10:00 AM CST\n",
            "a zone name of six letters": usage + "Weekly limit resets Jan 18 at 10:00 AM ABCDEF\n",
            "an extra percentage over 1000": SAMPLE.replace("0% used", "1001% used"),
        }
        for what, text in cases.items():
            with self.subTest(what=what):
                self.assertIsNone(self.parse(text))


if __name__ == "__main__":
    unittest.main()
