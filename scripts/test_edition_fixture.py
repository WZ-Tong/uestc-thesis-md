"""Optional no-appendix fixture for tests that explicitly compare two editions."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


HERE = Path(__file__).resolve().parent
DEMO = HERE.parent / "assets/demo"


def dual_editions(data):
    data["editions"].update(json.loads((DEMO / "no_appendix.json").read_bytes()))
    return data


def enable_dual_editions(manifest):
    """Use only on a temporary test copy, never the installed starter."""
    if manifest.resolve().is_relative_to(HERE.parent):
        raise ValueError("expected a temporary manuscript outside the skill")
    data = dual_editions(json.loads(manifest.read_bytes()))
    manifest.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8", newline="\n")
    return data


class DemoEditionTests(unittest.TestCase):
    def test_special_edition_requires_explicit_setup(self):
        source = json.loads((DEMO.parent / "starter/manifest.json").read_bytes())
        self.assertEqual(source["editions"], {"full": {"include_appendices": True}})
        for optional in (False, True):
            with self.subTest(optional=optional), TemporaryDirectory() as temp:
                root = Path(temp).resolve() / "work"
                cmd = [sys.executable, "-B", "-X", "utf8"]
                subprocess.run([*cmd, DEMO / "prepare.py", root,
                                *(["--with-no-appendix"] if optional else [])], check=True)
                path = root / "manifest.json"
                manifest = json.loads(path.read_bytes())
                expected = ["full", "no_appendix"] if optional else ["full"]
                self.assertEqual(list(manifest["editions"]), expected)
                result = subprocess.run([*cmd, HERE / "export_editions.py", "--manifest", path, "--all-editions",
                                         "--assemble-only", "--stats-dir", "counts"], capture_output=True)
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf8"))
                self.assertEqual(list(json.loads(result.stdout)), expected)
                self.assertTrue((root / "draft.md").is_file())
                self.assertEqual((root / "draft_no_appendix.md").exists(), optional)
                self.assertEqual((root / "generated/no_appendix").exists(), optional)
                summary = json.loads((root / "counts/chapters.json").read_bytes())["summary"]
                self.assertEqual(list(summary), expected)
                self.assertIn("appendix", summary["full"])
                if optional:
                    self.assertNotIn("appendix", summary["no_appendix"])


if __name__ == "__main__":
    unittest.main()
