import ctypes as C
from collections import deque
import errno
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtCore import QEvent,Qt,QTimer
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication,QWidget,QLineEdit,QPushButton,QVBoxLayout,QDialog
from mediakiosk.cec import cec_arguments
from mediakiosk.cec_input import (CecInput,CecKeyDecoder,CecMessage,LogicalAddresses,
    GET_ADDRESSES,SET_MODE,RECEIVE,TRANSMIT,GET_EVENT)
from mediakiosk.remote_input import RemoteInputRouter


class CecProtocolTests(unittest.TestCase):
    def test_press_release_and_bounded_repeat(self):
        d=CecKeyDecoder()
        self.assertEqual(d.feed(bytes([0x04,0x44,0]),16,1),('activate',False))
        self.assertIsNone(d.feed(bytes([0x04,0x44,0]),16,1.3))
        self.assertIsNone(d.feed(bytes([0x04,0x45]),16,1.4))
        self.assertEqual(d.feed(bytes([0x04,0x44,0]),16,1.5),('activate',False))
        self.assertEqual(d.feed(bytes([0x04,0x44,1]),16,2),('up',False))
        self.assertIsNone(d.feed(bytes([0x04,0x44,1]),16,2.1))
        self.assertEqual(d.feed(bytes([0x04,0x44,1]),16,2.3),('up',True))
        self.assertEqual(d.feed(bytes([0x04,0x44,1]),16,3.2),('up',False))

    def test_wrong_address_source_power_and_malformed_messages_do_nothing(self):
        d=CecKeyDecoder()
        for p in (b'',b'\x04',b'\x0f\x44\x01',b'\x05\x44\x01',
                  b'\x14\x44\x01',b'\x04\x36',b'\x04\x44\x40',
                  b'\x04\x44',b'\x04\x44\x01\x02'):
            self.assertIsNone(d.feed(p,16,1))

    def test_preparation_does_not_send_power_or_active_source_and_blocks_duplicate_kernel_keys(self):
        args=cec_arguments('/dev/cec1','prepare',receive_keys=True)
        self.assertIn('--no-rc-passthrough',args)
        self.assertFalse(any('view-on' in x or 'active-source' in x or 'standby' in x for x in args))
        self.assertNotIn('--no-rc-passthrough',cec_arguments('/dev/cec1','prepare'))
        self.assertIn('--no-rc-passthrough',cec_arguments('/dev/cec1','on',receive_keys=True))

    @unittest.skipUnless(shutil.which('cc') and Path('/usr/include/linux/cec.h').exists(),'Linux CEC headers/compiler unavailable')
    def test_native_linux_abi_sizes_and_ioctl_numbers(self):
        source='''#include <stdio.h>
#include <sys/ioctl.h>
#include <linux/cec.h>
int main(void) { printf("%zu %zu %zu %lu %lu %lu %lu %lu\\n",sizeof(struct cec_msg),sizeof(struct cec_log_addrs),sizeof(struct cec_event),(unsigned long)CEC_ADAP_G_LOG_ADDRS,(unsigned long)CEC_S_MODE,(unsigned long)CEC_RECEIVE,(unsigned long)CEC_TRANSMIT,(unsigned long)CEC_DQEVENT); }
'''
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'abi.c';p.write_text(source);exe=Path(d)/'abi'
            subprocess.run(['cc',str(p),'-o',str(exe)],check=True,capture_output=True)
            actual=list(map(int,subprocess.check_output([str(exe)]).split()))
        self.assertEqual(actual,[C.sizeof(CecMessage),C.sizeof(LogicalAddresses),80,
                                 GET_ADDRESSES,SET_MODE,RECEIVE,TRANSMIT,GET_EVENT])


class CecReceiverTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.reader,self.writer=os.pipe()
        self.rx=deque();self.events=deque();self.calls=[]
        self.addresses=LogicalAddresses();self.addresses.count=1;self.addresses.mask=16;self.addresses.primary[0]=4
        self.receiver=CecInput({})
        self.open_patch=patch('mediakiosk.cec_input.os.open',side_effect=lambda *a:os.dup(self.reader));self.open_patch.start()
        self.ioctl_patch=patch('mediakiosk.cec_input.fcntl.ioctl',side_effect=self.ioctl);self.ioctl_patch.start()
        self.keys=[];self.receiver.key.connect(lambda action,repeat:self.keys.append((action,repeat)))
        self.receiver.configure({'device':'/dev/cec0','receiveKeys':True});self.receiver.ensure()

    def tearDown(self):
        self.receiver.stop();self.open_patch.stop();self.ioctl_patch.stop();os.close(self.writer);os.close(self.reader)
        self.app.processEvents()

    def ioctl(self,fd,number,buffer,mutate=True):
        self.calls.append((number,bytes(buffer)))
        if number==GET_ADDRESSES:buffer[:]=bytes(self.addresses)
        elif number==RECEIVE:
            if not self.rx:raise BlockingIOError(errno.EAGAIN,'empty')
            value=self.rx.popleft()
            if isinstance(value,Exception):raise value
            os.read(self.reader,1);buffer[:]=bytes(value)
        elif number==GET_EVENT:
            if not self.events:raise BlockingIOError(errno.EAGAIN,'empty')
            buffer[:]=self.events.popleft()
        return 0

    def queue(self,payload,age=0,rx=1,tx=0):
        msg=CecMessage();msg.rx_ts=int((time.monotonic()-age)*1e9)
        msg.length=len(payload);msg.data[:len(payload)]=payload;msg.rx_status=rx;msg.tx_status=tx
        self.rx.append(msg);os.write(self.writer,b'x')

    def test_nonblocking_follower_delivers_real_qt_notification_and_closes_descriptor(self):
        self.assertIn((SET_MODE,struct.pack('=I',0x11)),self.calls)
        self.queue([4,0x44,1]);self.app.processEvents()
        self.assertEqual(self.keys,[('up',False)])
        fd=self.receiver.fd;self.receiver.stop()
        with self.assertRaises(OSError):os.fstat(fd)
        self.assertFalse(self.receiver.retry.isActive())

    def test_echo_old_frames_events_and_disconnect(self):
        self.queue([4,0x44,0],age=3);self.queue([4,0x44,0],rx=0,tx=1)
        self.receiver.read();self.assertEqual(self.keys,[])
        self.queue([4,0x44,0]);self.receiver.read();self.assertEqual(self.keys,[('activate',False)])
        event=bytearray(80);struct.pack_into('=II',event,8,2,0);self.events.append(event)
        self.receiver.events();self.queue([4,0x44,0]);self.receiver.read()
        self.assertEqual(len(self.keys),2)
        self.rx.append(OSError(errno.ENODEV,'disconnected'));self.receiver.read()
        self.assertIsNone(self.receiver.fd);self.assertTrue(self.receiver.retry.isActive())

    def test_reconfiguration_inside_key_handler_discards_old_adapter_queue(self):
        self.receiver.key.connect(lambda *args:self.receiver.configure({}))
        self.queue([4,0x44,1]);self.queue([4,0x44,2]);self.receiver.read()
        self.assertEqual(self.keys,[('up',False)])
        self.assertIsNone(self.receiver.fd)

    def test_repeated_reconfiguration_does_not_accumulate_descriptors(self):
        before=len(os.listdir('/proc/self/fd'))
        for _ in range(25):
            self.receiver.configure({'device':'/dev/cec0','receiveKeys':True})
            self.receiver.ensure();self.app.processEvents()
        self.assertLessEqual(len(os.listdir('/proc/self/fd')),before)

    def test_menu_query_only_replies_to_tv_and_never_switches_source(self):
        self.queue([4,0x8d,2]);self.receiver.read()
        replies=[CecMessage.from_buffer_copy(b) for n,b in self.calls if n==TRANSMIT]
        self.assertEqual([bytes(m.data[:m.length]) for m in replies],[bytes([0x40,0x8e,0])])
        self.assertEqual(self.keys,[])

    def test_rc_reenabled_by_another_client_suspends_dispatch_before_preparing(self):
        self.addresses.flags=2
        with patch.object(self.receiver.preparer,'run') as prepare:
            self.queue([4,0x44,1]);self.receiver.read()
            self.assertEqual(self.keys,[])
            self.assertIsNone(self.receiver.fd)
            prepare.assert_called_once_with('/dev/cec0','prepare')


class CecQtRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])

    def setUp(self):
        self.window=QWidget();layout=QVBoxLayout(self.window)
        self.button=QPushButton('Activate',self.window);layout.addWidget(self.button)
        self.editor=QLineEdit(self.window);layout.addWidget(self.editor)
        self.actions=[]
        def native(action):
            focus=QApplication.focusWidget()
            if action=='activate' and isinstance(focus,QPushButton):focus.click();return True
            return False
        self.router=RemoteInputRouter(self.window,self.actions.append,{'enabled':False},native)
        self.window.show();self.window.activateWindow();self.button.setFocus();self.app.processEvents()

    def tearDown(self):self.router.stop();self.window.close();self.app.processEvents()

    def test_cec_works_independently_of_dobe_bindings_and_preserves_editing(self):
        clicks=[];self.button.clicked.connect(lambda:clicks.append(True))
        self.router.inject('activate');self.assertEqual(clicks,[True])
        self.router.configure({'enabled':False,'bindings':{'F1':'stop'}})
        self.router.inject('play_pause');self.assertEqual(self.actions,['play_pause'])
        self.editor.setText('abc');self.editor.setFocus();self.editor.setCursorPosition(2)
        self.router.inject('left');self.assertEqual(self.editor.cursorPosition(),1)
        self.router.inject('home');self.assertEqual(self.editor.text(),'abc')
        self.router.inject('stop');self.assertEqual(self.actions,['play_pause'])

    def test_cec_uses_tv_commands_even_when_local_editor_has_focus(self):
        tv_actions=[]
        self.window.tv_remote_key=tv_actions.append
        self.editor.setText('abc');self.editor.setFocus();self.editor.setCursorPosition(2)
        self.assertTrue(self.router.inject('left'))
        self.assertEqual(tv_actions,['left'])
        self.assertEqual(self.editor.cursorPosition(),2)
        self.assertTrue(self.router.inject('home'))
        self.assertEqual(tv_actions,['left','home'])
        self.assertEqual(self.actions,[])

    def test_nested_modal_loop_does_not_override_keyboard_or_other_cec_keys(self):
        result=[]
        def open_dialog():
            dialog=QDialog(self.window);entry=QLineEdit('abc',dialog);entry.setFocus()
            def check():
                entry.setFocus();entry.setCursorPosition(3)
                self.router.inject('left')
                result.append(entry.cursorPosition())
                QApplication.sendEvent(entry,QKeyEvent(QEvent.Type.KeyPress,Qt.Key.Key_Backspace,Qt.KeyboardModifier.NoModifier))
                result.append(entry.text());dialog.accept()
            QTimer.singleShot(20,check);dialog.exec()
        self.button.clicked.connect(open_dialog)
        self.router.inject('activate')
        self.assertEqual(result,[2,'ac']);self.assertEqual(self.actions,[])

    def test_channel_actions_use_existing_live_tv_and_shared_master_audio(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from mediakiosk.window import MainWindow
        from mediakiosk.live_tv import LiveTvPage
        window=SimpleNamespace(current=Mock(spec=LiveTvPage),media_command=Mock(),
                               step_volume=Mock(),audio=Mock())
        MainWindow.remote_action(window,'channel_up')
        window.media_command.assert_called_once_with(163,local=True)
        MainWindow.remote_action(window,'volume_down');window.step_volume.assert_called_once_with(-5)
        MainWindow.remote_action(window,'mute');window.audio.toggle_mute.assert_called_once()
        window.current=object();window.media_command.reset_mock()
        MainWindow.remote_action(window,'channel_down');window.media_command.assert_not_called()

    def test_foreign_foreground_window_never_receives_injection(self):
        foreign=QWidget();foreign.show();foreign.activateWindow();self.app.processEvents()
        self.assertFalse(self.router.inject('stop'));self.assertEqual(self.actions,[])
        foreign.close()
