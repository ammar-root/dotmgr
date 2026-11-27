"""Tests for dotmgr. Run with: python3 -m unittest -v"""

import json
import tempfile
import unittest
from pathlib import Path

import dotmgr


class ManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.manifest = self.base / "manifest.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_load_missing_manifest_is_empty(self):
        data = dotmgr.load_manifest(self.manifest)
        self.assertEqual(data, {"version": 1, "entries": []})

    def test_save_and_load_roundtrip(self):
        data = {"version": 1, "entries": [{"source": "/a", "target": "/b"}]}
        dotmgr.save_manifest(self.manifest, data)
        self.assertEqual(dotmgr.load_manifest(self.manifest), data)

    def test_load_rejects_broken_json(self):
        self.manifest.write_text("{not json")
        with self.assertRaises(ValueError):
            dotmgr.load_manifest(self.manifest)

    def test_add_entry_rejects_duplicate_target(self):
        data = dotmgr.load_manifest(self.manifest)
        dotmgr.add_entry(data, str(self.base / "a"), str(self.base / "b"))
        with self.assertRaises(ValueError):
            dotmgr.add_entry(data, str(self.base / "c"), str(self.base / "b"))

    def test_remove_entry(self):
        data = dotmgr.load_manifest(self.manifest)
        dotmgr.add_entry(data, str(self.base / "a"), str(self.base / "b"))
        removed = dotmgr.remove_entry(data, str(self.base / "b"))
        self.assertEqual(removed["target"], str(self.base / "b"))
        self.assertEqual(data["entries"], [])
        self.assertIsNone(dotmgr.remove_entry(data, str(self.base / "b")))


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.source = self.base / "dotfiles" / "bashrc"
        self.source.parent.mkdir()
        self.source.write_text("export EDITOR=nvim\n")
        self.target = self.base / "home" / ".bashrc"
        self.target.parent.mkdir()
        self.entry = {"source": str(self.source), "target": str(self.target)}

    def tearDown(self):
        self.tmp.cleanup()

    def test_state_missing(self):
        self.assertEqual(dotmgr.entry_state(self.entry), "missing")

    def test_link_creates_symlink(self):
        self.assertEqual(dotmgr.link_entry(self.entry), "linked")
        self.assertTrue(self.target.is_symlink())
        self.assertEqual(self.target.read_text(), "export EDITOR=nvim\n")
        self.assertEqual(dotmgr.entry_state(self.entry), "linked")

    def test_link_is_idempotent(self):
        dotmgr.link_entry(self.entry)
        self.assertEqual(dotmgr.link_entry(self.entry), "already-linked")

    def test_link_backs_up_existing_file(self):
        self.target.write_text("old config\n")
        self.assertEqual(dotmgr.entry_state(self.entry), "conflict")
        result = dotmgr.link_entry(self.entry, now=1700000000)
        self.assertEqual(result, "backed-up-and-linked")
        backup = self.target.with_name(".bashrc.bak.1700000000")
        self.assertTrue(backup.exists())
        self.assertEqual(backup.read_text(), "old config\n")
        self.assertTrue(self.target.is_symlink())

    def test_link_reports_missing_source(self):
        self.source.unlink()
        self.assertEqual(dotmgr.link_entry(self.entry), "source-missing")

    def test_dry_run_changes_nothing(self):
        self.assertEqual(dotmgr.link_entry(self.entry, dry_run=True), "would-link")
        self.assertFalse(self.target.exists())
        self.assertFalse(self.target.is_symlink())

    def test_dry_run_with_conflict_changes_nothing(self):
        self.target.write_text("old config\n")
        self.assertEqual(
            dotmgr.link_entry(self.entry, dry_run=True), "would-back-up-and-link")
        self.assertFalse(self.target.is_symlink())
        self.assertEqual(self.target.read_text(), "old config\n")

    def test_wrong_link_is_detected(self):
        other = self.base / "other"
        other.write_text("x")
        self.target.symlink_to(other)
        self.assertEqual(dotmgr.entry_state(self.entry), "wrong-link")

    def test_unlink_removes_symlink(self):
        dotmgr.link_entry(self.entry)
        self.assertEqual(dotmgr.unlink_entry(self.entry), "unlinked")
        self.assertFalse(self.target.is_symlink())
        self.assertFalse(self.target.exists())

    def test_unlink_leaves_real_file_alone(self):
        self.target.write_text("mine\n")
        self.assertEqual(dotmgr.unlink_entry(self.entry), "skipped-conflict")
        self.assertEqual(self.target.read_text(), "mine\n")

    def test_unlink_when_not_linked(self):
        self.assertEqual(dotmgr.unlink_entry(self.entry), "not-linked")


class CommandTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.manifest = self.base / "manifest.json"
        self.source = self.base / "repo" / "vimrc"
        self.source.parent.mkdir()
        self.source.write_text("set number\n")
        self.target = self.base / "home" / ".vimrc"
        self.target.parent.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        return dotmgr.main(["--manifest", str(self.manifest), *args])

    def test_add_link_status_unlink_flow(self):
        self.assertEqual(self.run_cli("add", str(self.source), str(self.target)), 0)
        self.assertEqual(self.run_cli("link"), 0)
        self.assertTrue(self.target.is_symlink())
        rows = dotmgr.status_rows(dotmgr.load_manifest(self.manifest))
        self.assertEqual(rows[0]["state"], "linked")
        self.assertEqual(self.run_cli("unlink"), 0)
        self.assertFalse(self.target.is_symlink())

    def test_add_duplicate_fails(self):
        self.assertEqual(self.run_cli("add", str(self.source), str(self.target)), 0)
        self.assertEqual(self.run_cli("add", str(self.source), str(self.target)), 2)

    def test_link_missing_source_exits_nonzero(self):
        self.assertEqual(self.run_cli("add", str(self.source), str(self.target)), 0)
        self.source.unlink()
        self.assertEqual(self.run_cli("link"), 1)

    def test_table_output_has_headers(self):
        self.run_cli("add", str(self.source), str(self.target))
        table = dotmgr.format_table(dotmgr.status_rows(dotmgr.load_manifest(self.manifest)))
        self.assertIn("STATE", table)
        self.assertIn("missing", table)

    def test_manifest_written_as_json(self):
        self.run_cli("add", str(self.source), str(self.target))
        data = json.loads(self.manifest.read_text())
        self.assertEqual(len(data["entries"]), 1)


if __name__ == "__main__":
    unittest.main()
