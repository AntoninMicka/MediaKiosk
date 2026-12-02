#!/usr/bin/python3
"""Install/restore a Plymouth theme on an existing Raspberry Pi initramfs boot."""
import argparse
import configparser
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

ROOT=Path(__file__).resolve().parent.parent
STATE=Path('/var/lib/mediakiosk/boot-splash')
THEME=Path('/usr/share/plymouth/themes/mediakiosk')
CONFIG=Path('/etc/plymouth/plymouthd.conf')
STOCK=Path('/usr/share/plymouth/themes/script')


def boot_files(root=Path('/')):
    for directory in ('boot/firmware','boot'):
        boot=root/directory
        if (boot/'cmdline.txt').is_file() and (boot/'config.txt').is_file():
            firmware_config((boot/'config.txt').read_text(),boot)
            if not any(p.is_file() for p in boot.glob('initramfs*')):
                raise ValueError('Ve firmware oddílu chybí existující initramfs; boot konfigurace nebyla změněna.')
            return boot/'cmdline.txt'
    raise ValueError('Nenalezen Raspberry Pi cmdline.txt/config.txt; tento instalační krok je určen pro Raspberry Pi OS/moOde s initramfs.')


def firmware_config(text,boot):
    active=True; auto=False
    lines=[line.split('#',1)[0].strip() for line in text.splitlines()]
    for line in lines:
        if line.startswith('['):active=line=='[all]'
        if active and re.match(r'^auto_initramfs\s*=',line):auto=line.split('=',1)[1].strip()=='1'
    if auto:return text
    # The observed moOde configuration uses the standard 64-bit Pi kernels.
    # Refuse includes/custom loaders, where appending an override is ambiguous.
    if any(re.match(r'^(?:include\s|initramfs\s|(?:kernel|os_prefix|ramfsfile|ramfsaddr)\s*=)',line) for line in lines):
        raise ValueError('Vlastní kernel, include nebo explicitní initramfs: automatická změna config.txt není jednoznačná.')
    if not any(re.fullmatch(r'arm_64bit\s*=\s*1',line) for line in lines):
        raise ValueError('Pro zapnutí initramfs je podporovaná pouze standardní 64bit konfigurace Raspberry Pi.')
    kernels=[('kernel8.img','initramfs8'),('kernel_2712.img','initramfs_2712')]
    existing=[(kernel,image) for kernel,image in kernels if (boot/kernel).is_file()]
    if not existing or any(not (boot/image).is_file() for kernel,image in existing):
        raise ValueError('Chybí standardní kernel nebo odpovídající firmware initramfs. Boot konfigurace nebyla změněna.')
    return text.rstrip()+'\n\n# MediaKiosk: Plymouth boot splash (restore via deploy/boot-splash.py)\n[all]\nauto_initramfs=1\n'


def command_line(text):
    lines=text.strip().splitlines()
    if len(lines)!=1 or not lines[0].strip():raise ValueError('cmdline.txt musí obsahovat jeden neprázdný řádek.')
    tokens=[token for token in lines[0].split() if token not in ('nosplash','plymouth.enable=0')]
    for token in ('quiet','splash','plymouth.ignore-serial-consoles'):
        if token not in tokens:tokens.append(token)
    return ' '.join(tokens)+'\n'


def theme_config(text):
    config=configparser.ConfigParser(interpolation=None,strict=False)
    config.optionxform=str
    config.read_string(text)
    if not config.has_section('Daemon'):config.add_section('Daemon')
    config.set('Daemon','Theme','mediakiosk')
    config.set('Daemon','ShowDelay','0')
    import io
    output=io.StringIO(); config.write(output)
    return output.getvalue()


def theme_script(text):
    # Reuse distro password prompts, messages, progress and keyboard handling.
    if 'Image("special://logo")' not in text or 'SetDisplayPasswordFunction' not in text:
        raise ValueError('Neznámá podoba systémového Plymouth script tématu; nebude nahrazena.')
    text=text.replace('Image("special://logo")','Image("splash.png")')
    text=text.replace('Window.SetBackgroundTopColor(0.234, 0.43, 0.705);','Window.SetBackgroundTopColor(0.063, 0.098, 0.137);')
    text=text.replace('Window.SetBackgroundBottomColor(0.16, 0.25, 0.44);','Window.SetBackgroundBottomColor(0.125, 0.184, 0.251);')
    text=text.replace('logo.sprite = Sprite(logo.image);', '''ratio = Window.GetWidth() / logo.image.GetWidth();
if (Window.GetHeight() / logo.image.GetHeight() < ratio)
  ratio = Window.GetHeight() / logo.image.GetHeight();
logo.image = logo.image.Scale(logo.image.GetWidth() * ratio, logo.image.GetHeight() * ratio);
logo.sprite = Sprite(logo.image);''')
    text=text.replace('min_opacity = 0.3;', 'min_opacity = 1;')
    return text


def render_image(destination):
    os.environ['QT_QPA_PLATFORM']='offscreen'
    sys.path.insert(0,str(ROOT))
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage,QPainter
    from PySide6.QtCore import QRectF
    from mediakiosk.splash import paint_splash
    app=QApplication.instance() or QApplication([])
    image=QImage(1024,600,QImage.Format.Format_RGB32)
    painter=QPainter(image); paint_splash(painter,QRectF(image.rect()),'Spouštím…'); painter.end()
    if not image.save(str(destination),'PNG'):raise ValueError('Nelze uložit bootovací obrázek.')


def rebuild():
    subprocess.run(['update-initramfs','-u','-k','all'],check=True)


def theme_selector():
    try:
        result=subprocess.run(['update-alternatives','--query','default.plymouth'],capture_output=True,text=True,check=True)
    except (OSError,subprocess.SubprocessError):return None
    fields=dict(line.split(': ',1) for line in result.stdout.splitlines() if ': ' in line)
    if not fields.get('Value') or not fields.get('Link'):return None
    return {'value':fields['Value'],'link':fields['Link'],'status':fields.get('Status','manual')}


def select_theme(selector):
    if not selector:return
    path=str(THEME/'mediakiosk.plymouth')
    subprocess.run(['update-alternatives','--install',selector['link'],'default.plymouth',path,'100'],check=True)
    subprocess.run(['update-alternatives','--set','default.plymouth',path],check=True)


def restore_selector(selector):
    if not selector:return
    subprocess.run(['update-alternatives','--remove','default.plymouth',str(THEME/'mediakiosk.plymouth')],check=False)
    if selector['status']=='auto':
        subprocess.run(['update-alternatives','--auto','default.plymouth'],check=True)
    else:subprocess.run(['update-alternatives','--set','default.plymouth',selector['value']],check=True)


def install(image):
    cmdline=boot_files()
    firmware=cmdline.parent/'config.txt'
    new_firmware=firmware_config(firmware.read_text(),cmdline.parent)
    stock=STOCK
    script=theme_script((stock/'script.script').read_text())
    new_config=theme_config(CONFIG.read_text() if CONFIG.exists() else '')
    new_cmdline=command_line(cmdline.read_text())
    if not shutil.which('update-initramfs'):raise ValueError('Chybí initramfs-tools.')
    previous=None
    if STATE.is_dir() and THEME.is_dir() and (STATE/'backup.json').is_file():
        previous=json.loads((STATE/'backup.json').read_text())
        if previous.get('installed') and all(Path(name).is_file() and hashlib.sha256(Path(name).read_bytes()).hexdigest()==digest for name,digest in previous['installed'].items()):
            print('Obnovuji instalaci boot splashe a initramfs; původní záloha zůstává zachována.')
        else:raise ValueError('Boot nastavení se změnilo mimo instalátor; porovnej zálohu '+str(STATE))
    if previous is None and (STATE.exists() or THEME.exists()):
        raise ValueError('Boot splash již existuje. Před novou instalací spusť restore; původní záloha nebude přepsána.')
    # Everything is checked and the picture rendered before the first system write.
    if not image.is_file() or image.read_bytes()[:8]!=b'\x89PNG\r\n\x1a\n':raise ValueError('Chybí PNG obrázek.')
    originals={str(path):path.read_text() if path.exists() else None for path in (cmdline,CONFIG,firmware)}
    STATE.mkdir(parents=True,mode=0o700,exist_ok=True)
    if previous:
        originals={**originals,**previous['originals']}
    selector=previous.get('selector') if previous and 'selector' in previous else theme_selector()
    manifest={'originals':originals,'installed':{},'selector':selector}
    (STATE/'backup.json').write_text(json.dumps(manifest))
    try:
        if THEME.exists():shutil.rmtree(THEME)
        shutil.copytree(stock,THEME)
        (THEME/'script.plymouth').unlink()
        (THEME/'mediakiosk.script').write_text(script)
        (THEME/'mediakiosk.plymouth').write_text('[Plymouth Theme]\nName=MediaKiosk\nDescription=MediaKiosk boot splash\nModuleName=script\n\n[script]\nImageDir='+str(THEME)+'\nScriptFile='+str(THEME/'mediakiosk.script')+'\n')
        shutil.copyfile(image,THEME/'splash.png')
        CONFIG.parent.mkdir(parents=True,exist_ok=True)
        CONFIG.write_text(new_config); cmdline.write_text(new_cmdline)
        select_theme(selector)
        for path in (cmdline,CONFIG,firmware):manifest['installed'][str(path)]=hashlib.sha256(path.read_bytes()).hexdigest()
        (STATE/'backup.json').write_text(json.dumps(manifest))
        rebuild()
        images=[p for p in cmdline.parent.glob('initramfs*') if p.is_file() and re.fullmatch(r'initramfs[\w+-]*',p.name)]
        if not images:raise ValueError('Chybí firmware initramfs po aktualizaci.')
        for image_path in images:
            listing=subprocess.run(['lsinitramfs',str(image_path)],capture_output=True,text=True,check=True).stdout
            if 'mediakiosk/mediakiosk.plymouth' not in listing:
                raise ValueError('Distribuční hook nepřenesl nové téma do '+str(image_path)+'. Boot nastavení se vrací.')
            flavor={'initramfs8':'rpt-rpi-v8','initramfs_2712':'rpt-rpi-2712'}.get(image_path.name)
            if flavor and not re.search(r'(?:usr/)?lib/modules/[^/\n]*'+re.escape(flavor)+r'(?:/|$)',listing,re.M):
                raise ValueError('Initramfs neobsahuje moduly pro '+flavor+': '+str(image_path))
        # Enable firmware loading last, after images have been rebuilt and checked.
        firmware.write_text(new_firmware)
        manifest['installed'][str(firmware)]=hashlib.sha256(firmware.read_bytes()).hexdigest()
        (STATE/'backup.json').write_text(json.dumps(manifest))
    except Exception:
        restore_selector(selector)
        for path,content in originals.items():
            target=Path(path)
            if content is None:target.unlink(missing_ok=True)
            else:target.write_text(content)
        if THEME.exists():shutil.rmtree(THEME)
        # Rebuild the original theme too, in case the failed update touched images.
        try:rebuild()
        except Exception:
            print('Obnova souborů proběhla, ale obnova initramfs selhala. Nerestartuj a oprav update-initramfs. Záloha: '+str(STATE),file=sys.stderr)
            raise
        shutil.rmtree(STATE)
        raise
    print('Boot splash nainstalován. Projeví se po restartu. Záloha: '+str(STATE))


def restore():
    manifest=json.loads((STATE/'backup.json').read_text())
    for filename,digest in manifest['installed'].items():
        path=Path(filename)
        matches = not path.exists() if digest is None else path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest()==digest
        if not matches:
            raise ValueError('Soubor se od instalace změnil: '+filename+'. Porovnej jej ručně se zálohou '+str(STATE))
    restore_selector(manifest.get('selector'))
    for filename,content in manifest['originals'].items():
        path=Path(filename)
        if content is None:path.unlink(missing_ok=True)
        else:path.write_text(content)
    # Keep restore retryable if rebuilding initramfs fails.
    manifest['installed']={filename:(hashlib.sha256(Path(filename).read_bytes()).hexdigest() if Path(filename).exists() else None) for filename in manifest['originals']}
    (STATE/'backup.json').write_text(json.dumps(manifest))
    rebuild()
    shutil.rmtree(THEME); shutil.rmtree(STATE)
    print('Původní boot nastavení obnoveno; restart není proveden automaticky.')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['install','restore','status'])
    parser.add_argument('--image',type=Path,help=argparse.SUPPRESS)
    args=parser.parse_args()
    if args.action=='status':
        for name in ('/proc/cmdline','/etc/plymouth/plymouthd.conf'):
            print('\n'+name+':')
            try:print(Path(name).read_text())
            except OSError as exc:print(exc)
        print('Distribuční výběr tématu:',theme_selector())
        for command in (['systemctl','status','plymouth-start.service','--no-pager'],
                        ['journalctl','-b','-u','plymouth-start.service','--no-pager','-n','40']):
            print('\n'+' '.join(command),flush=True)
            subprocess.run(command,check=False)
        return
    if os.getuid()!=0:
        if args.action=='restore':subprocess.run(['sudo','/usr/bin/python3',str(Path(__file__).resolve()),'restore'],check=True)
        else:
            with tempfile.TemporaryDirectory(prefix='mediakiosk-boot-') as tmp:
                image=Path(tmp)/'splash.png'; render_image(image)
                subprocess.run(['sudo','/usr/bin/python3',str(Path(__file__).resolve()),'install','--image',str(image)],check=True)
        return
    if args.action=='install':
        if args.image is None:parser.error('Spusť bez sudo jako běžný uživatel; zvýšená oprávnění si skript vyžádá sám.')
        install(args.image)
    else:restore()


if __name__=='__main__':
    try:main()
    except (OSError,ValueError,subprocess.SubprocessError) as exc:raise SystemExit('Boot splash: '+str(exc))
