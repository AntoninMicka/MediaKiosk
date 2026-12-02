"""User-initiated control of HTML media, including media in child frames."""
import json
from PySide6.QtCore import QObject,QTimer

WORLD=1  # Isolated ApplicationWorld; no access to stream bytes or DRM keys.
ACTIONS={165:'previous',168:'rewind',164:'toggle',166:'stop',208:'forward',163:'next'}
SELECT=r'''const players=[...document.querySelectorAll('video,audio')].filter(v=>v.readyState>0);
players.sort((a,b)=>{const score=v=>{const r=v.getBoundingClientRect();return (!v.paused?1e9:0)+r.width*r.height;};return score(b)-score(a);});
const v=players[0];'''
PROBE='(()=>{'+SELECT+'''if(!v)return JSON.stringify({found:false});
const r=v.getBoundingClientRect();return JSON.stringify({found:true,score:(!v.paused?1e9:0)+r.width*r.height});})()'''


def action_script(action,ticket):
    if action not in ACTIONS.values():raise ValueError('Neznámá webová media akce.')
    return '(()=>{'+SELECT+'const action='+json.dumps(action)+';const ticket='+json.dumps(ticket)+r''';
const states=globalThis.__mediakioskMedia||(globalThis.__mediakioskMedia={});
const done=text=>{states[ticket]=text;};
states[ticket]=null;
if(!v){done('Na stránce není připravený přehrávač.');return;}
try {
 if(action==='toggle'){
   if(v.paused)Promise.resolve(v.play()).then(()=>done('Přehrávání spuštěno.')).catch(e=>done('Přehrávač odmítl spuštění: '+e.message));
   else {v.pause();done('Pozastaveno.');}
 } else if(action==='stop'){v.pause();if(v.seekable.length)v.currentTime=v.seekable.start(0);done('Zastaveno.');}
 else if(action==='rewind'||action==='forward'){
   if(!v.seekable.length){done('Tento stream nyní nepovoluje posun.');return;}
   const start=v.seekable.start(0),end=v.seekable.end(v.seekable.length-1);
   v.currentTime=Math.max(start,Math.min(end,v.currentTime+(action==='forward'?10:-10)));done('Posun o 10 sekund.');
 } else if(action==='next'||action==='previous'){
   if(!/(^|\.)youtube\.com$/.test(location.hostname)){done('Další/předchozí položku tato služba přes tento ovladač nepodporuje.');return;}
   const control=document.querySelector(action==='next'?'.ytp-next-button':'.ytp-prev-button');
   if(!control||control.disabled||control.getAttribute('aria-disabled')==='true'||!control.getClientRects().length){done('Další/předchozí video není dostupné.');return;}
   control.click();done('Požadavek na další/předchozí video odeslán.');
 }
} catch(e){done('Přehrávač odmítl příkaz: '+e.message);}
})()'''


class WebMediaController(QObject):
    def __init__(self,page,parent=None):
        super().__init__(parent); self.page=page; self.generation=0
    def run(self,code,callback,allowed=lambda:True):
        if code not in ACTIONS:raise ValueError('Neznámá multimediální klávesa.')
        self.generation+=1; generation=self.generation
        frames=[]
        def visit(frame):
            frames.append(frame)
            for child in frame.children():visit(child)
        visit(self.page.mainFrame())
        replies=[]; pending=len(frames); dispatched=False
        def valid():return self.generation==generation and allowed()
        def dispatch():
            nonlocal dispatched
            if dispatched or not valid():return
            dispatched=True
            candidates=[(score,frame) for score,frame in replies if score is not None]
            if not candidates:callback('Na stránce není dostupný přehrávač.'); return
            frame=max(candidates,key=lambda item:item[0])[1]
            ticket=str(generation)
            frame.runJavaScript(action_script(ACTIONS[code],ticket),WORLD)
            def poll(attempt=0):
                if not valid():return
                def response(value):
                    if not valid():return
                    if isinstance(value,str) and value:
                        callback(value)
                        frame.runJavaScript('delete globalThis.__mediakioskMedia['+json.dumps(ticket)+']',WORLD)
                    elif attempt<30:QTimer.singleShot(100,lambda:poll(attempt+1))
                    else:callback('Přehrávač nepotvrdil provedení příkazu.')
                frame.runJavaScript('globalThis.__mediakioskMedia?.['+json.dumps(ticket)+']',WORLD,response)
            QTimer.singleShot(100,poll)
        def received(frame,value):
            nonlocal pending
            if not valid() or dispatched:return
            try:data=json.loads(value)
            except (TypeError,ValueError):data={}
            replies.append((data.get('score') if data.get('found') else None,frame))
            pending-=1
            if pending==0:dispatch()
        for frame in frames:frame.runJavaScript(PROBE,WORLD,lambda value,frame=frame:received(frame,value))
        QTimer.singleShot(1500,dispatch)
