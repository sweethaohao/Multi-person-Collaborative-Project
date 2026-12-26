import unittest
from dataclasses import replace

from assistant.contracts import Evidence, Lookup
from assistant.versions import select_current


class VersionTests(unittest.TestCase):
    def setUp(self):
        self.request = Lookup("CS101", "2026-fall", ("期末",), ("syllabus",))
        self.current = Evidence("syllabus", "CS101", "2026-fall", "v2", "sec3", "期末占40%。")

    def test_old_syllabus_cannot_mix_in(self):
        old = replace(self.current, term="2025-fall", quote="期末占60%。")
        draft = replace(self.current, version="v1", quote="期末占50%。")
        items = (old, draft, self.current, replace(self.current, course="CS102"))
        self.assertEqual(select_current(self.request, {"syllabus": "v2"}, items),
                         (self.current,))

    def test_missing_manifest_entry(self):
        self.assertEqual(select_current(self.request, {}, (self.current,)), ())

    def test_invalid_or_unrequested_evidence(self):
        items = tuple(replace(self.current, **change) for change in
                      ({"locator": " "}, {"quote": ""}, {"source": "slides"}))
        self.assertEqual(select_current(self.request, {"syllabus": "v2", "slides": "v2"}, items), ())

    def test_reference(self):
        self.assertEqual(self.current.ref, "CS101/2026-fall/syllabus/v2#sec3")
