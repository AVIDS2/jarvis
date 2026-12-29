"""Finite, isolated process-level reexec test. Uses no production ports or credentials."""
from pathlib import Path
import os
import sys
import asyncio
import threading
import http.client
from urllib.parse import urlencode
import tempfile

def exercise():
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
    import mobile
    stage=os.environ.get('JARVIS_GATEWAY_TEST_ROOT')
    root=Path(stage)
    if not (root/'fixture').exists():raise ValueError()
    mobile.STATE=root
    mobile.GRANTS=root/'grants.json'
    mobile.board_online=False
    mobile.monitor=mobile.reconcile=lambda:None
    mobile.supervise=lambda stop,log:stop.wait(12)
    mobile.terminal.STATE=root  # Exercise the real poller against an isolated grant directory.
    start=asyncio.start_server
    async def local(handler,host,port,**kw):
        return await start(handler,'127.0.0.1',0,**kw)
    asyncio.start_server=local
    panel=mobile.ThreadingHTTPServer
    mobile.__file__=__file__ # re-enter this isolated fixture, never the production entry point
    def test(server):
        host,port=server.server_address
        client=http.client.HTTPConnection(host,port,timeout=4)
        client.request('GET','/')
        r=client.getresponse()
        assert r.status==200 and b'/restart' in r.read()
        assert mobile.GRANTS.read_text()=='{"test":{"id":"dummy","voice":false}}'
        state=root/'first'
        if state.exists():
            assert state.read_text()==mobile.pin
            print('PASS: HTTP available after reexec, TLS identity and synthetic grant preserved',flush=True)
            os._exit(0)
        state.write_text(mobile.pin)
        client.request('POST','/restart',urlencode(dict(csrf=mobile.CSRF,confirm='restart')),dict(Origin=mobile.ORIGIN))
        r=client.getresponse()
        assert r.status==200 and b'href="/"' in r.read()
    def open_panel(address,handler):
        srv=panel(('127.0.0.1',0),handler)
        mobile.ORIGIN='http://127.0.0.1:'+str(srv.server_address[1])
        threading.Thread(target=test,args=(srv,),daemon=True).start()
        return srv
    mobile.ThreadingHTTPServer=open_panel
    timer=threading.Timer(14,lambda:os._exit(2))
    timer.daemon=True
    timer.start()
    mobile.run_gateway()

if __name__=='__main__':
    if os.environ.get('JARVIS_GATEWAY_TEST_ROOT'):exercise()
    else:
        import subprocess
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            (root/'fixture').touch()
            (root/'grants.json').write_text('{"test":{"id":"dummy","voice":false}}')
            result=subprocess.run([sys.executable,'-B',__file__],env=dict(os.environ,JARVIS_GATEWAY_TEST_ROOT=tmp),
                                  capture_output=True,text=True,timeout=34)
            print(result.stdout,result.stderr)
            assert 'PASS: HTTP' in result.stdout and result.returncode==0
