"""Exercise the source projection using isolated, public fixtures."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from build_scope import FRONT, HIDDEN, project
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

    def test_default_retains_toc_and_other_editions(self):
        before = deepcopy(self.cfg)
        self.assertEqual(project(self.root, "main", self.cfg, self.m.name), list(HIDDEN))
        m, c = map(lambda p: decode(p.read_bytes()), (self.m, self.c))
        self.assertEqual(list(m["front"]), ["abstract_zh", "abstract_en", "toc"])
        self.assertEqual(list(m["front"]), c["sections"]["front_order"])
        self.assertFalse(m["editions"]["main"]["include_appendices"])
        self.assertTrue(m["editions"]["another"]["include_appendices"])
        self.assertEqual(self.cfg, before)
        self.assertEqual(c["cover"], before["cover"])

    def test_refuses_repository_and_inconsistent_front(self):
        (self.root / ".git").mkdir()
        with self.assertRaises(Refusal):
            project(self.root, "main", self.cfg, self.m.name)
        (self.root / ".git").rmdir()
        wrong = deepcopy(self.cfg)
        wrong["sections"]["front_order"].remove("symbols")
        with self.assertRaises(Refusal):
            project(self.root, "main", wrong, self.m.name)
        self.assertEqual(self.c.read_bytes(), encode(self.cfg))
        self.assertEqual(self.m.read_bytes(), encode(self.source))
