import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import tidytrail


class TidyTrailTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.log = io.StringIO()
        self.enterContext(redirect_stdout(self.log))
        self.enterContext(redirect_stderr(self.log))

    def put(self, filename, data=b"original"):
        path = self.root / filename
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(data)
        return path

    def apply(self, undo=None):
        self.assertEqual(tidytrail.run(self.root, apply=True, undo=undo), 0)

    def journal(self):
        journal, = self.root.glob(".tidytrail-*.json")
        return journal.name

    def test_preview_writes_nothing(self):
        item = self.put("a.pdf")
        tidytrail.run(self.root)
        self.assertIn("1 planned", self.log.getvalue())
        self.assertEqual(list(self.root.iterdir()), [item])

    def test_round_trip(self):
        paths = [self.put("风景 图.JPG"), self.put("backup.tar.gz"), self.put("data.csv")]
        self.apply()
        for relative in ["Images/风景 图.JPG", "Archives/backup.tar.gz", "Data/data.csv"]:
            self.assertEqual((self.root / relative).read_bytes(), b"original")
        tidytrail.run(self.root, undo=self.journal())
        self.assertFalse(any(path.exists() for path in paths))
        self.apply(self.journal())
        for path in paths:
            self.assertEqual(path.read_bytes(), b"original")

    def test_exclusions_and_empty_plan(self):
        paths = [self.put(name) for name in
                 ["sub/a.txt", ".config.json", "~$a.docx", "run.py", "README", "a.part"]]
        self.apply()
        self.assertTrue(all(path.exists() for path in paths))
        self.assertFalse(list(self.root.glob(".tidytrail-*")))

    def test_conflict_during_sort(self):
        source = self.put("a.mp4")
        target = self.put("Videos/a.mp4", b"other")
        self.apply()
        self.assertEqual(source.read_bytes(), b"original")
        self.assertEqual(target.read_bytes(), b"other")

    def test_conflict_during_undo(self):
        self.put("a.mp3")
        self.apply()
        new = self.put("a.mp3", b"new")
        self.apply(self.journal())
        self.assertEqual(new.read_bytes(), b"new")
        self.assertEqual((self.root / "Audio/a.mp3").read_bytes(), b"original")

    def test_changed_file_stays_in_place(self):
        original = self.put("a.txt")
        self.apply()
        changed = self.put("Documents/a.txt", b"edited")
        self.apply(self.journal())
        self.assertFalse(original.exists())
        self.assertEqual(changed.read_bytes(), b"edited")

    def test_second_sort_does_not_move_journal(self):
        self.put("a.png")
        self.apply()
        first = self.journal()
        self.apply()
        self.assertEqual(self.journal(), first)
        self.assertFalse((self.root / "Data").exists())

    def test_blocked_category(self):
        self.put("Images")
        source = self.put("a.png")
        self.apply()
        self.assertTrue(source.exists())

    def test_symlinks_are_ignored(self):
        source = self.put("a.txt")
        directory = self.root / "elsewhere"
        directory.mkdir()
        try:
            (self.root / "link.jpg").symlink_to(source)
            (self.root / "Documents").symlink_to(directory, target_is_directory=True)
        except OSError:
            self.skipTest("Symlink creation unavailable")
        self.apply()
        self.assertTrue(source.exists())
        self.assertTrue((self.root / "link.jpg").is_symlink())
        self.assertEqual(list(directory.iterdir()), [])

    def test_interrupted_run_can_be_reversed(self):
        first, second = self.put("a.txt"), self.put("b.txt")
        move = tidytrail.move_exclusive

        def fail_second(source, target):
            if source.name == "b.txt":
                raise OSError("busy")
            move(source, target)

        with patch.object(tidytrail, "move_exclusive", fail_second):
            self.assertEqual(tidytrail.run(self.root, apply=True), 1)
        self.assertFalse(first.exists())
        self.assertTrue(second.exists())
        self.apply(self.journal())
        self.assertEqual(first.read_bytes(), second.read_bytes())

    def test_invalid_journal_rejected_before_any_move(self):
        source = self.put("a.txt")
        self.apply()
        path = self.root / self.journal()
        rows = json.loads(path.read_text())
        for fields in [dict(name="../x"), dict(group=".."), dict(group=[]), dict(signature=[])]:
            path.write_text(json.dumps(rows + [rows[0] | fields]))
            with self.assertRaises(ValueError):
                self.apply(path.name)
            self.assertFalse(source.exists())
        with self.assertRaises(ValueError):
            self.apply("../" + path.name)

    def test_destination_created_after_check(self):
        source = self.put("a.txt")
        target = self.put("Documents/a.txt", b"late")
        with self.assertRaises(FileExistsError):
            tidytrail.move_exclusive(source, target)
        self.assertEqual(source.read_bytes(), b"original")
        self.assertEqual(target.read_bytes(), b"late")


if __name__ == "__main__":
    unittest.main()
