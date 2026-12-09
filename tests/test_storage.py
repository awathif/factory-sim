"""Checks for moving local runtime data without discarding prior usage."""
import os
from pathlib import Path
import unittest
from unittest.mock import patch
from uuid import uuid4

from kenari.storage import runtime_path
from kenari.usage import UsageLedger


class RuntimeStorageTests(unittest.TestCase):
    def test_migrates_legacy_records_and_respects_explicit_path(self):
        root = (Path.cwd() / ('.kenari-demo-' + uuid4().hex)).resolve()
        root.mkdir()
        legacy_db = root / '.kenari-usage.sqlite3'
        legacy_state = root / '.kenari-state.json'
        try:
            source = UsageLedger(legacy_db)
            source.begin({'day': 1, 'id': 'M1'}, {'scenario': 'test', 'run_id': 'r1'},
                         'test-model', 'test-prompt', 1)
            legacy_state.write_text('{"facts": []}', encoding='utf-8')
            with patch.dict(os.environ, {'KENARI_USAGE_DB': legacy_db.name, 'KENARI_JOURNAL': legacy_state.name}):
                db = runtime_path('KENARI_USAGE_DB', 'logs/ai-usage.sqlite3', legacy_db.name,
                                  sqlite=True, root=root)
                state = runtime_path('KENARI_JOURNAL', 'logs/planner-state.json', legacy_state.name, root=root)
            self.assertEqual(db, root / 'logs/ai-usage.sqlite3')
            self.assertEqual(UsageLedger(db).report('r1', 1, 25)['run']['calls'], 1)
            self.assertEqual(state.read_bytes(), legacy_state.read_bytes())
            self.assertTrue(legacy_db.is_file())
            with patch.dict(os.environ, {'KENARI_USAGE_DB': 'logs/custom-usage.sqlite3'}):
                custom = runtime_path('KENARI_USAGE_DB', 'logs/ai-usage.sqlite3', legacy_db.name,
                                      sqlite=True, root=root)
            self.assertEqual(custom, root / 'logs/custom-usage.sqlite3')
            self.assertFalse(custom.exists())
        finally:
            for relative in (legacy_db.name, legacy_state.name, 'logs/ai-usage.sqlite3',
                             'logs/planner-state.json'):
                (root / relative).unlink(missing_ok=True)
            if (root / 'logs').exists():
                (root / 'logs').rmdir()
            root.rmdir()
