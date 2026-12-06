import unittest

from bookmend.casework import RESERVE_UM, LocalTension, load_bench
from bookmend.job import Job


class LocalTensionModelTests(unittest.TestCase):
    def setUp(self):
        catalog, surveys = load_bench()
        self.catalog = catalog
        self.surveys = surveys
        self.job = Job(surveys[0], catalog)
        # G06 guard blank spans 40–74 mm; G19 spans 67–103 mm; G32 spans 125–157 mm.

    def reserves_for(self, key):
        fit = self.job.preview()
        return [(band.start, band.end, band.reserve_um) for band in fit.bands if key in band.part_keys]

    def test_zone_only_changes_guards_that_step_inside(self):
        self.job.set_local_tension(65, "firm")
        fit = self.job.preview()
        # G06 (40–74) steps into 0–65: its in-zone band takes the firm 250 µm reserve.
        self.assertEqual(self.reserves_for("G06"), [(40, 65, 250), (65, 67, 200), (67, 74, 200)])
        # G19 stays entirely tail-side of the boundary and keeps the normal reserve.
        self.assertEqual(self.reserves_for("G19"), [(67, 74, 200), (74, 103, 200)])
        # The lining is never subject to the local head check.
        self.assertTrue(all(band.reserve_um in (200, 250) for band in fit.bands))

    def test_guard_ending_exactly_on_boundary_keeps_original_requirement(self):
        # Zone end 74: G06 ends at 74, so it only meets the boundary.
        self.job.set_local_tension(74, "firm")
        fit = self.job.preview()
        g06 = next(part for part in fit.parts if part.key == "G06")
        self.assertEqual(g06.problems, ())
        self.assertFalse(LocalTension(74, "firm").reaches(g06.start, g06.end))
        # The 250 µm reserve on 67–74 comes from G19 (67–103), which truly steps in.
        self.assertTrue(LocalTension(74, "firm").reaches(67, 103))

    def test_weak_paper_is_reported_separately_from_missing_room(self):
        # silk is only normal-rated yet its guard steps into the firm head zone.
        self.job.set_local_tension(65, "firm")
        self.job.change_guard("G06", 45, 69, 3, "silk", 5)
        weak_fit = self.job.preview()
        self.assertIn("G06", {key for key, _ in weak_fit.stock_failures})
        self.assertEqual(weak_fit.clearance_failures, ())
        self.assertFalse(weak_fit.ready)

        # strong is firm-rated: its own paper passes, but its 420 µm gauge leaves no room.
        other = Job(self.job.original, dict(self.catalog))
        other.set_local_tension(65, "firm")
        other.change_guard("G06", 45, 69, 3, "strong", 5)
        tight_fit = other.preview()
        self.assertEqual(tight_fit.stock_failures, ())
        self.assertTrue(any("No room left after stacking" in note for note in tight_fit.clearance_failures))
        self.assertFalse(tight_fit.ready)

    def test_guard_fully_inside_zone_takes_local_reserve(self):
        # Second survey: G03's blank (2–29 mm) lies wholly inside a 0–38 mm firm zone.
        job = Job(self.surveys[1], dict(self.catalog))
        job.set_local_tension(38, "firm")
        fit = job.preview()
        g03 = next(part for part in fit.parts if part.key == "G03")
        self.assertTrue(fit.local_tension.reaches(g03.start, g03.end))
        self.assertTrue(all(band.reserve_um == 250 for band in fit.bands if "G03" in band.part_keys))

    def test_clearing_zone_restores_bench_wide_requirement(self):
        self.job.set_local_tension(65, "firm")
        self.job.set_local_tension(None, None)
        self.assertIsNone(self.job.local_tension)
        self.assertEqual(self.reserves_for("G06"), [(40, 65, 200), (65, 67, 200), (67, 74, 200)])

    def test_invalid_zones_are_rejected(self):
        for end, tension in ((0, "firm"), (181, "firm"), (50, "normal"), (50, "easy")):
            with self.subTest(end=end, tension=tension):
                with self.assertRaises(ValueError):
                    self.job.set_local_tension(end, tension)

    def test_loosening_bench_tension_keeps_zone_while_strict(self):
        self.job.set_local_tension(65, "firm")
        self.job.configure("tissue", "easy", True)
        self.assertEqual(self.job.local_tension, LocalTension(65, "firm"))
        # A zone that is no longer stricter than the bench default is dropped.
        self.job.configure("tissue", "firm", True)
        self.assertIsNone(self.job.local_tension)

    def test_zone_is_part_of_fit_and_blocks_cut_sheet(self):
        from bookmend.worksheet import make_sheet

        self.job.set_local_tension(65, "firm")
        fit = self.job.preview()
        self.assertEqual(fit.local_tension, LocalTension(65, "firm"))
        self.assertTrue(fit.ready)
        self.assertIn("local firm tension to 65 mm", make_sheet(self.job))

        self.job.change_guard("G06", 45, 69, 3, "silk", 5)
        with self.assertRaisesRegex(ValueError, "Resolve the trial conflicts"):
            make_sheet(self.job)


if __name__ == "__main__":
    unittest.main()
