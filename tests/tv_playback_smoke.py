#!/usr/bin/python3
"""Opt-in native test: generated HEVC/AAC-LATM, HTTP/Digest relay, OpenGL, two windows.

Uses null audio, mock Tvheadend and a temporary Xvfb; no physical hardware or music.
Run from the repository with python3 -m tests.tv_playback_smoke --help.
"""
import argparse
from contextlib import nullcontext
import json
import os
from pathlib import Path
import select
import subprocess
import tempfile
import threading
import time
from unittest.mock import patch
from urllib.parse import urlsplit


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--xvfb',default='Xvfb')
    parser.add_argument('--qt-bindings-dir',type=Path,help='Optional unpacked PySide6 modules for this test process only')
    parser.add_argument('--rapid-switches',type=int,default=0,help='Additional rapid TV/radio switches')
    parser.add_argument('--switch-interval-ms',type=int,default=80)
    parser.add_argument('--exercise-pi-fence-workaround',action='store_true',help='Simulate Pi renderer identity; requires desktop GL <3.2')
    parser.add_argument('--soak-seconds',type=int,default=0,help='Continuous final video playback, 0..600 seconds')
    parser.add_argument('--output',type=Path,default=Path('/tmp/mediakiosk-tv-smoke'))
    args=parser.parse_args()
    import faulthandler
    faulthandler.enable(all_threads=True)
    if not 0 <= args.rapid_switches <= 500 or not 20 <= args.switch_interval_ms <= 5000:
        parser.error('Invalid rapid switch count or interval')
    if not 0 <= args.soak_seconds <= 600:parser.error('Invalid soak duration')
    args.output.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='mediakiosk-tv-smoke-') as d:
        work=Path(d)
        for name,video in [('video',True),('radio',False)]:
            inputs=(['-f','lavfi','-i','testsrc2=size=320x180:rate=25'] if video else [])
            encoding=(['-c:v','libx265','-preset','ultrafast','-x265-params','log-level=error:pools=1'] if video else [])
            subprocess.run(['ffmpeg','-hide_banner','-loglevel','error',*inputs,
                            '-f','lavfi','-i','anullsrc=r=48000:cl=stereo','-t',str(max(10,args.soak_seconds+10)),*encoding,
                            '-c:a','aac','-mpegts_flags','+latm','-f','mpegts',str(work/(name+'.ts'))],check=True)
        log=(work/'xvfb.log').open('w')
        x=None
        try:
            x=subprocess.Popen([args.xvfb,'-displayfd','1','-nolisten','tcp','-screen','0','1280x720x24','-ac'],stdout=subprocess.PIPE,stderr=log)
            if not select.select([x.stdout],[],[],10)[0]:raise RuntimeError('Xvfb start timed out')
            display=x.stdout.readline().decode().strip()
            if not display:raise RuntimeError('Xvfb failed')
            os.environ['DISPLAY']=':'+display;os.environ['QT_QPA_PLATFORM']='xcb'
            import PySide6
            if args.qt_bindings_dir:PySide6.__path__.append(str(args.qt_bindings_dir))
            from PySide6.QtCore import QCoreApplication,Qt,QTimer
            from PySide6.QtWidgets import QApplication,QWidget,QVBoxLayout
            from mediakiosk.live_tv import LiveTvPage,LiveTvControls
            from tests.test_tvheadend import server,A,B
            QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts)
            app=QApplication([])
            stopping=threading.Event()
            def route(request):
                path=urlsplit(request.path).path
                if path=='/api/channel/grid':
                    request.reply({'entries':[{'uuid':A,'name':'Generated TV'},{'uuid':B,'name':'Generated radio'}]})
                elif path=='/api/profile/list':request.reply({'entries':[{'key':'pass','val':'pass'}]})
                elif path.startswith('/api/epg/'):
                    now=int(time.time());request.reply({'entries':[{'eventId':1,'channelUuid':A,'title':'Generated test pattern','start':now-60,'stop':now+3600}]})
                else:
                    file=work/('radio.ts' if path.endswith(B) else 'video.ts')
                    request.send_response(200);request.send_header('Content-Type','video/mp2t');request.end_headers()
                    try:
                        with file.open('rb') as stream:
                            while data:=stream.read(188*16):
                                request.wfile.write(data);request.wfile.flush();time.sleep(.002)
                        while not stopping.wait(.05):
                            # Keep a live response open; periodic null TS packets also detect close.
                            request.wfile.write(b'\x47\x1f\xff\x10'+b'\xff'*184);request.wfile.flush()
                    except (BrokenPipeError,ConnectionResetError):pass
            report={'audio_output':'null','physical_hardware_tested':False,
                    'simulated_pi_renderer':args.exercise_pi_fence_workaround, 'soak_seconds':args.soak_seconds}
            from mediakiosk.gl_context import pi_fence_workaround
            simulated_renderer=patch('mediakiosk.tv_player.renderer_name',return_value='V3D test fixture') if args.exercise_pi_fence_workaround else nullcontext()
            errors=[]
            with simulated_renderer, server(route,'digest') as (url,calls),patch.dict(os.environ,{'MEDIAKIOSK_TVH_USERNAME':'kiosk-test','MEDIAKIOSK_TVH_PASSWORD':'not-a-real-password'}),patch('mediakiosk.tv_player.native_audio_device',return_value='null'):
                local=QWidget();ll=QVBoxLayout(local);local.resize(900,600)
                tv=QWidget();tl=QVBoxLayout(tv);tv.resize(1100,650)
                page=LiveTvPage({'id':'tv'});ll.addWidget(page)
                remote=LiveTvControls(model=page.selection);ll.addWidget(remote);remote.hide()
                page.connect_backend({'url':url,'timeout':4,'retries':0},{})
                if page.service is None:raise RuntimeError('TV dependencies unavailable')
                service=page.service
                service.handoff.acquire=lambda callback:callback('')
                page.activate();local.show()
                stage=[0];after=[time.monotonic()];began=time.monotonic();switches=[0]
                fd_samples=[]
                def finish():
                    service.deactivate()
                    assert service.relay.reply is None and not service.wanted
                    report['fd_samples']=fd_samples
                    if len(fd_samples)>5 and max(fd_samples[5:])-min(fd_samples[5:])>16:
                        raise RuntimeError('Descriptor count grew during steady playback')
                    report['stream_released']=True
                    report['rapid_switches']=switches[0]
                    app.quit()
                def advance():
                    try:
                        elapsed=time.monotonic()-after[0]
                        if time.monotonic()-began>20+args.soak_seconds+args.rapid_switches*args.switch_interval_ms/1000:raise RuntimeError('Native playback test timed out: '+page.selection.status)
                        if page.selection.state=='error':raise RuntimeError(page.selection.status)
                        if stage[0]==0 and service.ready and page.selection.channels:
                            page.selection.select(next(i for i,c in enumerate(page.selection.channels) if c['id']==A));stage[0]=1
                        elif stage[0]==1 and page.selection.state=='playing' and service.player.video_frames>=8:
                            core=service.player.core
                            report.update(video_codec=core.text('video-codec'),audio_codec=core.text('audio-codec'),
                                          video_size=[core.number('video-params/w'),core.number('video-params/h')])
                            page.show_controls(True);local.grab().save(str(args.output/'local.png'))
                            tl.addWidget(page);remote.show();tv.show();page.set_external(True)
                            stage[0]=2;after[0]=time.monotonic()
                        elif stage[0]==2 and elapsed>.8:
                            tv.grab().save(str(args.output/'tv.png'))
                            page.selection.select(next(i for i,c in enumerate(page.selection.channels) if c['id']==B));stage[0]=3
                        elif stage[0]==3 and page.selection.state=='playing' and not service.has_video:
                            report['audio_only_playing']=True
                            ll.addWidget(page);remote.hide();page.set_external(False);tv.hide()
                            page.selection.select(next(i for i,c in enumerate(page.selection.channels) if c['id']==A));stage[0]=4
                        elif stage[0]==4 and page.selection.state=='playing' and service.has_video:
                            report['return_to_video']=True
                            if args.rapid_switches:
                                stage[0]=5;after[0]=time.monotonic()
                            else:stage[0]=7;after[0]=time.monotonic()
                        elif stage[0]==5 and elapsed>=args.switch_interval_ms/1000:
                            if switches[0]<args.rapid_switches:
                                target=B if switches[0]%2==0 else A
                                page.selection.select(next(i for i,c in enumerate(page.selection.channels) if c['id']==target))
                                switches[0]+=1;after[0]=time.monotonic()
                            else:
                                page.selection.select(next(i for i,c in enumerate(page.selection.channels) if c['id']==A))
                                stage[0]=6
                        elif stage[0]==6 and page.selection.state=='playing' and service.has_video and service.player.video_frames>=8:
                            stage[0]=7;after[0]=time.monotonic()
                        elif stage[0]==7:
                            if args.exercise_pi_fence_workaround and not pi_fence_workaround(service.player.context(),'V3D test fixture'):
                                raise RuntimeError('Test requires MESA_GL_VERSION_OVERRIDE=3.1')
                            if len(fd_samples)<=int(elapsed):fd_samples.append(len(os.listdir('/proc/self/fd')))
                            if elapsed>=args.soak_seconds:finish()
                    except Exception as exc:
                        report['stage']=stage[0]
                        report['player_properties']={k:v for k,v in service.player.core.properties.items() if k != 'path'} if service.player.core else {}
                        report['video_frames']=service.player.video_frames
                        errors.append(str(exc));app.quit()
                timer=QTimer();timer.setInterval(50);timer.timeout.connect(advance);timer.start()
                try:app.exec()
                finally:
                    timer.stop();service.shutdown();local.close();tv.close();app.processEvents();stopping.set()
                report['errors']=errors
                report['http_requests']=len(calls)
                (args.output/'report.json').write_text(json.dumps(report,indent=2)+'\n')
                if errors:raise RuntimeError('; '.join(errors))
                assert 'hevc' in report['video_codec'].lower() and 'aac' in report['audio_codec'].lower()
                print(json.dumps(report,indent=2))
        finally:
            if x:x.terminate();x.wait(timeout=5)
            log.close()


if __name__=='__main__':main()
