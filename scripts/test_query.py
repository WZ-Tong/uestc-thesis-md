"""In-memory queries against the public examples and disposable synthetic manuscripts."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

import assemble_md
import query

ASSETS = Path(__file__).resolve().parents[1] / "assets"
STARTER = ASSETS / "starter"


class QueryTests(unittest.TestCase):
    def test_entry_commands(self):
        for mode in query.MODES:
            args = [mode, "1.1"] if mode == "section" else [mode]
            with self.subTest(mode=mode), redirect_stdout(StringIO()) as output:
                self.assertEqual(query.main(["--root", str(STARTER), *args]), 0)
                self.assertTrue(json.loads(output.getvalue())["ok"])

    def test_quick_examples(self):
        import re
        import shlex
        entry = (ASSETS.parent / "references/query.md").read_text("utf8")
        prefix = re.search(r"`python -B -X utf8 scripts/query\.py ([^`]+)`", entry)[1]
        table = entry.split("## 查询速查表", 1)[1].split("\n## ", 1)[0]
        commands = [prefix + " " + args for line in table.splitlines() if line.startswith("|")
                    for args in re.findall(r"`([^`]+)`", line)]
        self.assertEqual({shlex.split(cmd)[2] for cmd in commands}, set(query.MODES))
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve() / "demo"
            subprocess.run([sys.executable, "-B", "-X", "utf8", ASSETS/"demo/prepare.py", root], check=True)
            for command in commands:
                with self.subTest(command=command), redirect_stdout(StringIO()) as output:
                    argv = [str(root) if arg == "<根>" else arg for arg in shlex.split(command)]
                    self.assertEqual(query.main(argv), 0)
                    self.assertTrue(json.loads(output.getvalue())["ok"])

    def test_scope_and_panels(self):
        rows = query.query(STARTER, "figures", ident="1-2")["items"]
        self.assertEqual(len(rows[0]["images"]), 2)
        self.assertEqual(rows[0]["reference_count"], 2)
        self.assertEqual([r["panel"] for r in rows[0]["references"]], ["a", "b"])
        brief = query.query(STARTER, "figures", brief=True)["items"][1]
        self.assertEqual(brief["statuses"], ["pending", "pending"])
        self.assertNotIn("references", brief)
        self.assertEqual(rows[0]["material"]["purpose"], "对照两种摆放方式")
        self.assertEqual(query.query(STARTER, "pending")["count"], 3)
        self.assertTrue(query.query(STARTER, "section", section="1.1")["items"][0]["plan"])
        self.assertTrue(all("plan" not in r for r in query.query(STARTER, "outline")["items"]))
        with self.assertRaises(ValueError):
            query.query(STARTER, "figures", ident="9-9")

    def test_live_numbers_public_only(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root/"chapters").mkdir()
            body = [dict(kind="chapter", file="chapters/b.md"), dict(kind="chapter", file="chapters/a.md"),
                    dict(kind="appendix", file="appendices/missing.md"),
                    dict(kind="thanks", file="private/never.md")]
            (root/"manifest.json").write_text(json.dumps(dict(body=body)), encoding="utf8")
            first = root/"chapters/b.md"
            first.write_text("# 第一章 样品\n<!-- plan: 图{甲} -->\n## 1.1 观察\n![图{甲}　方向](../figures/a.csv)\n", encoding="utf8")
            (root/"chapters/a.md").write_text(
                "# 第二章 结果\n<!-- appendix-only -->图{甲}<!-- /appendix-only -->\n"
                "见图{甲}。<!-- 图{甲} -->\n" + chr(96) + "图{甲}" + chr(96) + "\n"
                "~~~\n图{甲}\n~~~\n", encoding="utf8")
            before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            row = query.query(root, "figures", section="1.1")["items"][0]
            self.assertEqual(row["number"], "1-1")
            self.assertEqual(row["images"][0]["status"], "missing")
            self.assertEqual(row["references"], [dict(source="chapters/a.md", line=3, section="2")])
            self.assertEqual(query.query(root, "stats", depth=1)["count"], 2)
            self.assertEqual(before, {p: p.read_bytes() for p in root.rglob("*") if p.is_file()})
            first.write_text(first.read_text("utf8").replace("![图{甲}", "![图{乙}　位置]()\n![图{甲}"), encoding="utf8")
            self.assertEqual(query.query(root, "figures", ident="图{甲}")["items"][0]["number"], "1-2")
            with self.assertRaises(FileNotFoundError):
                query.query(root, "figures", complete=True)

    def test_demo_matches_assembly(self):
        with TemporaryDirectory() as folder:
            root = Path(folder).resolve() / "demo"
            subprocess.run([sys.executable, "-B", "-X", "utf8", ASSETS/"demo/prepare.py", root,
                            "--with-no-appendix"], check=True)
            for complete, edition in ((False, "no_appendix"), (True, "full")):
                with self.subTest(complete=complete), redirect_stdout(StringIO()) as output:
                    assemble_md.assemble(root/"manifest.json", None, False, edition=edition)
                    receipt = json.loads(output.getvalue())
                    mapping = {}
                    for mode in query.KINDS:
                        for row in query.query(root, mode, complete=complete)["items"]:
                            mapping[row["key"]] = row["number"]
                            if mode == "figures":
                                self.assertTrue(all(i["status"] == "present" for i in row["images"]))
                    self.assertEqual(mapping, receipt["label_numbers"])
                    counts = query.query(root, "stats", complete=complete, depth=1)["items"]
                    self.assertEqual(sum(r["total"]["prose_han"] for r in counts if r["kind"] == "chapter"),
                                     528 if complete else 512)
                    self.assertEqual(sum(r["total"]["citations"] for r in counts),
                                     query.query(root, "citations", complete=complete)["count"])


if __name__ == "__main__":
    unittest.main()
