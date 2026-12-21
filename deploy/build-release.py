#!/usr/bin/python3
"""Architecture independent source bundle; system Qt/ALSA/evdev remain dependencies."""
import argparse
import hashlib
from pathlib import Path
import tarfile
from manage import ROOT,VERSION,CONTENT

parser=argparse.ArgumentParser()
parser.add_argument('--output',type=Path,default=ROOT/'dist')
args=parser.parse_args(); args.output.mkdir(parents=True,exist_ok=True)
archive=args.output/f'mediakiosk-{VERSION}.tar.gz'
with tarfile.open(archive,'w:gz') as tar:
    for name in CONTENT:
        def filtered(info):
            if Path(info.name).parts[-2:] == ('deploy','appsteward.json'):return None
            if '__pycache__' in Path(info.name).parts or info.name.endswith('.pyc'):return None
            info.uid=info.gid=0; info.uname=info.gname=''; return info
        tar.add(ROOT/name,arcname=f'mediakiosk-{VERSION}/{name}',filter=filtered)
checksum=hashlib.sha256(archive.read_bytes()).hexdigest()
archive.with_name(archive.name+'.sha256').write_text(f'{checksum}  {archive.name}\n')
print(archive)
