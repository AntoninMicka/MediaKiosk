import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location('setup_cursor',ROOT/'deploy/setup-cursor.py')
cursor=importlib.util.module_from_spec(spec); spec.loader.exec_module(cursor)


class CursorTests(unittest.TestCase):
    def test_only_managed_xinit_loses_nocursor_and_preserves_other_args(self):
        source='[Service]\n# '+cursor.MARKER+'\nExecStart=\nExecStart=/usr/bin/xinit "/home/tonda/my profile/client.sh" -- -nocursor -nolisten tcp\n'
        value=cursor.cursor_enabled(source)
        self.assertNotIn('-nocursor',value); self.assertIn('-nolisten tcp',value)
        self.assertIn('my profile/client.sh',value)
        self.assertEqual(cursor.cursor_enabled(value),value)
        with self.assertRaises(ValueError):cursor.cursor_enabled(source.replace(cursor.MARKER,'vendor config'))

    def test_backup_restore_and_external_change_guard(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'override'; state=Path(d)/'state.json'
            original='[Service]\n# '+cursor.MARKER+'\nExecStart=\nExecStart=/usr/bin/xinit /home/tonda/client.sh -- -nocursor\n'
            path.write_text(original)
            with patch.object(cursor,'DROPIN',path),patch.object(cursor,'STATE',state),patch.object(cursor.subprocess,'run') as run:
                cursor.configure('enable'); self.assertEqual(json.loads(state.read_text())['original'],original)
                configured=path.read_text(); cursor.configure('enable')
                path.write_text(configured+'# custom\n')
                with self.assertRaises(ValueError):cursor.configure('restore')
                path.write_text(configured); cursor.configure('restore')
                self.assertEqual(path.read_text(),original); self.assertFalse(state.exists())
                self.assertTrue(all(call.args[0]==['systemctl','daemon-reload'] for call in run.call_args_list))
