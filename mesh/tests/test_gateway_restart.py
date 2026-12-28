"""Use loopback on an ephemeral port. Never touch the user's running service."""
import http.client
import asyncio
import socket
from contextlib import ExitStack
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import mobile


class LocalRestart(unittest.TestCase):
    def setUp(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.root=Path(root.name)
        self.server=mobile.ThreadingHTTPServer(('127.0.0.1',0),mobile.Page)
        self.url='http://127.0.0.1:'+str(self.server.server_port)
        self.flag=threading.Event()
        for key,value in dict(STATE=self.root,ORIGIN=self.url,CSRF='test-only',restart_requested=self.flag,
                              board_online=False,GRANTS=self.root/'grants.json').items():
            override=patch.object(mobile,key,value)
            override.start()
            self.addCleanup(override.stop)
        threading.Thread(target=self.server.serve_forever,args=(.02,),daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self,method='POST',origin=None,**fields):
        conn=http.client.HTTPConnection(*self.server.server_address,timeout=3)
        try:
            conn.request(method,'/restart' if method=='POST' else '/',urlencode(fields),
                         {'Origin':origin or self.url})
            response=conn.getresponse()
            return response.status,response.read().decode()
        finally:
            conn.close()

    def test_local_only_and_no_arguments(self):
        status,page=self.request('GET')
        self.assertEqual(status,200)
        self.assertIn('重启本机网关',page)
        args=dict(csrf='test-only',confirm='restart')
        self.assertEqual(self.request(origin='https://example.com',**args)[0],403)
        self.assertEqual(self.request(csrf='wrong',confirm='restart')[0],403)
        self.assertEqual(self.request(csrf='test-only')[0],400)
        self.assertEqual(self.request(extra='foo',**args)[0],400)
        with mobile.terminal.coding:
            self.assertIn('正在执行编程任务',self.request(**args)[1])
        self.assertFalse(self.flag.is_set())
        self.assertEqual(self.request(**args)[0],200)
        self.assertTrue(self.flag.is_set())
        self.assertEqual(self.request(**args)[0],409)

    def test_only_reexec_after_cleanup(self):
        async def clean():
            self.flag.set()
        with patch.object(mobile,'main',clean),patch.object(mobile.os,'execv') as execute:
            mobile.run_gateway()
            execute.assert_called_once_with(sys.executable,[sys.executable,'-B',str(Path(mobile.__file__).resolve())])
            execute.reset_mock()
            (self.root/'mobile.stop').touch()
            mobile.run_gateway()
            execute.assert_not_called()

    def test_drain_preserves_identity_and_grants(self):
        # Bind only ephemeral loopback sockets. No device, relay or cloud traffic.
        start=asyncio.start_server
        serve=mobile.ThreadingHTTPServer
        addresses=[]
        pins=[]
        async def local(handler,host,port,**kw):
            listener=await start(handler,'127.0.0.1',0,**kw)
            addresses.append(listener.sockets[0].getsockname())
            return listener
        def panel(addr,handler):
            server=serve(('127.0.0.1',0),handler)
            addresses.append(server.server_address)
            pins.append(mobile.pin)
            self.flag.set()
            return server
        marker=self.root/'grants.json'
        marker.write_text('{"test":{}}')
        with ExitStack() as stack:
            for key,fn in dict(ThreadingHTTPServer=panel,monitor=lambda:None,reconcile=lambda:None,
                               supervise=lambda stop,log:stop.wait(5),pin='').items():
                stack.enter_context(patch.object(mobile,key,fn))
            stack.enter_context(patch.object(mobile.terminal,'serve',lambda stop:stop.wait(5)))
            stack.enter_context(patch.object(asyncio,'start_server',local))
            for _ in range(2):
                self.flag.clear()
                with patch.object(mobile,'stop',threading.Event()):
                    asyncio.run(mobile.main())
                for address in addresses[-2:]:
                    with socket.socket() as check:
                        check.bind(address)
                self.assertEqual(marker.read_text(),'{"test":{}}')
        self.assertTrue(pins[0])
        self.assertEqual(pins[0],pins[1])
