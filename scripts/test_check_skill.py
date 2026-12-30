"""Check synthetic distributions and the shipped README. No Word, network, or real profile."""
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import word_config as wc
from pathlib import Path
import re
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zlib

import check_skill


def png(width=1):
    def block(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    return (b"\x89PNG\r\n\x1a\n"
            + block(b"IHDR", struct.pack(">II5B", width, 1, 8, 0, 0, 0, 0))
            + block(b"IDAT", zlib.compress(b"\0\xff")) + block(b"IEND", b""))


class ReadmeLayoutTest(unittest.TestCase):
    def test_entry_routes_agents_to_workflows(self):
        root = Path(__file__).resolve().parents[1]
        entry = (root / "SKILL.md").read_text("utf-8-sig")
        links = {dest.partition("#")[0] for _, dest, _ in check_skill.markdown(entry)[1]}
        for name in ("agent-start", "agent-writing", "agent-delivery", "word-config",
                     "overview", "migration", "private", "evidence", "iterations"):
            self.assertIn(f"references/{name}.md", links)
        for guide, markers in {
            "agent-start": ("word_config.json", "HANDOFF.md", "status.py", "24小时"),
            "agent-writing": ("review.py", "check_project.py", "待绘"),
            "agent-delivery": ("hidden_sections", "--preview", "不估页"),
            "query": ("query.py --root", "figures --brief", "--complete"),
        }.items():
            text = (root / f"references/{guide}.md").read_text("utf8")
            for marker in markers:
                self.assertIn(marker, text)

    def test_gallery_and_collapsed_guides(self):
        """Check the distributed homepage without a renderer or a fixed gallery size."""
        root = Path(__file__).resolve().parents[1]
        source = (root / "README.md").read_text("utf-8-sig")
        intro = source.split("## 操作说明", 1)[0]
        self.assertIn("Skill", intro.splitlines()[0])
        for keyword in ("UESTC", "学硕", "专硕", "Markdown", "Word", "assets/templates/README.md"):
            self.assertIn(keyword, intro)
        lines = ["", *source.splitlines(), ""]
        groups = {}
        owner = None
        # A blank line after the summary ends GFM's raw HTML block before Markdown resumes.
        for i, line in enumerate(lines):
            if re.search(r"</?details\b", line, re.I):
                if line == "</details>":
                    self.assertIsNotNone(owner, i)
                    groups[owner] = (start, i)
                    owner = None
                    continue
                self.assertEqual(line, "<details>", i)  # No open attribute, even open="false".
                self.assertIsNone(owner, i)
                summary = re.fullmatch(r"<summary>(.+)</summary>", lines[i + 1])
                self.assertIsNotNone(summary, i)
                owner = re.sub(r"</?strong>", "", summary[1]).split(" · ")[0]
                self.assertNotIn(owner, groups)
                self.assertEqual(lines[i + 2], "")
                start = i + 2
        self.assertIsNone(owner)
        self.assertTrue({"写作与导出", "更多对话示例", "统一查看器", "写作概览", "分版与统计", "检查记录"} <= groups.keys())
        start, end = groups["更多对话示例"]
        intro = "\n".join(lines[:start]).split("## 操作说明\n", 1)[1]
        prompts = [row for row in intro.splitlines() if row.startswith("$uestc-thesis-md")]
        self.assertEqual(prompts[:3], ["$uestc-thesis-md", "$uestc-thesis-md status", "$uestc-thesis-md build"])
        self.assertIn("按第二章", prompts[3])
        self.assertIn("$uestc-thesis-md ", "\n".join(lines[start:end]))
        self.assertLess(end, next(i for i, line in enumerate(lines) if "[使用入口" in line))
        start, end = groups["统一查看器"]
        self.assertIn("build/index.html", "\n".join(lines[start:end]))

        auxiliary = {"outline.png": "写作概览", "directory.png": "写作概览", "captions.png": "写作概览",
                     "chapter-stats.png": "分版与统计", "body-stats.png": "检查记录", "word-audit.png": "检查记录"}
        shots = {p.name for p in (root / check_skill.GALLERY).glob("*.png")}
        self.assertTrue(auxiliary.keys() < shots)
        seen = []
        for i, target, image in check_skill.markdown(source)[1]:
            if not image or not target.startswith(check_skill.GALLERY):
                continue
            name = Path(target).name
            seen.append(name)
            with self.subTest(screenshot=name, line=i):
                # A single linked image in its own paragraph, never a table cell.
                path = re.escape(target)
                self.assertRegex(lines[i], rf"^\[!\[[^\]]+\]\({path}\)\]\({path}\)$")
                self.assertEqual((lines[i-1], lines[i+1]), ("", ""))
                group = next((key for key, (a, b) in groups.items() if a < i < b), None)
                self.assertEqual(group, auxiliary.get(name))
        self.assertCountEqual(seen, shots)


class SkillTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.shot = "assets/screenshots/shot.png"
        self.home = f"# 首页\n[![图]({self.shot})]({self.shot})\n[入口](SKILL.md#标题)\n"
        self.write("README.md", self.home)
        self.write("SKILL.md", "## 标题\n[返回](README.md#首页)\n")
        self.write(self.shot, png())

    def write(self, name, data):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))

    def errors(self):
        return [(e["file"], e["line"], e["code"]) for e in check_skill.check(self.root)["errors"]]

    def test_only_pinned_originals_are_allowed(self):
        import hashlib
        names = sorted(check_skill.ORIGINALS)
        pins = {name: hashlib.sha256(name.encode()).hexdigest() for name in names}
        for name in names:
            self.write("assets/templates/" + name, name.encode())
        self.write("assets/templates/metadata.json", json.dumps({"files": [{"name": n} for n in names]}))
        self.write("assets/word/template.json", json.dumps({"template": {
            "sha256": {n: pins[n] for n in (names[0], names[2])}}}))
        self.write("assets/word/professional.json", json.dumps({"professional": {
            "cover_file": names[1], "sha256": pins[names[1]]}}))
        self.assertFalse([x for x in self.errors() if x[-1].startswith("template-")])
        path = "assets/templates/" + names[0]
        self.write(path, "modified")
        self.assertIn((path, 1, "template-original"), self.errors())
        (self.root / path).unlink()
        self.assertIn((path, 1, "template-original"), self.errors())
        self.write("assets/templates/other.docx", b"private")
        self.assertIn(("assets/templates/*.docx", 1, "private-file"), self.errors())

    def test_compact_entry_contract(self):
        text = (Path(__file__).resolve().parents[1] / "SKILL.md").read_text("utf8")
        self.write("SKILL.md", text)
        for missing, code in (("hidden_sections", "delivery-entry"), ("`query.py`", "entry-route"), ("references/query.md", "entry-route"),
                              ("必读", "entry-required"), ("#写稿遇到缺图缺数据或缺文献", "placeholder-entry")):
            self.write("SKILL.md", text.replace(missing, ""))
            self.assertIn(("SKILL.md", 1, code), self.errors())
        self.write("SKILL.md", text)
        self.assertIn(("SKILL.md", 1, "entry-script"), self.errors())
        for long_text in ("x" * 1601, "\n" * 41):
            self.write("SKILL.md", long_text)
            self.assertIn(("SKILL.md", 1, "entry-size"), self.errors())

    def test_commands_are_checked_in_their_guides(self):
        for guide, token, code in (("query", "`citations`", "query-guide"),
                                   ("overview", "--build", "overview-guide")):
            name = f"references/{guide}.md"
            text = (Path(__file__).resolve().parents[1] / name).read_text("utf8")
            self.write(name, text.replace(token, ""))
            self.assertIn((name, 1, code), self.errors())
            self.write(name, text)
            self.assertNotIn((name, 1, code), self.errors())

    def test_placeholder_examples_belong_in_writing_guide(self):
        self.write("scripts/check_project.py", "")
        name = "references/agent-writing.md"
        parts = ["![图{位置}　位置]()\n<!-- 待绘：标出位置。 -->", "> 【待补】依据",
                 "library.md", "scripts/check_project.py --manifest draft.json"]
        for missing in parts:
            self.write(name, "\n".join(x for x in parts if x != missing))
            self.assertIn((name, 1, "placeholder-guide"), self.errors())
        self.write(name, "\n".join(parts))
        self.assertEqual(self.errors(), [])

    def test_read_only_json(self):
        def snapshot():
            return {path: path.read_bytes() for path in self.root.rglob("*") if path.is_file()}

        before = snapshot()
        with patch.object(check_skill, "ROOT", self.root), redirect_stdout(StringIO()) as out:
            self.assertEqual(check_skill.main(["--json"]), 0)
        report = json.loads(out.getvalue())
        self.assertTrue(report["ok"])
        self.assertEqual(report["stats"], dict(documents=2, local_links=4, anchors=2,
                                               screenshots=1, embedded=1))
        self.assertEqual(before, snapshot())

    def test_distribution_requires_marked_nonempty_profile_examples(self):
        name = "assets/profile.example.json"
        self.write("assets/word/template.json", json.dumps({"template": {
            "cover_fields": {"author": True, "discipline_en": True}}}))
        expected = [(name, 1, "profile-example")]
        self.assertEqual(self.errors(), expected)
        fields = dict(author="【示例】虚构作者", discipline_en="【示例】Sample Science")
        valid = dict(title_zh="【示例】虚构题名", title_en="【示例】Sample", cover=fields)
        self.write(name, json.dumps(valid))
        self.assertEqual(self.errors(), [])
        self.write("assets/word/template.json", json.dumps({"template": {
            "cover_fields": {"author": True, "discipline_en": False}}}))
        self.assertEqual(self.errors(), expected)
        self.write("assets/word/template.json", json.dumps({"template": {
            "cover_fields": {"author": True, "discipline_en": True}}}))
        for bad in (dict(valid, title_zh=""), dict(valid, title_en="【示例】 "),
                    dict(valid, cover=dict(reversed(fields.items()))),
                    dict(valid, cover=dict(fields, author="SyntheticPrivate")),
                    dict(valid, cover=dict(author=fields["author"])),
                    dict(valid, cover=dict(fields, extra="【示例】extra"))):
            self.write(name, json.dumps(bad))
            self.assertEqual(self.errors(), expected)
            self.assertNotIn("SyntheticPrivate", str(check_skill.check(self.root)))

    def test_missing_preset_files(self):
        self.write("assets/starter/word_config.json", json.dumps({"preset": wc.PRESET}))
        self.assertEqual(self.errors(), [("assets/word/"+name, 1, "preset") for name in wc.PRESET_FILES])

    def test_headings_relative_links_code_and_comments(self):
        self.write("references/topic guide.md",
                   "## 1.1 标题\n## 1.1 标题\n<a id='explicit'></a>\n"
                   "[一级](../SKILL.md#标题)\n[目录](./)\n"
                   "[二级](#11-标题-1)\n[指定](#explicit)\n"
                   "~~~\n[坏](bad)\n~~~\n`[坏](bad)`\n"
                   "<!-- [坏](bad) -->\n[网页](https://example.invalid/)\n")
        self.write("README.md", self.home + "[指南](references/topic%20guide.md#11-%E6%A0%87%E9%A2%98)\n")
        self.assertEqual(self.errors(), [])

    def test_broken_targets_and_locations(self):
        self.write("SKILL.md", "## 标题\n~~~\n[忽略](bad)\n~~~\n"
                   "[错](readme.md)\n[错](#不存在)\n[引用]: missing.md\n"
                   "<img src='x.png'>\n")
        self.assertEqual(self.errors(), [("SKILL.md", line, code) for line, code in
                                         [(5, "missing-link"), (6, "anchor"),
                                          (7, "missing-link"), (8, "missing-link")]])

    def test_links_cannot_leave_package(self):
        for target in ("../outside", "%2e%2e/f", "file:///tmp/demo", "/outside", r"..\x", "X:/demo"):
            with self.subTest(target=target):
                self.write("README.md", self.home + f"[外部]({target})\n")
                self.assertEqual(self.errors(), [("README.md", 4, "unsafe-link")])

    def test_download_does_not_count_as_image(self):
        self.write("README.md", f"[下载]({self.shot})\n# 首页\n")
        self.assertEqual(self.errors(), [(self.shot, 1, "unlisted")])

    def test_invalid_png_and_missing_image(self):
        for data in (b"bad", png(0), png()[:-2], png()[:-1]+b"x"):
            self.write(self.shot, data)
            self.assertEqual(self.errors(), [(self.shot, 1, "png")])
        self.write("README.md", self.home + "![缺图](missing.png)\n")
        self.assertIn(("README.md", 4, "missing-link"), self.errors())

    def test_private_file_and_arbitrary_link_target_never_opened(self):
        self.write("assets/profile.json", b"\xff")
        self.write("outside/private.md", b"\xff")
        self.write("README.md", self.home + "[未知](outside/private.md)\n")
        self.write("assets/forbidden.docx", b"\xff")
        read = Path.read_text

        def guarded(path, **kwargs):
            self.assertIn(path.name, {"SKILL.md", "README.md"})
            return read(path, **kwargs)

        with patch.object(Path, "read_text", guarded):
            self.assertEqual([x[2] for x in self.errors()], ["private-file", "private-file", "missing-link"])

    def test_python_risk_detection_without_execution(self):
        paths = ["assets/demo/prepare.py", "scripts/tool.py"]
        for name in paths:
            self.write(name, "raise RuntimeError\npassword = '" + "x" * 12 + "'\n")
        self.assertEqual(self.errors(), [(path, 2, "private-text") for path in paths])

    def test_redacted_output_and_exit_codes(self):
        private = "sensitive-synthetic"
        self.write("SKILL.md", "## 标题\n/home/" + private + "/temp\napi_key=" + private)
        self.write("assets/starter/word_config.json", json.dumps({"cover": {"author": private}}))
        with patch.object(check_skill, "ROOT", self.root):
            for args in ([], ["--json"]):
                with redirect_stdout(StringIO()) as out:
                    self.assertEqual(check_skill.main(args), 1)
                self.assertNotIn(private, out.getvalue())
                self.assertNotIn(str(self.root), out.getvalue())
                if args:
                    self.assertEqual([e["code"] for e in json.loads(out.getvalue())["errors"]],
                                     ["private-text", "private-text", "cover"])
                else:
                    self.assertIn("SKILL.md:2 [private-text]", out.getvalue())
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as invalid:
            check_skill.main(["--manifest", "unused"])
        self.assertEqual(invalid.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
