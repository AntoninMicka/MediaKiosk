import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('kiosk_entrypoint',ROOT/'tools/appsteward.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


class ProjectEntryTests(unittest.TestCase):
    def test_installed_wrapper_is_found_without_local_bin_on_path(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);wrapper=root/'.local/bin/appsteward';wrapper.parent.mkdir(parents=True)
            wrapper.write_text('#!/bin/sh\nexit 0\n');wrapper.chmod(0o700)
            with patch.dict(os.environ,{},clear=True),patch.object(m.Path,'home',return_value=root),patch.object(m.shutil,'which',return_value=None):
                self.assertEqual(m.command(),[str(wrapper)])

    def test_delegation_preserves_callers_working_directory(self):
        before=Path.cwd()
        with patch.object(m,'command',return_value=['/manager']),patch.object(m.os,'execv') as execute:
            m.main(['status'])
        self.assertEqual(Path.cwd(),before)
        execute.assert_called_once_with('/manager',['/manager','status'])
