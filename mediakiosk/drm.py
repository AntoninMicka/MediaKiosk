"""Discover a system-provided Widevine CDM; never download or redistribute it."""
import os
from pathlib import Path
import shlex
import subprocess

PATTERNS = (
    '/opt/WidevineCdm/**/libwidevinecdm.so',
    '/opt/google/chrome/WidevineCdm/**/libwidevinecdm.so',
    '/usr/lib/chromium*/**/libwidevinecdm.so',
    '/usr/lib/*/libwidevinecdm.so',
    '/usr/lib/libwidevinecdm.so',
)


def elf_identity(path):
    with Path(path).open('rb') as stream:
        header = stream.read(20)
    if len(header) < 20 or header[:4] != b'\x7fELF' or header[5] not in (1, 2):
        raise ValueError('Soubor není platná ELF knihovna: '+str(path))
    return header[4], header[5], int.from_bytes(header[18:20], 'little' if header[5] == 1 else 'big')


def find_widevine(explicit='', candidates=None):
    native = elf_identity('/proc/self/exe')
    if explicit:
        candidates = [Path(explicit)]
    if candidates is None:
        candidates = []
        try:
            result = subprocess.run(['dpkg-query', '-L', 'libwidevinecdm0'], capture_output=True,
                                    text=True, timeout=3, check=True)
            candidates.extend(Path(p) for p in result.stdout.splitlines() if p.endswith('/libwidevinecdm.so'))
        except (OSError, subprocess.SubprocessError):
            pass
        for pattern in PATTERNS:
            candidates.extend(Path('/').glob(pattern.lstrip('/')))
    for path in dict.fromkeys(map(Path, candidates)):
        try:
            if elf_identity(path) == native:
                return path.resolve()
            if explicit:
                raise ValueError('Widevine má jinou architekturu než běžící Python/Qt: '+str(path))
        except (OSError, ValueError):
            if explicit:
                raise
    return None


def configure_widevine(config, environ=None):
    env = os.environ if environ is None else environ
    flags = shlex.split(env.get('QTWEBENGINE_CHROMIUM_FLAGS', ''))
    explicit = config.get('widevinePath', '')
    # Respect an existing administrator override when the GUI has no override.
    if not explicit:
        explicit = next((f.split('=', 1)[1] for f in flags if f.startswith('--widevine-path=')), '')
    path = find_widevine(explicit)
    if path:
        flags = [f for f in flags if not f.startswith('--widevine-path=')]
        flags.append('--widevine-path='+str(path))
        env['QTWEBENGINE_CHROMIUM_FLAGS'] = shlex.join(flags)
    return path


DRM_TEST_HTML = '''<!doctype html><html lang="cs"><meta charset="utf-8">
<title>Test DRM</title><style>body{background:#181b20;color:#e5e9ef;font:18px sans-serif;padding:24px}li{margin:12px 0}</style>
<h1>Test Widevine a kodeků</h1><ul id="results"></ul>
<p>Test ověřuje schopnosti tohoto prohlížeče. Nepřehrává chráněné video ani neověřuje licenci, účet, HDCP nebo podporu konkrétní služby.</p>
<script>
const list=document.getElementById('results');
function report(text){const item=document.createElement('li');item.textContent=text;list.appendChild(item);}
const video=document.createElement('video');
report('H.264: '+(video.canPlayType('video/mp4; codecs="avc1.42E01E"')||'nedostupné'));
report('AAC: '+(video.canPlayType('audio/mp4; codecs="mp4a.40.2"')||'nedostupné'));
if(!navigator.requestMediaKeySystemAccess){report('Widevine: API EME není dostupné v tomto kontextu.');}
else {
let done=false;
const timer=setTimeout(()=>{if(!done)report('Widevine: test trvá déle než 10 s; výsledek zatím není znám.');},10000);
navigator.requestMediaKeySystemAccess('com.widevine.alpha', [{
initDataTypes:['cenc'],
audioCapabilities:[{contentType:'audio/mp4; codecs="mp4a.40.2"'}],
videoCapabilities:[{contentType:'video/mp4; codecs="avc1.42E01E"'}]
}]).then(access=>access.createMediaKeys()).then(()=>{
done=true;clearTimeout(timer);report('Widevine + H.264/AAC: CDM byl vytvořen. Ověř přehrávání ve své službě.');
}).catch(error=>{done=true;clearTimeout(timer);report('Widevine: '+error.name+' — '+error.message);});
}
</script></html>'''
