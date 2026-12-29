"""Both professional title-page layouts, independent of private projects."""
import json
from pathlib import Path
import unittest

import project
import private_export as pe
import word_config as wc
import word_parts as wp


class DegreeTests(unittest.TestCase):
    def test_types_and_example(self):
        for mode in ("academic", "professional", "professional-field"):
            with self.subTest(mode=mode):
                files = project.starter(mode)
                raw = json.loads(files[Path("word_config.json")])
                cfg = wc.expand(raw, None)
                self.assertEqual(wc.split(cfg)["word_config.json"], raw)
                prof = mode != "academic"
                field = mode == "professional-field"
                self.assertEqual("degree_category_zh" in cfg["cover"], prof)
                self.assertEqual("discipline" in cfg["cover"], not prof)
                self.assertEqual("professional_field" in cfg["template"]["required_fields"], field)
                self.assertEqual(raw.get("include_professional_field"), field if prof else None)
                example = json.loads(files[pe.EXAMPLE])
                pe.validate_example(example, cfg["cover"])
                if prof:
                    self.assertIn("电子信息", example["cover"]["degree_category_zh"])
                tpl = cfg["template"]
                slots = {s["key"]: s["row"] for s in tpl["slots"] if s["page"] == 2}
                self.assertEqual(slots["date_submit"], 16 + int(field))
                self.assertEqual(slots["reviewers"], 19 + int(field))
                self.assertEqual(slots.get("professional_field"), 16 if field else None)
                self.assertIn(21 if prof else 20, tpl["skip_rows"]["2"])
                self.assertIn(tpl["cover_file"], tpl["sha256"])

    def test_explicit_field_choice_and_no_cross_use(self):
        for bad in (None, 1, "false"):
            with self.assertRaises(ValueError):
                wc.expand({"preset": wc.PROFESSIONAL, "include_professional_field": bad}, None)
        with self.assertRaises(ValueError):
            wc.expand({"preset": wc.PROFESSIONAL}, None)
        with self.assertRaises(ValueError):
            wc.expand({"preset": wc.PRESET, "include_professional_field": False}, None)

    def test_installed_covers(self):
        directory = wc.PRESET_DIR.parent / "templates"
        if not (directory / "uestc-professional-master-cover.docx").is_file():
            self.skipTest("Official professional cover not installed")
        for field in (False, True):
            cfg = wc.expand({"preset": wc.PROFESSIONAL, "include_professional_field": field}, None)
            example = pe.samples(cfg)
            cfg["cover"] = example["cover"]
            elements, _, _, info = wp.cover_parts(directory, cfg, example["title_zh"], example["title_en"])
            self.assertFalse(info["overflow"])
            pages = ["".join(t.text or "" for t in table.iter(wp.WQ+"t"))
                     for table in elements if table.tag == wp.WQ+"tbl"]
            self.assertIn("MASTER THESIS FOR PROFESSIONAL DEGREE", pages[0])
            self.assertIn("专业学位类别【示例】电子信息", pages[0])
            self.assertIn("专业学位类别【示例】电子信息", pages[1])
            self.assertEqual("专业学位领域" in pages[1], field)
            self.assertEqual("【示例】通信工程" in pages[1], field)
            self.assertIn(example["cover"]["date_submit"], pages[1])
            self.assertIn(example["cover"]["reviewers"], pages[1])
            self.assertIn(example["cover"]["degree_category_en"], pages[2])
            self.assertNotIn("根据实际情况", "".join(pages))
            self.assertNotIn("Microwave Technology", pages[2])


if __name__ == "__main__":
    unittest.main()
