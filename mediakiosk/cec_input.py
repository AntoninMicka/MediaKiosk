"""Linux CEC follower and bounded key decoding; no privileged monitor mode."""
import ctypes as C
import errno
import fcntl
import logging
import os
import re
import struct
import time
from PySide6.QtCore import QObject, QSocketNotifier, QTimer, Signal
from .cec import CecController

LOG=logging.getLogger(__name__)


class CecMessage(C.Structure):
    _fields_=[('tx_ts',C.c_uint64),('rx_ts',C.c_uint64),('length',C.c_uint32),
              ('timeout',C.c_uint32),('sequence',C.c_uint32),('flags',C.c_uint32),
              ('data',C.c_uint8*16),('reply',C.c_uint8),('rx_status',C.c_uint8),
              ('tx_status',C.c_uint8),('arb_lost',C.c_uint8),('nack',C.c_uint8),
              ('low_drive',C.c_uint8),('error',C.c_uint8)]


class LogicalAddresses(C.Structure):
    _fields_=[('addresses',C.c_uint8*4),('mask',C.c_uint16),('version',C.c_uint8),
              ('count',C.c_uint8),('vendor',C.c_uint32),('flags',C.c_uint32),
              ('osd',C.c_char*15),('primary',C.c_uint8*4),('types',C.c_uint8*4),
              ('all_types',C.c_uint8*4),('features',(C.c_uint8*12)*4)]


def ioctl_number(direction, number, size):
    # Linux generic ioctl ABI, used on the supported Raspberry Pi arm64/X11 host.
    return (direction<<30)|(size<<16)|(ord('a')<<8)|number


GET_ADDRESSES=ioctl_number(2,3,C.sizeof(LogicalAddresses))
TRANSMIT=ioctl_number(3,5,C.sizeof(CecMessage))
RECEIVE=ioctl_number(3,6,C.sizeof(CecMessage))
GET_EVENT=ioctl_number(3,7,80)
SET_MODE=ioctl_number(1,9,4)
RC_PASSTHROUGH=2

# Same semantic actions as DOBE; Power/Standby/Input are deliberately not keys.
CEC_KEYS={0x00:'activate',0x01:'up',0x02:'down',0x03:'left',0x04:'right',
          0x09:'home',0x0b:'context_menu',0x0d:'back',0x30:'channel_up',0x31:'channel_down',
          0x41:'volume_up',0x42:'volume_down',0x43:'mute',
          0x44:'play_pause',0x45:'stop',0x46:'play_pause',0x61:'play_pause',0x64:'stop'}
REPEATABLE={'up','down','left','right','volume_up','volume_down','channel_up','channel_down'}


class CecKeyDecoder:
    def __init__(self):self.reset()
    def reset(self):self.held=None;self.last_seen=0;self.last_emit=0

    def feed(self, payload, mask, now):
        if len(payload)<2:return None
        source,dest=payload[0]>>4,payload[0]&15
        # Only direct messages from the TV to one of this adapter's addresses.
        if source!=0 or dest==15 or not mask&(1<<dest):return None
        if payload[1]==0x45 and len(payload)==2:
            self.reset();return None
        if payload[1]!=0x44 or len(payload)!=3:return None
        key=payload[2];action=CEC_KEYS.get(key)
        if self.held is not None and now-self.last_seen>.7:self.reset()
        repeat=key==self.held
        self.held=key;self.last_seen=now
        if action is None:return None
        if repeat and (action not in REPEATABLE or now-self.last_emit<.15):return None
        self.last_emit=now
        return action,repeat


class CecInput(QObject):
    key=Signal(str,bool)
    status=Signal(str)
    def __init__(self, config, parent=None):
        super().__init__(parent)
        self.fd=None;self.read_notifier=self.event_notifier=None;self.epoch=0
        self.mask=0;self.decoder=CecKeyDecoder();self.message='';self.config={};self.next_prepare=0;self.unknown_keys=set()
        self.preparer=CecController(self,receive_keys=True)
        self.preparer.completed.connect(self.prepared)
        self.retry=QTimer(self);self.retry.setInterval(5000);self.retry.timeout.connect(self.ensure)
        self.configure(config)

    def report(self, message):
        if self.message==message:return
        self.message=message;LOG.info(message);self.status.emit(message)

    def configure(self, config):
        self.stop()
        self.config=dict(config);self.next_prepare=0;self.unknown_keys.clear()
        self.preparer.stopped=False
        if not config.get('receiveKeys',False):
            self.report('CEC příjem: vypnutý.');return
        if not re.fullmatch(r'/dev/cec\d+',config.get('device','')):
            self.report('CEC příjem: vyber adaptér TV.');return
        self.retry.start();QTimer.singleShot(0,self.ensure)

    def addresses(self):
        buffer=bytearray(C.sizeof(LogicalAddresses))
        fcntl.ioctl(self.fd,GET_ADDRESSES,buffer,True)
        return LogicalAddresses.from_buffer_copy(buffer)

    def ensure(self):
        if not self.retry.isActive() or self.preparer.running:return
        try:
            if self.fd is None:
                self.fd=os.open(self.config['device'],os.O_RDWR|os.O_NONBLOCK|os.O_CLOEXEC)
            addresses=self.addresses()
            if (not addresses.count or addresses.flags&RC_PASSTHROUGH or
                    addresses.primary[0]!=4):
                self.close_fd()
                if time.monotonic()<self.next_prepare:return
                self.next_prepare=time.monotonic()+5
                self.report('CEC příjem: připravuji Playback adaptér bez duplicitních kláves.')
                self.preparer.run(self.config['device'],'prepare')
                return
            if addresses.mask!=self.mask:self.decoder.reset()
            self.mask=addresses.mask
            if self.read_notifier is None:
                # Non-exclusive follower, ordinary adapter permissions suffice.
                fcntl.ioctl(self.fd,SET_MODE,struct.pack('=I',0x11))
                self.read_notifier=QSocketNotifier(self.fd,QSocketNotifier.Type.Read,self)
                self.read_notifier.activated.connect(self.read)
                self.event_notifier=QSocketNotifier(self.fd,QSocketNotifier.Type.Exception,self)
                self.event_notifier.activated.connect(self.events)
            self.report('CEC příjem: připraven na '+self.config['device']+'.' if self.mask else
                        'CEC příjem: čekám na HDMI a logickou adresu přehrávače.')
        except OSError as error:self.unavailable(error)

    def prepared(self, action, message, success):
        if not self.retry.isActive():return
        if success:QTimer.singleShot(0,self.ensure)
        else:self.report('CEC příjem: příprava adaptéru selhala; ověř oprávnění a HDMI. '+message[-500:])

    def unavailable(self, error):
        self.close_fd()
        self.report('CEC příjem není dostupný (errno='+str(error.errno)+'); ověř adaptér a oprávnění účtu.')

    def read(self,*args):
        if self.fd is None:return
        epoch=self.epoch
        try:
            # Detect reconfiguration by manual commands/other clients before dispatch.
            addresses=self.addresses()
            if addresses.flags&RC_PASSTHROUGH:
                self.close_fd();self.ensure();return
            if addresses.mask!=self.mask:self.decoder.reset()
            self.mask=addresses.mask
            for _ in range(32):
                if self.epoch!=epoch:return
                buffer=bytearray(C.sizeof(CecMessage))
                fcntl.ioctl(self.fd,RECEIVE,buffer,True)
                msg=CecMessage.from_buffer_copy(buffer)
                if not msg.rx_status&1 or msg.tx_status or not 2<=msg.length<=16:continue
                # The kernel timestamps reception using CLOCK_MONOTONIC. Old queued
                # keys must not be replayed after the GUI has been blocked.
                now=time.monotonic()
                received=msg.rx_ts/1e9
                if not received or not 0<=now-received<=1:
                    self.decoder.reset();continue
                payload=bytes(msg.data[:msg.length])
                if (len(payload)==3 and payload[0]>>4==0 and payload[0]&15!=15 and
                        self.mask&(1<<(payload[0]&15)) and payload[1]==0x8d and payload[2]<=2):
                    # Menu Request is a direct TV request, not an unsolicited source
                    # switch. A nonblocking status reply helps TV remote forwarding.
                    reply=CecMessage();reply.length=3
                    reply.data[:3]=[(payload[0]&15)<<4,0x8e,1 if payload[2]==1 else 0]
                    fcntl.ioctl(self.fd,TRANSMIT,bytearray(bytes(reply)),True)
                    if payload[2]==0:self.key.emit('home',False)
                    continue
                if (len(payload)==3 and payload[0]>>4==0 and payload[0]&15!=15 and
                        self.mask&(1<<(payload[0]&15)) and payload[1]==0x44 and
                        payload[2] not in CEC_KEYS and not 0x20<=payload[2]<=0x29 and
                        payload[2] not in self.unknown_keys):
                    # No digit-by-digit logging while a user could be entering a PIN.
                    self.unknown_keys.add(payload[2])
                    LOG.info('CEC: nepodporované tlačítko 0x%02x',payload[2])
                decoded=self.decoder.feed(payload,self.mask,received)
                if decoded:
                    action,repeat=decoded
                    if not repeat:LOG.info('CEC tlačítko: %s',action)
                    if not repeat:self.status.emit('CEC: přijaté tlačítko '+action)
                    self.key.emit(action,repeat)
        except BlockingIOError:pass
        except OSError as error:
            if self.epoch==epoch and error.errno!=errno.EINTR:self.unavailable(error)

    def events(self,*args):
        if self.fd is None:return
        try:
            for _ in range(16):
                buffer=bytearray(80);fcntl.ioctl(self.fd,GET_EVENT,buffer,True)
                event,flags=struct.unpack_from('=II',buffer,8)
                if event in (1,2) or flags&2:self.decoder.reset()
                if event==1:self.mask=struct.unpack_from('=H',buffer,18)[0]
        except BlockingIOError:pass
        except OSError as error:self.unavailable(error)

    def close_fd(self):
        self.epoch+=1
        for name in ('read_notifier','event_notifier'):
            notifier=getattr(self,name)
            if notifier:notifier.setEnabled(False);notifier.deleteLater();setattr(self,name,None)
        if self.fd is not None:os.close(self.fd);self.fd=None
        self.mask=0;self.decoder.reset()

    def stop(self):
        self.retry.stop();self.preparer.stop();self.close_fd()
