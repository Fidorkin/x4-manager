import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from modules import config_transaction as tx


class TransactionTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="x4-txn-lab-")
        self.addCleanup(self.temp.cleanup)
        self.original = {"printer.cfg": b"# original\n", "sub/a.cfg": b"# a\n",
                         "unchanged.cfg": b"# unchanged\n"}
        self.proposed = {"printer.cfg": b"# new\n", "sub/a.cfg": b"# b\n"}
        self.root = tx.prepare(Path(self.temp.name), self.original, self.proposed)

    def test_commit_and_recover(self):
        tx.apply(self.root)
        self.assertEqual(tx.recover(self.root), "committed")
        self.assertEqual(tx.hashes(self.root), tx.hash_data({**self.original, **self.proposed}))

    def test_actual_process_death(self):
        script = ("import os,sys; from pathlib import Path; "
                  "from modules import config_transaction as tx; "
                  "tx.apply(Path(sys.argv[1]), lambda _: os._exit(77))")
        process = subprocess.run([sys.executable, "-c", script, str(self.root)], timeout=15)
        self.assertEqual(process.returncode, 77)
        self.assertEqual(tx.read_journal(self.root)["phase"], "applying")
        self.assertNotEqual(tx.hashes(self.root), tx.hash_data(self.original))
        self.assertEqual(tx.recover(self.root), "restored")
        self.assertEqual(tx.hashes(self.root), tx.hash_data(self.original))
        self.assertEqual(tx.recover(self.root), "restored")

    def test_recovery_interrupted(self):
        def interrupt(_):
            raise InterruptedError()
        with self.assertRaises(InterruptedError):
            tx.apply(self.root, interrupt)
        real = tx.atomic
        def fail_after(root, path, data):
            real(root, path, data)
            if path.parent == self.root / "cfg":
                raise InterruptedError()
        with patch.object(tx, "atomic", side_effect=fail_after):
            with self.assertRaises(InterruptedError):
                tx.recover(self.root)
        self.assertEqual(tx.recover(self.root), "restored")

    def test_conflict_blocks_without_overwriting(self):
        with self.assertRaises(InterruptedError):
            tx.apply(self.root, lambda _: (_ for _ in ()).throw(InterruptedError()))
        (self.root / "cfg/unchanged.cfg").write_bytes(b"external")
        before = tx.hashes(self.root)
        with self.assertRaises(tx.TransactionError):
            tx.recover(self.root)
        self.assertEqual(tx.hashes(self.root), before)

    def test_corrupt_saved_payload_blocks(self):
        (self.root / "before/printer.cfg").write_bytes(b"corrupt")
        with self.assertRaises(tx.TransactionError):
            tx.apply(self.root)
        self.assertEqual(tx.hashes(self.root), tx.hash_data(self.original))

    def test_prepared_recovery_no_changes(self):
        self.assertEqual(tx.recover(self.root), "prepared")
        self.assertEqual(tx.hashes(self.root), tx.hash_data(self.original))

    def test_no_second_apply(self):
        tx.apply(self.root)
        with self.assertRaises(tx.TransactionError):
            tx.apply(self.root)

    def test_rehearsal(self):
        self.assertTrue(tx.rehearse(self.original, self.proposed)["passed"])
