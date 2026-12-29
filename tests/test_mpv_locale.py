"""libmpv must still initialize after Qt selects a comma-decimal numeric locale."""
from ctypes.util import find_library
import json
import locale
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch,call
from mediakiosk.mpv_core import ensure_numeric_locale

ROOT=Path(__file__).resolve().parents[1]


class MpvLocaleTests(unittest.TestCase):
    def test_only_numeric_category_is_changed(self):
        calls=[]
        def selected(category,value=None):
            calls.append((category,value))
            return 'cs_CZ.UTF-8' if value is None else value
        with patch('mediakiosk.mpv_core.locale.setlocale',side_effect=selected):
            self.assertEqual(ensure_numeric_locale(),'cs_CZ.UTF-8')
        self.assertEqual(calls,[(locale.LC_NUMERIC,None),(locale.LC_NUMERIC,'C')])

    def test_c_numeric_locale_is_not_written_again(self):
        with patch('mediakiosk.mpv_core.locale.setlocale',return_value='C') as setter:
            self.assertEqual(ensure_numeric_locale(),'C')
        self.assertEqual(setter.call_args_list,[call(locale.LC_NUMERIC)])

    @unittest.skipUnless(find_library('mpv'),'optional libmpv not installed')
    def test_real_mpv_create_after_qt_with_czech_locale(self):
        script='''
import json,locale,os,sys
try:locale.setlocale(locale.LC_NUMERIC,'cs_CZ.UTF-8')
except locale.Error:sys.exit(77)
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QLocale
app=QApplication([])
locale.setlocale(locale.LC_NUMERIC,'cs_CZ.UTF-8')
before_numeric=locale.setlocale(locale.LC_NUMERIC)
before_time=locale.setlocale(locale.LC_TIME)
before_monetary=locale.setlocale(locale.LC_MONETARY)
before_qt=QLocale().name()
from mediakiosk.mpv_core import MpvCore
m=MpvCore('null',video=False)
try:
    print(json.dumps({'created':bool(m.handle),'before_numeric':before_numeric,
        'numeric':locale.setlocale(locale.LC_NUMERIC),'time_unchanged':locale.setlocale(locale.LC_TIME)==before_time,
        'monetary_unchanged':locale.setlocale(locale.LC_MONETARY)==before_monetary,
        'qt_unchanged':QLocale().name()==before_qt,'qt_locale':QLocale().name(),
        'qt_decimal':QLocale().decimalPoint()}))
finally:m.close()
'''
        result=subprocess.run([sys.executable,'-c',script],cwd=ROOT,capture_output=True,text=True,timeout=15,
                              env={**os.environ,'QT_QPA_PLATFORM':'offscreen','LANG':'cs_CZ.UTF-8','LC_ALL':'cs_CZ.UTF-8'})
        if result.returncode==77:self.skipTest('Czech numeric locale unavailable')
        self.assertEqual(result.returncode,0,result.stderr)
        report=json.loads(result.stdout)
        self.assertTrue(report['created'])
        self.assertTrue(report['before_numeric'].startswith('cs_CZ'))
        self.assertEqual(report['numeric'],'C')
        self.assertTrue(report['time_unchanged'])
        self.assertTrue(report['monetary_unchanged'])
        self.assertTrue(report['qt_unchanged'])
        self.assertEqual(report['qt_locale'],'cs_CZ')
        self.assertEqual(report['qt_decimal'],',')
