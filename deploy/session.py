#!/usr/bin/python3
"""XDG-session supervisor; never creates a graphical session or imports stale environments."""
import argparse
import collections
import fcntl
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import selectors
import signal
import uuid
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parent.parent


def private_dir(path):
    path.mkdir(parents=True,exist_ok=True,mode=0o700)
    if path.is_symlink() or path.stat().st_uid!=os.getuid():
        raise RuntimeError('Runtime adresář musí patřit aktuálnímu uživateli a nesmí být symlink.')
    path.chmod(0o700)
    return path


def state_dir():
    return private_dir(Path(os.environ.get('XDG_STATE_HOME',str(Path.home()/'.local/state')))/'mediakiosk')


def runtime_dir():
    instance = os.environ.get('APP_INSTANCE')
    if instance:
        # SSH and xinit/Wayland may have different XDG_RUNTIME_DIR values.
        # A managed session must have one control address in its own instance.
        return private_dir(Path(instance).resolve()/'state/mediakiosk/session')
    base = os.environ.get('XDG_RUNTIME_DIR')
    return private_dir((Path(base) if base else state_dir())/'mediakiosk-session')


def control(action, strict=False):
    directory = runtime_dir()
    try:
        with (directory/'session.lock').open('r') as lock:
            try:
                fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
                return 'Neběží.'
            except BlockingIOError:
                token=lock.read().strip()
                if len(token)!=32 or any(c not in '0123456789abcdef' for c in token):
                    if strict:raise RuntimeError('Neplatný stav zámku relace.')
                    return 'Neběží.'
                if action=='stop':
                    (directory/('stop-'+token)).touch(mode=0o600)
                    return 'Ukončuji.'
                return 'Běží.'
    except FileNotFoundError:return 'Neběží.'
    except OSError:
        if strict:raise
        return 'Neběží.'


def drain_output(output, logger):
    """Keep the final traceback after exit, even when more than one read is queued.

    The pipe is nonblocking; descendants keeping it open must not stall recovery.
    """
    for _ in range(256):
        try:data=os.read(output.fileno(),4096)
        except BlockingIOError:break
        if not data:break
        logger.info('%s',data.decode(errors='replace').rstrip())


def supervise(arguments, command=None):
    if not (os.environ.get('DISPLAY') or os.environ.get('WAYLAND_DISPLAY')):
        print('Spusť MediaKiosk z existující grafické relace.',file=sys.stderr); return 2
    if os.getuid()==0:
        print('GUI nespouštěj jako root.',file=sys.stderr); return 2
    directory = runtime_dir()
    with (directory/'session.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:print('MediaKiosk už běží.'); return 0
        token = uuid.uuid4().hex
        lock.seek(0); lock.truncate(); lock.write(token); lock.flush()
        stop_request = directory/('stop-'+token)
        logger = logging.getLogger('mediakiosk.session'); logger.setLevel(logging.INFO)
        handler = RotatingFileHandler(state_dir()/'session.log',maxBytes=2*1024*1024,backupCount=3,encoding='utf-8')
        handler.setFormatter(logging.Formatter('%(asctime)s %(message)s')); logger.addHandler(handler)
        stopping = False
        def stop(*_):
            nonlocal stopping
            stopping = True
        previous = {s:signal.signal(s,stop) for s in (signal.SIGTERM,signal.SIGINT)}
        process = None; failures = collections.deque(); retry_at = 0; result = 0; output = None
        try:
            with selectors.DefaultSelector() as selector:
                while not stopping:
                    if stop_request.exists():
                        stopping=True; break
                    if process is None and time.monotonic()>=retry_at:
                        logger.info('Spouštím GUI.')
                        process = subprocess.Popen(command or [sys.executable,str(ROOT/'main.py'),*arguments],
                            cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,start_new_session=True)
                        output = process.stdout; os.set_blocking(output.fileno(),False)
                        selector.register(output,selectors.EVENT_READ)
                    for key,_ in selector.select(.2):
                        data = os.read(key.fileobj.fileno(),4096)
                        if data:logger.info('%s',data.decode(errors='replace').rstrip())
                        else:selector.unregister(key.fileobj); key.fileobj.close(); output=None
                    if process is not None and process.poll() is not None:
                        if output is not None:
                            drain_output(output,logger)
                            selector.unregister(output); output.close(); output=None
                        result = process.returncode
                        # Reap any foreground app left behind after a GUI crash.
                        try:os.killpg(process.pid,signal.SIGKILL)
                        except ProcessLookupError:pass
                        logger.info('GUI skončilo: %s',result)
                        if result < 0:
                            try:name=signal.Signals(-result).name
                            except ValueError:name='neznámý signál'
                            logger.error('GUI ukončeno signálem %s (%s).',name,-result)
                        process = None
                        if result in (0,2):break
                        now = time.monotonic(); failures.append(now)
                        while failures and now-failures[0]>60:failures.popleft()
                        if len(failures)>=5:
                            logger.error('Pět pádů za minutu; automatický restart zastaven.'); break
                        retry_at = now+min(2**len(failures),10)
        finally:
            if process is not None:
                try:os.killpg(process.pid,signal.SIGTERM)
                except ProcessLookupError:pass
                try:process.wait(timeout=5)
                except subprocess.TimeoutExpired:pass
                # GUI and its QProcess applications share this new process group.
                try:os.killpg(process.pid,signal.SIGKILL)
                except ProcessLookupError:pass
                process.wait()
            if output is not None:
                drain_output(output,logger); output.close()
            for sig,old in previous.items():signal.signal(sig,old)
            stop_request.unlink(missing_ok=True); handler.close(); logger.removeHandler(handler)
        return 0 if stopping else result


def main():
    parser = argparse.ArgumentParser(description='MediaKiosk: start z grafické relace, rotované logy a omezené restarty.')
    parser.add_argument('--demo-live-tv',action='store_true')
    parser.add_argument('--stop',action='store_true'); parser.add_argument('--status',action='store_true')
    opts,arguments = parser.parse_known_args()
    if opts.stop or opts.status:print(control('stop' if opts.stop else 'status')); return 0
    command=[sys.executable,str(ROOT/'demo_live_tv.py'),*arguments] if opts.demo_live_tv else None
    return supervise(arguments,command=command)

if __name__=='__main__':raise SystemExit(main())
