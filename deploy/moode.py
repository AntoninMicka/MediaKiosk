#!/usr/bin/python3
"""Prepare an xinit client override, preserving the original moOde files and browser fallback.

Generation only: never installs a systemd override or restarts a service.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import shlex
import subprocess

BROWSER = re.compile(r'^(\s*)(?:exec\s+)?(?:/usr/bin/)?chromium(?:-browser)?(?=\s|$)')


def replacement_client(source, launcher):
    lines = source.splitlines(keepends=True)
    blocks = []
    for index,line in enumerate(lines):
        if BROWSER.match(line):
            end=index+1
            while lines[end-1].rstrip().endswith('\\'):
                if end==len(lines):raise ValueError('Nedokončený příkaz Chromium.')
                end+=1
            logical=''.join(lines[index:end]).replace('\\\n',' ')
            lexer=shlex.shlex(logical,posix=True,punctuation_chars=';&|<>'); lexer.whitespace_split=True
            tokens=list(lexer)
            if any(t and all(c in ';&|<>' for c in t) for t in tokens):
                raise ValueError('Podporován je pouze samostatný foreground příkaz Chromium.')
            blocks.append((index,end))
    if len(blocks)!=1:raise ValueError('Je nutný právě jeden rozpoznaný foreground příkaz Chromium.')
    start,end=blocks[0]
    indent=BROWSER.match(lines[start]).group(1)
    # Keep the original browser command verbatim after the replacement. A failed or
    # explicitly stopped kiosk therefore does not return from xinit's main client.
    hook=(indent+'# MediaKiosk: foreground replacement; original browser is the fallback.\n'+
          indent+'if [ -x '+shlex.quote(str(launcher))+' ]; then\n'+
          indent+'    QT_QPA_PLATFORM=xcb '+shlex.quote(str(launcher))+' || :\n'+
          indent+'fi\n')
    return ''.join(lines[:start])+hook+''.join(lines[start:])


def validate_service(source, user):
    # Accept only the known minimal xinit startup; never guess about other sessions.
    section=''; values={}
    for line in source.splitlines():
        line=line.strip()
        if not line or line.startswith(('#',';')):continue
        if line.startswith('['):section=line
        elif section=='[Service]' and '=' in line:
            key,value=line.split('=',1)
            if key in ('User','ExecStart'):
                if key in values:raise ValueError('Více definic '+key+'; je nutné posoudit účinnou systemd konfiguraci.')
                values[key]=value.strip()
    argv=shlex.split(values.get('ExecStart',''))
    if not argv or argv[0]!='/usr/bin/xinit' or (len(argv)>1 and argv[1]!='--'):
        raise ValueError('Podporovaný profil vyžaduje xinit bez vlastního klienta; serverové argumenty za -- budou zachovány.')
    server_args=argv[2:]
    if any(not re.fullmatch(r'[A-Za-z0-9_/:.,=+-]+',arg) for arg in server_args):
        raise ValueError('Nerozpoznané serverové argumenty xinit; je nutná ruční kontrola.')
    if values.get('User')!=user or user=='root':
        raise ValueError('Připrav profil pod stejným neprivilegovaným účtem jako User= ve službě.')
    return server_args


def prepare(xinitrc, service_file, unit, launcher, output):
    if not re.fullmatch(r'[A-Za-z0-9_@.-]+\.service',unit):raise ValueError('Neplatný název služby.')
    if any(c in str(output) for c in '\n\r%$"\\'):
        raise ValueError('Cesta profilu nesmí obsahovat speciální znaky systemd.')
    if not launcher.is_file() or not os.access(launcher,os.X_OK):raise ValueError('Nejdříve nainstaluj spustitelný launcher MediaKiosk.')
    raw=xinitrc.read_bytes(); source=raw.decode('utf-8')
    service=service_file.read_text()
    original_server_args=validate_service(service,pwd.getpwuid(os.getuid()).pw_name)
    server_args=[arg for arg in original_server_args if arg!='-nocursor']
    client=replacement_client(source,launcher)
    syntax=subprocess.run(['/bin/bash','-n'],input=client,text=True,capture_output=True)
    if syntax.returncode:raise ValueError('Klient neprošel bash -n: '+syntax.stderr)
    if output.exists():raise ValueError('Výstup již existuje; použij nový adresář, původní profil zůstává zachován.')
    output.mkdir(parents=True,mode=0o700)
    (output/'xinitrc.original').write_bytes(raw)
    (output/'service.original').write_text(service)
    path=output/'client.sh'; path.write_text(client); path.chmod(0o755)
    (output/'90-mediakiosk.conf').write_text('[Service]\n# MediaKiosk managed moOde browser replacement\nExecStart=\nExecStart=/usr/bin/xinit "'+str(path)+'" --'+(' '+' '.join(server_args) if server_args else '')+'\n')
    manifest={'unit':unit,'serverArguments':server_args,'originalServerArguments':original_server_args,'xinitrc':str(xinitrc),'sourceSha256':hashlib.sha256(raw).hexdigest(),
              'serviceSource':str(service_file),'launcher':str(launcher),'client':str(path)}
    (output/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    print('Připraveno:',output)
    print('Původní moOde soubory nebyly změněny; služba nebyla restartována.')
    print('Před aktivací ověř systemctl cat '+unit+' a postup v OPERATIONS.md.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--xinitrc',type=Path,required=True)
    p.add_argument('--service-file',type=Path,required=True)
    p.add_argument('--unit',required=True)
    p.add_argument('--launcher',type=Path,default=Path.home()/'.local/bin/mediakiosk')
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    if os.getuid()==0:p.error('Spusť pod účtem místního prohlížeče, nikoli root.')
    try:prepare(args.xinitrc.resolve(),args.service_file.resolve(),args.unit,args.launcher.resolve(),args.output.resolve())
    except (OSError,ValueError) as exc:p.exit(2,str(exc)+'\n')

if __name__=='__main__':main()
