"""v0.9 desktop upgrade, unattended gateway and direct TLS pairing regressions."""
import asyncio
import hashlib
import json
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

base = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(base), str(base.parent/'distribution')]
import gateway
import mobile
import provision
import migrate


class Desktop(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name)
        self.profile = self.state/'JarvisVoice/0.8.0/jarvis'
        self.next = self.state/'JarvisVoice/0.9.0/jarvis'
        for home in [self.profile, self.next]:
            (home/'runtime').mkdir(parents=True)
        (self.profile/'runtime/desktop-installed').touch()

    def test_migrate(self):
        for path in migrate.FILES:
            f = self.profile/path
            if not f.suffix and f.name != '.env':
                f = f/'demo'
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text('fixture', encoding='ascii')
        (self.profile/'runtime/arbitrary.exe').touch()
        before = migrate.inventory(self.profile)
        migrate.import_previous(self.next)
        self.assertEqual(before, migrate.inventory(self.next))
        self.assertFalse((self.next/'runtime/arbitrary.exe').exists())
        (self.next/'.env').write_text('new')
        migrate.import_previous(self.next)
        self.assertEqual('new', (self.next/'.env').read_text())
        self.assertEqual(before, migrate.inventory(self.profile))

    def test_conflict(self):
        (self.next/'.env').write_text('new')
        (self.profile/'.env').write_text('old')
        with self.assertRaises(FileExistsError):
            migrate.import_previous(self.next)
        self.assertEqual('new', (self.next/'.env').read_text())

    def test_owner(self):
        with gateway.exclusive(self.state) as ok:
            self.assertTrue(ok)
            gateway.watch(self.state, spawn=lambda *a,**k:self.fail(),ready=lambda:False)
        gateway.watch(self.state,spawn=lambda *a,**k:self.fail(),ready=lambda:True)

    def test_crash(self):
        codes = [1,1,75,0]
        waits = []
        def spawn(*args, **kwargs):
            return subprocess.Popen([sys.executable,'-c','import sys;sys.exit(%d)'%codes.pop(0)])
        gateway.watch(self.state, spawn, waits.append, lambda:False)
        self.assertFalse(codes)
        self.assertEqual(waits,[1,1,1,1])

    def test_provision(self):
        settings=self.state/'endpoints.json'
        settings.write_text('{"x3":"test"}')
        with patch.object(provision,'STATE',self.state),patch.dict(provision.os.environ,DEEPSEEK_API_KEY="fixture"), patch.object(provision,'physical_sources',return_value=['192.168.1.2']), patch.object(provision.subprocess,'run'), patch.object(provision.relay,'deploy') as relay, patch.object(provision.continuity,'deploy') as service,patch.object(provision.continuity,'dial'):
            provision.install('192.0.2.5')
            relay.assert_called_once_with('root@192.0.2.5')
            service.assert_called_once()
            self.assertEqual(json.loads(settings.read_text())['x3'],'test')
            with self.assertRaises(ValueError):provision.install('192.0.2.6')

    def test_tls(self):
        with patch.object(mobile,'STATE',self.state),patch.object(mobile,'GRANTS',self.state/'db'), \
             patch.object(mobile,'local_addresses',return_value=['127.0.0.1']),patch.object(mobile,'invitations',{}):
            with self.assertRaises(ValueError):mobile.invite(local='127.0.0.1')
            with self.assertRaises(ValueError):mobile.invite(True,local='0.0.0.0')
            asyncio.run(self.exercise())

    async def exercise(self):
        servers = mobile.LocalServers(mobile.identity())
        address = '127.0.0.1'
        ctx = ssl.create_default_context(cafile=str(self.state/'mobile.pem'))
        ctx.check_hostname=False
        original=asyncio.start_server
        async def ephemeral(fn, addr, port, **kwargs):
            return await original(fn,addr,0,**kwargs)
        with patch.object(asyncio,'start_server',ephemeral):
            await servers.open(address)
        port=servers.servers[address].sockets[0].getsockname()[1]
        code=mobile.invite(True,local=address).split('|')[-1]
        async def request(**payload):
            r,w=await asyncio.open_connection(address,port,ssl=ctx)
            self.assertEqual(hashlib.sha256(w.get_extra_info('ssl_object').getpeercert(True)).hexdigest(),mobile.pin)
            w.write(json.dumps(payload).encode()+b'\n')
            records=[json.loads(await asyncio.wait_for(r.readline(),3))]
            if records[0]['type']=='state':
                records.append(json.loads(await asyncio.wait_for(r.readline(),3)))
            w.close()
            await w.wait_closed()
            return records
        state,grant=await request(code=code)
        self.assertTrue(state['lan'] and grant['voice'])
        self.assertEqual((await request(code=code))[0]['type'],'revoked')
        token=grant['token']
        self.assertEqual((await request(token=token))[1]['token'],token)
        mobile.revoke(mobile.digest(token.encode()))
        self.assertEqual((await request(token=token))[0]['type'],'revoked')
        await servers.cleanup()
        self.assertFalse(servers.servers)
