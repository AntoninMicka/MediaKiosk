import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location('boot_splash',ROOT/'deploy/boot-splash.py')
boot=importlib.util.module_from_spec(spec); spec.loader.exec_module(boot)


class BootSplashTests(unittest.TestCase):
    def test_command_line_preserves_root_serial_and_other_parameters(self):
        original='console=serial0,115200 console=tty1 root=PARTUUID=abc rootwait quiet\n'
        changed=boot.command_line(original)
        self.assertIn('console=tty1',changed); self.assertIn('root=PARTUUID=abc',changed)
        self.assertEqual(changed.count('quiet'),1)
        self.assertEqual(boot.command_line(changed),changed)
        self.assertEqual(changed.count('\n'),1)
        with self.assertRaises(ValueError):boot.command_line('a\nb\n')

    def test_boot_detection_rejects_missing_initramfs(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d); firmware=root/'boot/firmware'; firmware.mkdir(parents=True)
            (firmware/'cmdline.txt').write_text('root=PARTUUID=abc\n')
            (firmware/'config.txt').write_text('auto_initramfs=1\n')
            with self.assertRaises(ValueError):boot.boot_files(root)
            (firmware/'initramfs_2712').write_bytes(b'image')
            self.assertEqual(boot.boot_files(root),firmware/'cmdline.txt')
            (firmware/'config.txt').write_text('# auto_initramfs=1\n')
            with self.assertRaises(ValueError):boot.boot_files(root)

    def test_theme_selection_preserves_other_settings(self):
        value=boot.theme_config('[Daemon]\nTheme=old\nShowDelay=4\nDeviceTimeout=8\n')
        self.assertIn('Theme = mediakiosk',value); self.assertIn('ShowDelay = 0',value); self.assertIn('DeviceTimeout = 8',value)

    def test_theme_keeps_password_prompts_and_uses_shared_picture(self):
        source='logo.image = Image("special://logo");\nlogo.sprite = Sprite(logo.image);\nPlymouth.SetDisplayPasswordFunction(password);'
        changed=boot.theme_script(source)
        self.assertIn('SetDisplayPasswordFunction',changed)
        self.assertIn('Image("splash.png")',changed)
        self.assertIn('.Scale(',changed)
        with self.assertRaises(ValueError):boot.theme_script('unknown')

    def test_restore_refuses_external_changes_and_can_retry_rebuild(self):
        import hashlib,json
        with tempfile.TemporaryDirectory() as d:
            base=Path(d); state=base/'state'; state.mkdir(); theme=base/'theme'; theme.mkdir()
            config=base/'config'; config.write_text('installed')
            manifest={'originals':{str(config):'original'},'installed':{str(config):hashlib.sha256(b'installed').hexdigest()}}
            (state/'backup.json').write_text(json.dumps(manifest))
            with patch.object(boot,'STATE',state),patch.object(boot,'THEME',theme),patch.object(boot,'rebuild') as rebuild:
                config.write_text('external change')
                with self.assertRaises(ValueError):boot.restore()
                rebuild.assert_not_called()
                config.write_text('installed'); rebuild.side_effect=OSError('failure')
                with self.assertRaises(OSError):boot.restore()
                self.assertEqual(config.read_text(),'original'); self.assertTrue(state.exists())
                rebuild.side_effect=None; boot.restore()
                self.assertFalse(state.exists()); self.assertFalse(theme.exists())

    def test_install_failure_rolls_back_and_success_can_be_restored(self):
        import subprocess
        for fails in (True,False):
            with self.subTest(fails=fails),tempfile.TemporaryDirectory() as d:
                base=Path(d); state=base/'state'; theme=base/'theme'; config=base/'plymouth.conf'; stock=base/'stock'; stock.mkdir()
                firmware=base/'boot'; firmware.mkdir()
                cmdline=firmware/'cmdline.txt'; cmdline.write_text('root=PARTUUID=abc console=tty1\n')
                original=cmdline.read_text(); (firmware/'initramfs_2712').write_bytes(b'old image')
                (stock/'script.plymouth').write_text('stock')
                (stock/'script.script').write_text('logo.image = Image("special://logo");\nlogo.sprite = Sprite(logo.image);\nPlymouth.SetDisplayPasswordFunction(password);')
                picture=base/'splash.png'; picture.write_bytes(b'\x89PNG\r\n\x1a\n')
                with patch.object(boot,'STATE',state),patch.object(boot,'THEME',theme),patch.object(boot,'CONFIG',config),patch.object(boot,'STOCK',stock),patch.object(boot,'boot_files',return_value=cmdline),patch.object(boot.shutil,'which',return_value='/usr/sbin/update-initramfs'),patch.object(boot,'rebuild',side_effect=[OSError('failure'),None] if fails else None),patch.object(boot.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'usr/share/plymouth/themes/mediakiosk/mediakiosk.plymouth\n')):
                    if fails:
                        with self.assertRaises(OSError):boot.install(picture)
                        self.assertEqual(cmdline.read_text(),original)
                        self.assertFalse(config.exists()); self.assertFalse(state.exists()); self.assertFalse(theme.exists())
                    else:
                        boot.install(picture)
                        self.assertIn('splash',cmdline.read_text()); self.assertTrue(state.exists())
                        boot.install(picture)  # idempotent, keeps first backup
                        boot.restore()
                        self.assertEqual(cmdline.read_text(),original); self.assertFalse(config.exists())

    def test_alternatives_selector_is_selected_and_restored(self):
        import subprocess
        result=subprocess.CompletedProcess([],0,'Name: default.plymouth\nLink: /usr/share/plymouth/themes/default.plymouth\nStatus: manual\nValue: /themes/original.plymouth\n')
        with patch.object(boot.subprocess,'run',return_value=result) as run:
            selector=boot.theme_selector(); boot.select_theme(selector); boot.restore_selector(selector)
        commands=[c.args[0] for c in run.call_args_list]
        self.assertIn('--install',commands[1]); self.assertIn('--set',commands[2])
        self.assertEqual(commands[-1][-1],'/themes/original.plymouth')
        self.assertIn('ShowDelay = 0',boot.theme_config(''))
