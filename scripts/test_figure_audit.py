"""Synthetic media signatures; no image decoder or real thesis inputs."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from figure_audit import audit
from private_export import Refusal, encode


class FigureAudit(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.folder = self.root / "figures"
        self.folder.mkdir()
        self.image = self.folder / "a.svg"
        self.image.write_bytes(b"draft")
        self.digest = sha256(b"draft").hexdigest()
        self.row = dict(file="figures/a.svg", sha256=self.digest, figure="sample")
        (self.folder / "index.json").write_bytes(encode({"sample": {}}))
        self.save()

    def save(self):
        (self.folder / "sources.json").write_bytes(encode(dict(records=[self.row])))

    def test_sibling_master(self):
        self.assertEqual(audit(self.root)["masters"], 0)
        self.row["editable"] = dict(file="figures/a.drawio", sha256=self.digest)
        self.save()
        self.assertFalse(audit(self.root)["ok"])
        (self.folder / "a.drawio").write_bytes(b"draft")
        self.assertEqual(audit(self.root)["masters_matched"], 1)
        self.image.write_bytes(b"changed")
        self.assertFalse(audit(self.root)["ok"])

    def test_crop_and_path(self):
        (self.folder / "crops.json").write_bytes(encode({"figures/a.svg": {"sha256":"0"*64}}))
        self.assertEqual(audit(self.root)["issues"][0]["code"], "crop_mismatch")
        self.row["file"] = "figures/../a.svg"
        self.save()
        with self.assertRaises(Refusal):
            audit(self.root)


if __name__ == "__main__":
    unittest.main()
