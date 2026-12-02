import json
from pathlib import Path
import shutil
import subprocess
import unittest
from unittest.mock import patch,Mock
from types import SimpleNamespace
try:
    from mediakiosk.web_media import action_script,PROBE,WebMediaController
    QT=True
except ImportError:QT=False


@unittest.skipUnless(QT,'Qt unavailable')
class WebMediaTests(unittest.TestCase):
    def test_real_scripts_control_video_and_report_play_rejection(self):
        if not shutil.which('node'):self.skipTest('Node unavailable')
        scripts={a:action_script(a,a) for a in ('toggle','stop','rewind','forward','next')}
        harness='''const assert=require('assert');
const v={readyState:4,paused:false,currentTime:20,
getBoundingClientRect:()=>({width:1920,height:1080}),
seekable:{length:1,start:()=>0,end:()=>100},
pause(){this.paused=true;},play(){this.paused=false;return Promise.resolve();}};
global.document={querySelectorAll:()=>[v],querySelector:()=>null};
global.location={hostname:'www.hbomax.com'};
const scripts='''+json.dumps(scripts)+''';
(async()=>{
assert(JSON.parse(eval('''+json.dumps(PROBE)+''')).found);
eval(scripts.toggle);assert(v.paused);
eval(scripts.forward);assert.equal(v.currentTime,30);
eval(scripts.rewind);assert.equal(v.currentTime,20);
eval(scripts.stop);assert(v.paused);assert.equal(v.currentTime,0);
eval(scripts.next);assert(globalThis.__mediakioskMedia.next.includes('nepodporuje'));
let nextClicked=false;location.hostname='www.youtube.com';document.querySelector=()=>({disabled:false,getAttribute:()=>null,getClientRects:()=>[1],click:()=>nextClicked=true});eval(scripts.next);assert(nextClicked);
v.play=()=>Promise.reject(new Error('site rejection'));eval(scripts.toggle);
await new Promise(r=>setImmediate(r));assert(globalThis.__mediakioskMedia.toggle.includes('site rejection'));
})();'''
        result=subprocess.run(['node','-e',harness],capture_output=True,text=True)
        self.assertEqual(result.returncode,0,result.stderr)

    def test_frame_discovery_selects_one_player_and_does_not_inject_system_keys(self):
        class Frame:
            def __init__(self,score,children=()):self.score=score; self.items=children; self.actions=[]
            def children(self):return self.items
            def runJavaScript(self,script,world,callback=None):
                if script==PROBE:callback(json.dumps({'found':True,'score':self.score}))
                else:self.actions.append(script)
        child=Frame(1000); main=Frame(10,[child])
        controller=WebMediaController(SimpleNamespace(mainFrame=lambda:main))
        with patch('mediakiosk.web_media.QTimer',SimpleNamespace(singleShot=lambda *args:None)):
            controller.run(164,lambda text:None)
        self.assertEqual(len(child.actions),1); self.assertEqual(main.actions,[])
        self.assertIn('toggle',child.actions[0])

    def test_parked_page_cannot_receive_delayed_media_command(self):
        frame=SimpleNamespace(children=lambda:[],runJavaScript=lambda *args:None)
        controller=WebMediaController(SimpleNamespace(mainFrame=lambda:frame))
        with patch('mediakiosk.web_media.QTimer',SimpleNamespace(singleShot=Mock())) as timer:
            controller.run(164,lambda text:None,allowed=lambda:False)
            timer.singleShot.call_args.args[1]()  # expire discovery; action remains blocked
