"""KEY_POWER-only Pi button reader; run unprivileged under systemd-inhibit.

The parent keeps stdin open. EOF releases the device and inhibitor after a crash.
No shutdown commands, changes to logind.conf, or numeric device IDs are used.
"""
import select
import sys


class ShortPress:
    def __init__(self):
        self.pressed=None;self.last=float('-inf');self.desynchronized=False

    def feed(self, kind, code, value, now):
        if kind==0:
            if code==3:self.pressed=None;self.desynchronized=True
            elif code==0:self.desynchronized=False
            return False
        if self.desynchronized:return False
        if kind!=1 or code!=116:return False
        if value==1 and self.pressed is None:self.pressed=now
        if value!=0:return False
        start=self.pressed;self.pressed=None
        if start is not None and 0 <= now-start < 1.5 and now-self.last >= .25:
            self.last=now;return True
        return False


def find_button():
    from evdev import InputDevice,list_devices
    matches=[]
    try:
        for path in list_devices():
            device=None
            try:
                device=InputDevice(path)
                if device.name=='pwr_button' and set(device.capabilities().get(1,[]))=={116}:
                    matches.append(device);device=None
            except OSError:pass
            finally:
                if device is not None:device.close()
        if len(matches)!=1:raise OSError('Je nutné právě jedno dostupné zařízení pwr_button s pouze KEY_POWER.')
        return matches.pop()
    finally:
        for device in matches:device.close()


def watch():
    device=find_button()
    try:
        device.grab()
        decoder=ShortPress()
        print('READY',flush=True)
        while True:
            ready,_,_=select.select([device.fd,sys.stdin.fileno()],[],[])
            # Check EOF before events so a dead GUI can never leave a grab alive.
            if sys.stdin.fileno() in ready:
                if not sys.stdin.buffer.read1(1024):return
            if device.fd in ready:
                try:
                    for event in device.read():
                        if decoder.feed(event.type,event.code,event.value,event.timestamp()):
                            print('TOGGLE',flush=True)
                except BlockingIOError:pass
    finally:device.close()


if __name__=='__main__':
    try:watch()
    except (OSError,ImportError) as error:
        print('PWR: '+str(error),file=sys.stderr);raise SystemExit(2)
