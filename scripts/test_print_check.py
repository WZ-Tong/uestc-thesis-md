"""Synthetic print-risk fixtures, without rendering Word or SVG."""
from argparse import Namespace
from hashlib import sha256
from importlib.util import find_spec
import json
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
import zlib

import print_check as pc


def sample_png():
    def chunk(tag, raw):
        return struct.pack(">I", len(raw)) + tag + raw + struct.pack(">I", zlib.crc32(tag+raw))

    def pixel(x, y):
        if x < 20 or x >= 80 or y < 10 or y >= 90:
            return bytes([255]*3)
        if x == 39:
            return bytes(3)
        return bytes([255, 0, 0] if x < 50 else [0, 128, 0])

    rows = b"".join(b"\x00" + b"".join(pixel(x, y) for x in range(100)) for y in range(100))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 100, 100, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))


class PrintCheckTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name).resolve()
        self.report = self.folder / "word_audit.json"
        self.args = Namespace(figures=self.folder, audit=self.report, min_dpi=300, min_line_pt=.3,
                              max_blank=.12, min_gray_gap=25, json=True)

    def example(self, data, fmt):
        (self.folder / ("a." + fmt)).write_bytes(data)
        self.row = dict(item="1-1a", file="figures/a." + fmt, format=fmt, width_mm=25.4,
                        height_mm=25.4, sha256=sha256(data).hexdigest())
        self.art = dict(embedded=1, images=[self.row])
        self.data = dict(ok=True, title_counts=dict(chapters=1), artwork=self.art)

    def run_check(self):
        self.report.write_bytes(json.dumps(self.data).encode())
        return pc.check(self.args)

    def test_chart_source_is_not_a_raster(self):
        self.example(b"name,x\na,1\n", "csv")
        self.assertFalse(self.run_check()["ok"])
        self.row["native_chart"] = True
        report = self.run_check()
        self.assertTrue(report["ok"])
        self.assertEqual(report["items"][0]["group"], "chart")
        self.assertEqual(report["colors"], {})
        self.assertIn("内嵌图表", pc.describe(report))
        self.row["color_warnings"] = [dict(first=1, second=2, gap=7)]
        flagged = self.run_check()
        self.assertEqual(flagged["priority"], 1)
        self.assertIn("1与2差7", pc.describe(flagged))
        self.assertTrue(flagged["ok"])
        self.row["sha256"] = "0"*64
        self.assertFalse(self.run_check()["ok"])

    def test_vector_and_checkpoint(self):
        self.example(b"""<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"
          viewBox="0 0 100 100"><rect width="100%" height="100%" fill="#ffffff"/>
          <rect x="20" y="20" width="30" height="50" fill="#ff0000"/>
          <rect x="50" y="20" width="30" height="50" fill="#008000"/>
          <line x1="30" x2="70" y1="30" y2="70" stroke="#111111" stroke-width=".15"/>
          </svg>""", "svg")
        audit = self.run_check()
        self.assertTrue(audit["ok"])
        self.assertEqual(audit["colors"], {"color": 1})
        self.assertEqual(set(audit["flags"]), {"fine_lines", "margin", "low_gray_contrast"})
        self.assertIsNone(audit["items"][0]["dpi"])
        self.assertEqual(audit["priority"], 1)
        self.assertEqual(audit["multiple"], 1)
        self.assertEqual(audit["items"][0]["gray_examples"][0]["position_pct"], [50., 45.])
        text = pc.describe(audit, markdown=True)
        for term in ("图位索引", "[1-1a](#fig-1)", 'id="fig-1"', "#FF0000", "#008000", "figures/a.svg"):
            self.assertIn(term, text)
        for schema in ("thesis-checkpoint/1", "thesis-preview/1"):
            with self.subTest(schema=schema):
                self.data = dict(schema=schema, mode="word", artwork=dict(self.art, chapters=1))
                self.assertEqual(self.run_check(), audit)
                self.data["mode"] = "markdown"
                with self.assertRaises(pc.Refusal):
                    self.run_check()
                self.data["mode"] = "word"
        self.args.min_line_pt = .01
        self.assertNotIn("fine_lines", self.run_check()["flags"])

    @unittest.skipUnless(find_spec("PIL") and find_spec("numpy"), "requires Pillow and NumPy")
    def test_png_crop_dpi_and_thin_line(self):
        self.example(sample_png(), "png")
        self.row["crop"] = dict(l=10000, r=10000, t=0, b=0)
        self.args.min_line_pt = 1
        row = self.run_check()["items"][0]
        self.assertEqual(row["dpi"], 80)
        sample = row["gray_examples"][0]
        self.assertEqual([p[0] for p in sample["pixels"]], [49, 50])
        self.assertEqual(sample["colors"], ["#FF0000", "#008000"])
        self.assertEqual(row["file"], "figures/a.png")
        self.assertEqual(row["margins"]["l"], .125)
        self.assertEqual(set(row["issues"]), {"fine_lines", "low_dpi", "margin", "low_gray_contrast"})
        self.row["crop"]["r"] = 95000
        self.assertFalse(self.run_check()["ok"])

    def test_missing_chapters_or_art(self):
        self.example(b"sample", "png")
        self.data["title_counts"]["chapters"] = 0
        with self.assertRaises(pc.Refusal):
            self.run_check()
        self.data["title_counts"]["chapters"] = 1
        self.art.update(embedded=0, images=[])
        with self.assertRaises(pc.Refusal):
            self.run_check()

    def test_checksum_and_source_confinement(self):
        self.example(b"sample", "svg")
        self.row["sha256"] = "0"*64
        self.assertEqual(self.run_check()["items"][0]["error"], "fingerprint_mismatch")
        for bad in ("figures/../other.svg", "figures/no-such-file.png", "/other.svg", "a.txt"):
            self.row["file"] = bad
            self.assertFalse(self.run_check()["ok"])

    def test_priority_and_output_formats(self):
        self.example(b"""<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"
          viewBox="0 0 100 100"><line x1="0" y1="0" x2="100" y2="100"
          stroke="#111111" stroke-width=".15"/></svg>""", "svg")
        self.art["images"].append(dict(self.row, item="1-2", width_mm=254))
        self.art["embedded"] = 2
        result = self.run_check()
        self.assertEqual(result["fine_only"], 2)
        self.assertEqual(result["priority"], 0)
        cli_args = ["--audit", str(self.report), "--figures", str(self.folder)]
        outputs = []
        for flags in (["--json"], ["--format", "json"], ["--format", "md"], ["--format", "text"], []):
            out = StringIO()
            with redirect_stdout(out):
                self.assertEqual(pc.main(cli_args + flags), 0)
            outputs.append(out.getvalue())
        self.assertEqual(outputs[0], outputs[1])
        self.assertEqual(outputs[-1], outputs[-2])
        self.assertIn("仅细线提示，建议抽查", outputs[2])
        self.assertNotIn("图位索引", outputs[-1])
        self.assertIn("figures/a.svg", outputs[-1])

    def test_single_color(self):
        self.example(b"""<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"
          viewBox="0 0 100 100"><rect width="100%" height="100%" fill="#ffffff"/></svg>""", "svg")
        row = self.run_check()
        self.assertEqual(row["colors"], {"near_mono": 1})
        self.assertIn("uniform", row["flags"])
        self.assertIn("1-1a", pc.describe(row))


if __name__ == "__main__":
    unittest.main()
