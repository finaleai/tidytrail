import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import extract


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "input"
        self.root.mkdir()
        self.output = self.root / extract.DEFAULT_OUTPUT
        self.types = extract.filters(["PDF", "Images"])

    def put(self, name, content=b"sample"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def scan(self, recursive=True):
        return extract.scan(self.root, self.output, self.types, recursive)

    def copy(self, plan):
        self.assertFalse(plan.errors)
        for item in plan.pending:
            extract.copy_one(plan, item)

    def test_selection(self):
        self.put("a.txt")
        self.put("a.docx")
        self.put("a.pdf")
        self.put("nested/b.HEIC")
        self.put("nested/b.pdf")
        self.put("nested/.quiet.png")
        self.put(".secret/b.png")
        self.put("~$file.pdf")
        self.assertEqual(len(self.scan(False).pending), 1)
        self.assertEqual(len(self.scan().pending), 3)
        self.assertFalse(self.output.exists())
        self.types = extract.filters(["Documents"])
        self.assertEqual({e.source.name for e in self.scan().pending}, {"a.docx", "a.txt"})

    def test_custom_selection(self):
        self.output = self.base / "outside"
        self.types = extract.filters([], "dwg, .psd，.CSV")
        original = self.put("设计/原稿.PSD")
        self.put("a.pdf")
        self.copy(self.scan())
        self.assertEqual((self.output / "Custom" / "原稿.PSD").read_bytes(), original.read_bytes())
        self.assertFalse((self.output / "PDF").exists())
        with self.assertRaises(ValueError):
            extract.filters([])
        with self.assertRaises(ValueError):
            extract.filters([], "../files")

    def test_different_contents_and_same_name(self):
        self.put("dir1/图.jpg", b"file 1")
        self.put("dir2/图.jpg", b"file 2")
        self.put("dir3/图.jpg", b"file 2")
        self.copy(self.scan())
        folder = self.output / "Images"
        self.assertEqual((folder / "图.jpg").read_bytes(), b"file 1")
        self.assertEqual((folder / "图 (2).jpg").read_bytes(), b"file 2")
        self.assertEqual((folder / "图 (3).jpg").read_bytes(), b"file 2")
        repeated = self.scan()
        self.assertEqual(len(repeated.entries), 3)
        self.assertFalse(repeated.pending)

    def test_output_and_repeated_scan(self):
        self.output = self.root / "out"
        self.put("out/PDF/report.pdf", b"old")
        self.put("report.pdf", b"new")
        self.copy(self.scan())
        self.assertEqual((self.output / "PDF/report.pdf").read_bytes(), b"old")
        self.assertEqual((self.output / "PDF/report (2).pdf").read_bytes(), b"new")
        self.assertFalse(self.scan().pending)

    def test_exclusive_copy_after_preview(self):
        self.put("a.pdf")
        plan = self.scan()
        item = plan.pending[0]
        item.target.parent.mkdir(parents=True)
        item.target.write_bytes(b"late")
        with self.assertRaises(FileExistsError):
            extract.copy_one(plan, item)
        self.assertEqual(item.target.read_bytes(), b"late")

    def test_modified_after_preview(self):
        self.put("file.pdf")
        plan = self.scan()
        self.put("file.pdf", b"different")
        with self.assertRaises(ValueError):
            extract.copy_one(plan, plan.pending[0])
        self.assertFalse(self.output.exists())

    def test_interrupted_write_leaves_no_partial_file(self):
        original = self.put("file.pdf")
        plan = self.scan()
        with patch("extract.shutil.copyfileobj", side_effect=OSError("disk full")):
            result = extract.transfer(plan, plan.pending, {})
        self.assertIn("disk full", result[0][1])
        self.assertFalse(list((self.output / "PDF").iterdir()))
        self.assertEqual(original.read_bytes(), b"sample")

    def test_reject_source_as_output(self):
        self.output = self.root
        with self.assertRaises(ValueError):
            self.scan()

    def test_automatic_waits_for_stability(self):
        self.put("a.pdf")
        old = self.scan()
        self.put("a.pdf", b"changed")
        self.put("new.pdf")
        current = self.scan()
        self.assertFalse(extract.stable_entries(old, current))
        self.assertEqual(len(extract.stable_entries(current, self.scan())), 2)

    def test_blocked_destination(self):
        self.put("a.pdf")
        self.put(extract.DEFAULT_OUTPUT + "/PDF")
        plan = self.scan()
        self.assertEqual(len(plan.errors), 1)
        self.assertFalse(plan.pending)


if __name__ == "__main__":
    unittest.main()
