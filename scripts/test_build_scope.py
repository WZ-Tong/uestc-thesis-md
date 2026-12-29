"""Exercise the source projection using isolated, public fixtures."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from build_scope import FRONT, HIDDEN, filter_config, filter_text, project, select
from private_export import Refusal, decode, encode


class BuildScopeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.m = self.root / "paper.json"
        self.c = self.root / "format.json"
        order = ["abstract_zh", "abstract_en", "toc", *FRONT]
        self.source = {"front": dict.fromkeys(order, {}), "config": self.c.name,
                       "editions": {"main": {"include_appendices": True},
                                    "another": {"include_appendices": True}}}
        self.cfg = {"sections": {"front_order": order}, "cover": {"discipline_en": "Study"}}
        self.m.write_bytes(encode(self.source))
        self.c.write_bytes(encode(self.cfg))

    def test_default_retains_toc_and_requested_edition_only(self):
        before = deepcopy(self.cfg)
        self.assertEqual(project(self.root, "main", self.cfg, self.m.name), list(HIDDEN))
        m, c = map(lambda p: decode(p.read_bytes()), (self.m, self.c))
        self.assertEqual(list(m["front"]), ["abstract_zh", "abstract_en", "toc"])
        self.assertEqual(list(m["front"]), c["sections"]["front_order"])
        self.assertFalse(m["editions"]["main"]["include_appendices"])
        self.assertEqual(list(m["editions"]), ["main"])
        self.assertEqual(self.cfg, before)
        self.assertEqual(c["cover"], before["cover"])

    def test_refuses_repository_and_inconsistent_front(self):
        (self.root / ".git").mkdir()
        with self.assertRaises(Refusal):
            project(self.root, "main", self.cfg, self.m.name)
        (self.root / ".git").rmdir()
        wrong = deepcopy(self.cfg)
        wrong["sections"]["front_order"].remove("abstract_en")
        with self.assertRaises(Refusal):
            project(self.root, "main", wrong, self.m.name)
        self.assertEqual(self.c.read_bytes(), encode(self.cfg))
        self.assertEqual(self.m.read_bytes(), encode(self.source))

    def test_select_hidden_entries_and_custom_labels_before_loading(self):
        self.cfg["sections"]["symbols"] = "工程符号"
        self.source["body"] = [{"kind":"chapter", "file":"keep.md"}, {"kind":"appendix"}]
        self.source["front"]["symbols"] = {"file":"../missing.md"}
        self.source["outline"] = {"front":[{"heading":h} for h in
                                            ("# 图 目 录", "# 工程符号", "## 子表", "# 目录", "# 摘要")]}
        before = deepcopy(self.source)
        data = select(self.source, "main", self.cfg)
        self.assertEqual(self.source, before)
        self.assertEqual(data["outline"]["front"], [{"heading":"# 目录"}, {"heading":"# 摘要"}])
        self.assertEqual(select(data, cfg=self.cfg), data)
        self.assertEqual(select({"body":self.source["body"]})["body"], data["body"])
        self.m.write_bytes(encode(self.source))
        project(self.root, "main", self.cfg, self.m.name)
        self.assertEqual(decode(self.m.read_bytes()), data)

    def test_filter_marker_preserves_source_ranges(self):
        text = ("标题\n保留<!-- appendix-only -->附录图<!-- /appendix-only -->句末。\n"
                "<!-- appendix-only -->\n![隐藏](bad.png)\n<!-- /appendix-only -->\n"
                "<!-- plan: 提示 -->\n## 1.1 标题\n")
        selected = filter_text(text)
        self.assertEqual(selected, "标题\n保留句末。\n\n\n\n<!-- plan: 提示 -->\n## 1.1 标题\n")
        self.assertEqual(selected, filter_text(selected))
        for markup in ("<!-- appendix-only -->", "<!-- /appendix-only -->",
                       "<!-- appendix-only --><!-- appendix-only --><!-- /appendix-only -->"):
            with self.assertRaises(ValueError):
                filter_text(markup)

    def test_visible_table_keys_not_name_prefixes(self):
        keys = ("表{无关}", "表{附录中的数据}", "表1-2", "表A-1")
        self.cfg["column_widths"] = dict.fromkeys(keys, [50, 100])
        self.cfg["structural_sections"] = [dict(chapter=1), dict(chapter=3)]
        visible = "**表{附录中的数据}　结果**\n**表1-2　第二项**"
        actual = filter_config(self.cfg, [("ch.md", visible)])
        self.assertEqual(list(actual["column_widths"]), list(keys[1:3]))
        self.assertEqual(actual["structural_sections"], self.cfg["structural_sections"])
        self.assertEqual(len(self.cfg["column_widths"]),4)
