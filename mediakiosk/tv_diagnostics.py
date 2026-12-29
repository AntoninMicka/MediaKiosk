"""Read-only channel metadata diagnostics; no stream, tuner or admin API access."""
from PySide6.QtCore import QCoreApplication,QEventLoop,QTimer
from .tvheadend import TvheadendClient,error_text
from .tvh_config import parse_channels


def channel_report(config, timeout_ms=30000):
    # Keep an owning reference if invoked from the SSH diagnostics CLI.
    app=QCoreApplication.instance() or QCoreApplication([])
    client=TvheadendClient(config)
    loop=QEventLoop()
    results={}
    endpoints={'list':'/api/channel/list','grid':'/api/channel/grid'}
    def received(name,entries,status):
        channels=[] if status else parse_channels(entries)
        results[name]={'status':'unavailable' if status else 'ok','http_status':status or 200,
                       'message':error_text(status) if status else '',
                       'records':None if status else len(entries),
                       'channels':[{'id':c['id'],'name':c['name'],'number':c['number']} for c in channels]}
        if len(results)==len(endpoints):loop.quit()
    timer=QTimer();timer.setSingleShot(True);timer.timeout.connect(loop.quit)
    try:
        for name,path in endpoints.items():
            client.paged(name,path,{},lambda rows,status,name=name:received(name,rows,status))
        timer.start(timeout_ms)
        if len(results)<len(endpoints):loop.exec()
    finally:
        timer.stop();client.shutdown()
    for name in endpoints:
        results.setdefault(name,{'status':'unavailable','http_status':None,'message':'Vypršel čas diagnostiky.',
                                 'records':None,'channels':[]})
    listed={c['id'] for c in results['list']['channels']}
    detailed={c['id'] for c in results['grid']['channels']}
    comparable=all(result['status']=='ok' for result in results.values())
    return {'apis':results,'only_in_list':sorted(listed-detailed) if comparable else None,
            'only_in_grid':sorted(detailed-listed) if comparable else None,
            'note':'Pouze stanice dostupné aktuálnímu účtu Tvheadendu; diagnostika neladí multiplexy ani nespouští stream.'}
