"""Synthetic and public fixtures. No personal files, Office or real thesis needed."""
from contextlib import redirect_stdout, redirect_stderr
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import word_config as wc


STARTER = wc.PRESET_DIR.parent / "starter/word_config.json"


def encoded(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()


class WordConfigTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / "word_config.json"
        self.raw = {"preset": wc.PRESET}
        self.cfg = wc.load(STARTER)

    def save(self, files):
        for name, obj in files.items():
            target = self.root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(encoded(obj))

    def test_starter_reconstructs_canonical_field_values_and_order(self):
        # Native heading lists leave SEQ identifiers only for caption counters.
        self.assertEqual(list(self.cfg["numbering"]), ["captions"])
        self.assertEqual(sha256(encoded(self.cfg)).hexdigest(),
                         "8f5d7431d710ce8de34ebc1491de107a8e6dd9815756f62a3f42bfa82e9f1ab7")
        self.assertEqual(wc.split(self.cfg), {"word_config.json": self.raw})
        self.assertEqual(wc.dependencies(self.raw), [])
        fields = ("student_id discipline discipline_en author author_en supervisor_name supervisor_title "
                  "supervisor_en college_zh college_en classification security udc date_submit date_defense "
                  "date_award chair reviewers").split()
        self.assertEqual(list(self.cfg["cover"]), fields)
        self.assertEqual(self.cfg["template"]["required_fields"], fields)
        for name in ("demo/format.json", "profile.example.json"):
            data = json.loads((wc.PRESET_DIR.parent / name).read_bytes())
            self.assertEqual(list(data["cover"]), fields)
            if name == "profile.example.json":
                self.assertEqual(list(data), ["title_zh", "title_en", "cover"])
                self.assertEqual(data["cover"]["discipline_en"], "【示例】Electronic Science and Technology")
        self.assertFalse(any(self.cfg["cover"].values()))
        self.cfg["paths"].clear()
        self.assertTrue(wc.load(STARTER)["paths"])

    def cover_tables(self):
        from xml.etree import ElementTree as ET
        from word_cover import W

        # Synthetic native tables exercise the actual writer without a Word template or renderer.
        tables = [ET.Element(W + "tbl") for _ in range(3)]
        values = {}
        for page, table in enumerate(tables, 1):
            for row in range(1, 21):
                tr = ET.SubElement(table, W + "tr")
                for cell in range(1, 5):
                    tc = ET.SubElement(tr, W + "tc")
                    width = "3000" if page == 3 and row in (4, 5) and cell == 2 else "14000"
                    ET.SubElement(ET.SubElement(tc, W + "tcPr"), W + "tcW", {W + "w": width})
                    for paragraph in (1, 2):
                        p = ET.SubElement(tc, W + "p")
                        ET.SubElement(p, W + "pPr")
                        values[page, row, cell, paragraph] = ET.SubElement(ET.SubElement(p, W + "r"), W + "t")
        values[1, 1, 1, 1].text = "电子科技大学"
        return tables, values

    def test_english_discipline_wraps_without_splitting_supervisor_names(self):
        from word_cover import fill_cover

        self.cfg["cover"].update(supervisor_name="欧阳明", supervisor_title="教授", supervisor_en="Prof. Ming Ouyang")
        for discipline, wraps in (("Electronic Science and Technology", True), ("Physics", False)):
            tables, values = self.cover_tables()
            self.cfg["cover"]["discipline_en"] = discipline
            info = fill_cover(tables, self.cfg, "测试题名", "Sample Title")
            first, second = values[3, 4, 2, 1].text, values[3, 5, 2, 1].text
            self.assertTrue(first)
            self.assertEqual(bool(second), wraps)
            self.assertEqual(first + second, discipline)
            if wraps:
                self.assertTrue(first.endswith(" "))
            self.assertFalse(info["overflow"])
            self.assertEqual(values[1, 11, 3, 1].text, "欧阳明　教授")
            self.assertEqual(values[2, 9, 2, 1].text, "欧阳明")
            self.assertEqual(values[2, 9, 3, 1].text, "教授")
            self.assertEqual(values[3, 8, 2, 1].text, "Prof. Ming Ouyang")

    def test_colleges_fill_the_two_template_cells_only(self):
        from word_cover import fill_cover

        tables, values = self.cover_tables()
        colleges = {"college_zh": "合成学院", "college_en": "Sample College"}
        tpl = self.cfg["template"]
        self.assertLessEqual(colleges.keys(), set(tpl["required_fields"]))
        self.assertEqual({s["key"]: (s["page"], s["row"], s["cell"], s["paragraph"])
                          for s in tpl["slots"] if s["key"] in colleges},
                         {"college_zh": (1, 12, 3, 1), "college_en": (3, 9, 2, 1)})
        self.cfg["cover"].update(colleges)
        fill_cover(tables, self.cfg, "测试题名", "Sample Title")
        self.assertEqual(values[1, 12, 3, 1].text, colleges["college_zh"])
        self.assertEqual(values[3, 9, 2, 1].text, colleges["college_en"])
        self.assertEqual(values[1, 1, 1, 1].text, "电子科技大学")

    def test_overrides_and_sidecars_restore_in_order(self):
        cfg = self.cfg
        cfg["paths"].update(template_dir="source/templates", docx="build/{title}.docx")
        cfg["image_max_mm"] = [150, 200]
        cfg["typography"]["paragraph_styles"]["TOC1"].update(left=840, hanging=840)
        cfg["column_widths"] = {f"表{{编号{i}}}": [45, 105] for i in range(116)}
        cfg["structural_sections"] = [dict(chapter=i, titles=["验证"], last=True) for i in range(1, 8)]
        cfg["figure_crops"] = "figures/crops.json"
        files = wc.split(cfg)
        raw = files["word_config.json"]
        self.assertEqual(raw["typography"], {"paragraph_styles": {"TOC1": {"left":840, "hanging":840}}})
        self.assertEqual(raw["paths"], {"template_dir":"source/templates", "docx":"build/{title}.docx"})
        self.assertEqual(wc.dependencies(raw), ["source/table-widths.json", "source/section-checks.json"])
        self.assertNotIn("cover", raw)
        self.assertNotIn("template", raw)
        calls = []
        def committed(name):
            calls.append(name)
            return encoded(files[name])
        self.assertEqual(encoded(wc.expand(raw, self.root, read_bytes=committed)), encoded(cfg))
        self.assertEqual(calls, wc.dependencies(raw))
        with self.assertRaises(ValueError):
            wc.expand(raw, self.root)
        files["figures/crops.json"] = {}
        self.save(files)
        self.assertEqual(encoded(wc.load(self.path)), encoded(cfg))
        self.assertEqual(wc.input_paths(self.path), {self.root / name for name in files})

    def test_chart_style_round_trip_with_and_without_preset(self):
        self.assertNotIn("chart_style", self.cfg)
        for value in ("auto", "print", "mono"):
            raw = dict(self.raw, chart_style=value)
            full = wc.expand(raw, self.root)
            self.assertEqual(full, dict(self.cfg, chart_style=value))
            self.assertEqual(wc.expand(full, self.root), full)
            self.assertEqual(wc.split(full), {"word_config.json": raw})
            self.assertNotEqual(wc.fingerprint(full), wc.fingerprint(self.cfg))
            self.save({"word_config.json": raw})
            self.assertEqual(wc.load(self.path), full)
        for value in ("", "gray", "AUTO", None, False, {}, []):
            for base in (self.raw, self.cfg):
                with self.subTest(value=value), self.assertRaises(ValueError):
                    wc.expand(dict(base, chart_style=value), self.root)
            with self.assertRaises(ValueError):
                wc.split(dict(self.cfg, chart_style=value))

    def test_template_renaming_preserves_hash_bindings(self):
        tpl = self.cfg["template"]
        tpl["cover_file"] = "学位论文封面.docx"
        a, b = tpl["sha256"].values()
        tpl["sha256"] = {tpl["cover_file"]:a, tpl["declaration_file"]:b}
        raw = wc.split(self.cfg)["word_config.json"]
        self.assertEqual(raw["template"]["sha256"], tpl["sha256"])
        self.assertEqual(wc.expand(raw, self.root), self.cfg)
        for bad in ("../cover.docx", "CON.docx", "bad/name.docx", "bad.docx:stream", tpl["declaration_file"]):
            with self.subTest(name=bad), self.assertRaises(ValueError):
                wc.expand(dict(self.raw, template={"cover_file":bad}), self.root)
        del raw["template"]["sha256"][tpl["declaration_file"]]
        with self.assertRaises(ValueError):
            wc.expand(raw, self.root)

    def test_private_values_never_serialized_into_a_project(self):
        self.cfg["cover"]["extra_field"] = ""
        files = wc.split(self.cfg)
        self.assertEqual(files["word_config.json"]["cover"], {"extra_field":""})
        self.cfg["cover"]["author"] = "SyntheticCanary"
        self.assertEqual(wc.expand(self.cfg, self.root), self.cfg)
        with self.assertRaises(ValueError):
            wc.split(self.cfg)
        with self.assertRaises(ValueError):
            wc.expand(dict(self.raw, cover={"author":"SyntheticCanary"}), self.root)

    def test_unsafe_inputs_and_unknown_keys_rejected_before_dependency_io(self):
        for change in (dict(preset="../other"), dict(unrecognized=True), dict(layout={"typo":0}),
                       dict(typography={"paragraph_styles":{"TOC1":{"typo":840}}}),
                       dict(figure_crops="../private.json"), dict(figure_crops="profile.json"),
                       dict(paths={"docx":"../outside.docx"}), dict(paths={"template_dir":"C:/outside"}),
                       dict(paths={"draft":".git/config"}), dict(structural_sections_file="wrong.json"),
                       dict(column_widths_file="source/../profile.json"), dict(column_widths={}),
                       dict(column_widths_file="source/section-checks.json"), dict(image_max_mm=[0,1])):
            with self.subTest(keys=change), self.assertRaises(ValueError):
                wc.expand(self.raw | change, self.root, read_bytes=lambda name: self.fail(name))

    def test_duplicate_keys_invalid_widths_and_rules_rejected(self):
        self.path.write_text('{"preset":"one","preset":"two"}', "utf8")
        with self.assertRaises(ValueError):
            wc.load(self.path)
        for key, data in (("column_widths", [b'{"a":[1],"a":[2]}', b'{"a":[false]}',
                                       b'{"a":[0]}', b'{"a":[1e400]}', b'{"a":[NaN]}', b'[]']),
                          ("structural_sections", [b'{}', b'[{}]', b'[{"chapter":2,"titles":"x"}]',
                                                   b'[{"chapter":1,"titles":["a"],"other":1}]'])):
            raw = self.raw | {key + "_file": wc.EXTERNAL[key]}
            for value in data:
                with self.subTest(key=key, data=value), self.assertRaises(ValueError):
                    wc.expand(raw, self.root, read_bytes=lambda _: value)

    def test_author_export_stage_can_read_expanded_config_only(self):
        stage = self.root / ".uestc/exports/.work-public-fixture"
        stage.mkdir(parents=True)
        config = stage / "word_config.json"
        self.cfg["paths"]["template_dir"] = str(self.root / "templates")
        config.write_bytes(encoded(self.cfg))
        self.assertEqual(wc.load(config), self.cfg)
        self.assertEqual(wc.input_paths(config), {config})
        with patch.object(Path, "read_bytes", side_effect=AssertionError):
            with self.assertRaises(ValueError):
                wc.load(stage / "profile.json")

    def test_reserved_paths_rejected_before_open(self):
        for name in ("PROFILE.json", "profile.example.json", ".uestc/other.json", ".git/config"):
            path = self.root / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(encoded(self.raw))
            with self.subTest(name=name), patch.object(Path, "read_bytes", side_effect=AssertionError):
                for fn in (wc.load, wc.input_paths):
                    with self.assertRaises(ValueError):
                        fn(path)

    def test_linked_sidecar_is_refused(self):
        name = "source/table-widths.json"
        self.save({"word_config.json": dict(self.raw, column_widths_file=name)})
        target = self.root / name
        target.parent.mkdir()
        original = self.root / "outside.json"
        original.write_bytes(b"{}")
        try:
            target.hardlink_to(original)
        except OSError:
            self.skipTest("Hard links unavailable")
        for fn in (wc.input_paths, wc.load):
            with self.assertRaises(ValueError):
                fn(self.path)

    def test_hash_scope(self):
        before = wc.preset_hash()
        self.assertRegex(before, r"^[a-f0-9]{64}$")
        for name in wc.PRESET_FILES:
            item = wc.PRESET_DIR / name
            (self.root / name).write_bytes(item.read_bytes())
        with patch.object(wc, "PRESET_DIR", self.root):
            self.assertEqual(wc.preset_hash(), before)
            path = self.root / "sections.json"
            path.write_bytes(path.read_bytes() + b"\n")
            self.assertNotEqual(wc.preset_hash(), before)
        self.assertEqual(wc.fingerprint(self.cfg), wc.fingerprint(dict(reversed(self.cfg.items()))))
        self.assertNotEqual(wc.fingerprint(self.cfg), wc.fingerprint(dict(self.cfg, toc_depth=2)))

    def test_cli_reports_paths_only(self):
        for obj in (dict(self.raw, even_header="SyntheticCanary"), self.cfg):
            self.path.write_bytes(encoded(obj))
            output = StringIO()
            with redirect_stdout(output):
                self.assertEqual(wc.main(["--config", str(self.path), "--paths"]), 0)
            self.assertEqual(json.loads(output.getvalue()), self.cfg["paths"])
        self.path.write_bytes(b'{"preset":"SyntheticCanary"}')
        output, errors = StringIO(), StringIO()
        with redirect_stdout(output), redirect_stderr(errors):
            self.assertEqual(wc.main(["--config", str(self.path), "--paths"]), 1)
        self.assertFalse(output.getvalue())
        self.assertNotIn("SyntheticCanary", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
