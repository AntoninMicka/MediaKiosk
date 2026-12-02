"""Balanced virtual input. Device injection is enabled only with a verified target."""
class InputManager:
    def __init__(self, focus, device=None, pointer=None, motion=None):
        self.focus = focus
        self.pointer = pointer or focus
        self.motion = motion
        self.device = device
        self.pressed = set()
        self.error = ''
        self.codes = None
        if device is None:
            try:
                from evdev import UInput, ecodes
                from evdev.uinput import UInputError
                self.codes = ecodes
                # Only advertise the keyboard/media keys and mouse buttons we use.
                # Advertising BTN_TOUCH/joystick/tablet buttons confuses input classification.
                keys = sorted({v for k,v in ecodes.ecodes.items()
                               if k.startswith('KEY_') and isinstance(v, int) and 0 < v < 256}
                              | {272,273,274})
                try:
                    self.device = UInput({ecodes.EV_KEY: keys,
                        ecodes.EV_REL: [ecodes.REL_X, ecodes.REL_Y, ecodes.REL_WHEEL, ecodes.REL_HWHEEL]},
                        name='MediaKiosk Remote')
                except UInputError as exc:
                    # evdev's verification error is NOT an OSError. Optional
                    # remote input must never prevent local kiosk startup.
                    raise OSError(str(exc)) from exc
            except (ImportError, OSError) as exc:
                self.error = f'Virtuální vstup není dostupný: {exc}. Viz README.'

    def emit(self, kind, code, value):
        if self.device is None:
            return False
        try:
            self.device.write(kind, code, value)
            self.device.syn()
            return True
        except OSError as exc:
            self.error = str(exc)
            self.close()
            return False

    def key(self, code, down):
        if not down:
            if code in self.pressed:
                self.pressed.discard(code)
                return self.emit(1, code, 0)
            return True
        if self.device is None or not (self.pointer() if code >= 272 else self.focus()):
            self.release_all()
            return False
        repeat = code in self.pressed
        self.pressed.add(code)
        return self.emit(1, code, 2 if repeat else 1)

    def relative(self, x=0, y=0, wheel=0, horizontal=0):
        if self.device is None or not self.pointer():
            self.release_all()
            return False
        if self.motion is not None and (x or y):
            if not self.motion(int(x),int(y)):return False
            x=y=0
        for code, value in ((0,x),(1,y),(8,wheel),(6,horizontal)):
            if value and not self.emit(2,code,int(value)):
                return False
        return True

    def release_all(self):
        keys = tuple(self.pressed)
        self.pressed.clear()
        for code in keys:
            self.emit(1,code,0)

    def close(self):
        device, self.device = self.device, None
        keys = tuple(self.pressed)
        self.pressed.clear()
        if device:
            try:
                for code in keys:
                    device.write(1,code,0)
                device.syn()
            except OSError:
                pass
            finally:
                device.close()
