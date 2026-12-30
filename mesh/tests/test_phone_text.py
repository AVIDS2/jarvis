import asyncio, io, sys, unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import mobile

class DesktopText(unittest.IsolatedAsyncioTestCase):
    async def request(self,body):
        output=[]
        async def send(event):output.append(event)
        with patch.object(mobile.http.client,'HTTPConnection') as dial:
            response=io.BytesIO(body)
            response.status=200
            dial.return_value.getresponse.return_value=response
            await mobile.text_events('jarvis-qa','hi',send)
            dial.assert_called_once_with('127.0.0.1',mobile.bridge_port(),timeout=90)
            self.assertEqual(dial.return_value.request.call_args.args[1],'/v1/chat/completions')
            dial.return_value.close.assert_called_once()
        return output

    async def test_without_speech_engine(self):
        output=await self.request('data: {"choices":[{"delta":{"content":"你好"}}]}\n\ndata: [DONE]\n'.encode())
        self.assertEqual([x['type'] for x in output],['assistant.started','assistant.delta','assistant.completed'])
        self.assertEqual(output[1]['text'],'你好')

    async def test_stream_error_ends_wait(self):
        for sample in (b'',b'data: [DONE]\n',b'data: {"error":"bad"}\n',b'data: {\n'):
            self.assertEqual((await self.request(sample))[-1]['type'],'error')

    def test_physical_first(self):
        rows=[(None,None,None,None,(ip,0)) for ip in ('172.16.40.1','192.168.5.42','127.0.0.1','198.18.0.1')]
        with patch.object(mobile.socket,'getaddrinfo',return_value=rows),patch.object(mobile,'physical_ips',{'192.168.5.42'}):
            self.assertEqual(mobile.local_addresses(),['192.168.5.42','172.16.40.1'])
