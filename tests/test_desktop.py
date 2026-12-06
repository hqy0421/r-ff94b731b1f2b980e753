from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

from bookmend.desktop import BenchWindow


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        self.window = BenchWindow(self.root)
        self.root.update()

    def test_real_widget_flow_blocks_thick_guard_and_exports_corrected_blank(self):
        window = self.window
        self.assertTrue(self.root.winfo_ismapped())
        self.assertEqual(window.result.get(), "Trial fits · ready to cut")
        self.assertGreater(len(window.canvas.find_all()), 10)

        window.stock_picker.set("strong")
        window.guard_button.invoke()
        self.assertTrue(window.export_button.instate(["disabled"]))
        self.assertIn("accepted", window.parts.item("G06", "values")[-1])

        left, span = window._axis()
        window.canvas.event_generate("<Button-1>", x=round(left + span * 70 / 180), y=123)
        self.root.update()
        self.assertIn("67–74 mm", window.notice.get())
        self.assertIn("margin -270 µm", window.notice.get())

        window.stock_picker.set("kozo")
        window.guard_button.invoke()
        self.assertFalse(window.export_button.instate(["disabled"]))
        with TemporaryDirectory() as directory:
            filename = Path(directory) / "cut.svg"
            with patch("bookmend.desktop.filedialog.asksaveasfilename", return_value=str(filename)):
                window.export_button.invoke()
            root = ET.parse(filename).getroot()
            ns = {"s": "http://www.w3.org/2000/svg"}
            self.assertEqual(root.find("s:g[@id='G06']/s:rect", ns).attrib["height"], "34")

    def test_window_switches_samples_and_applies_trial_clearance(self):
        window = self.window
        window.sample_picker.current(1)
        window.sample_picker.event_generate("<<ComboboxSelected>>")
        self.root.update()
        self.assertEqual(window.loss_key.get(), "G03")
        self.assertEqual(window.fit.survey.height, 210)
        self.assertEqual(len(window.parts.get_children()), 5)

        window.trial_gap.set("240")
        window.reading_button.invoke()
        self.assertEqual(window.fit.survey.readings[0].before_um, 700)
        self.assertEqual(window.fit.survey.readings[0].trial_um, 240)
        self.assertIn("blocked", window.result.get())

    def test_local_head_tension_only_reaches_into_stepping_guard(self):
        window = self.window
        window.local_end.set("65")
        window.local_tension.set("firm")
        window.local_picker.event_generate("<<ComboboxSelected>>")
        window._apply_local()
        self.root.update()
        self.assertEqual(window.job.local_tension.end, 65)
        self.assertEqual(self.band_at(50).reserve_um, 250)
        # G19 stays outside the zone and the boundary band keeps the normal reserve.
        self.assertEqual(self.band_at(80).reserve_um, 200)
        self.assertIn("local firm to 65 mm", window.detail.get())
        self.assertTrue(window.export_button.instate(["!disabled"]))

        # Boundary-only guard stays on the original requirement when the zone ends at its tip.
        window._clear_local()
        window.local_end.set("74")
        window._apply_local()
        g06 = window.parts.item("G06", "values")[-1]
        self.assertIn("accepted", g06)
        self.assertNotIn("not strong enough", g06)

    def test_weak_paper_and_missing_room_are_named_separately_in_the_bench(self):
        window = self.window
        window.local_end.set("65")
        window.local_tension.set("firm")
        window._apply_local()

        window.stock_picker.set("silk")
        window.guard_button.invoke()
        self.assertIn("Paper too weak", window.notice.get())
        self.assertIn("G06", window.notice.get())
        self.assertTrue(window.export_button.instate(["disabled"]))

        window.stock_picker.set("strong")
        window.guard_button.invoke()
        self.assertIn("No room left after stacking", window.notice.get())
        self.assertIn("Paper too weak for the tension it meets: none", window.notice.get())
        self.assertTrue(window.export_button.instate(["disabled"]))

    def band_at(self, mm):
        return next(band for band in self.window.fit.bands if band.start <= mm < band.end)
