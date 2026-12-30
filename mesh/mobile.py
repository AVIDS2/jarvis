"""Phone broker. Only a loopback control page can issue short-lived invitations."""
import asyncio,base64,datetime as dt,hashlib,html,io,json,os,re,secrets,ssl,threading,time,urllib.error,uuid
import http.client
import subprocess
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import qrcode
import socket
import ipaddress
import functools
import sys
import continuity
import terminal
from array import array
from cryptography import x509
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import ec
from websockets.asyncio.client import connect
from agent import Client
from launch import STATE, direct, PORT
from relay import host,supervise

ROOT=Path(__file__).resolve().parent
ORIGIN='http://127.0.0.1:19446'
GRANTS=STATE/'mobile-grants.json'
CSRF=secrets.token_urlsafe(32)
invitations={}
lock=threading.RLock()
stop=threading.Event()
restart_requested=threading.Event()
pin=''
def digest(value): return hashlib.sha256(value).hexdigest()
def identity():
    global pin
    pem=STATE/'mobile.pem'
    if not pem.exists():
        key=ec.generate_private_key(ec.SECP256R1())
        name=x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME,'Jarvis Mobile')])
        now=dt.datetime.now(dt.timezone.utc)
        cert=(x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
              .serial_number(x509.random_serial_number()).not_valid_before(now-dt.timedelta(days=1))
              .not_valid_after(now+dt.timedelta(days=1095)).sign(key,hashes.SHA256()))
        with pem.open('xb') as f:
            f.write(cert.public_bytes(serialization.Encoding.PEM))
            f.write(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    pin=x509.load_pem_x509_certificate(pem.read_bytes()).fingerprint(hashes.SHA256()).hex()
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(pem)
    return ctx

def grants():
    return json.loads(GRANTS.read_text()) if GRANTS.exists() else {}

def update(key,value):
    with lock:
        d=grants()
        if value is None: d.pop(key,None)
        else: d[key]=value
        tmp=GRANTS.with_suffix('.tmp')
        tmp.write_text(json.dumps(d),encoding='ascii')
        tmp.replace(GRANTS)

def has_relay():
    try:
        return bool(host())
    except (ValueError,OSError,KeyError):
        return False


physical_ips=frozenset()
def rank_interfaces():
    # Never block the control page, phone stream or five-second LAN cleanup.
    global physical_ips
    if os.name!='nt': return
    previous=None
    while not stop.is_set():
        addresses=set(local_addresses())
        if addresses!=previous:
            try:
                raw=subprocess.check_output(['powershell.exe','-NoProfile','-NonInteractive','-Command',
                    '$ids=@(Get-NetAdapter -Physical | Where-Object Status -eq Up | Select-Object -ExpandProperty ifIndex); '
                    'Get-NetIPAddress -AddressFamily IPv4 -AddressState Preferred | Where-Object {$_.InterfaceIndex -in $ids} | Select-Object -ExpandProperty IPAddress'],
                    creationflags=subprocess.CREATE_NO_WINDOW,timeout=9,stderr=subprocess.DEVNULL)
                physical_ips=frozenset(addresses.intersection(raw.decode('ascii').split()))
                previous=addresses
            except (OSError,ValueError,subprocess.SubprocessError): pass
        stop.wait(10)

def local_addresses():
    """Offer only assigned private IPv4 addresses. Never bind the wildcard address."""
    blocks = [ipaddress.ip_network(b) for b in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')]
    try:
        ips = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        usable={row[4][0] for row in ips if any(ipaddress.ip_address(row[4][0]) in b for b in blocks)}
        return sorted(usable,key=lambda ip:(ip not in physical_ips,ip))
    except OSError:
        return []


def invite(voice=False,share=False,session='',portable=False,mem0=False,fleet=False,local=''):
    if local and (local not in local_addresses() or not voice or portable):
        raise ValueError('Select a private interface and authorize this device')
    if not re.fullmatch(r'jarvis-[a-zA-Z0-9_.-]{1,85}',session): session='jarvis-mobile-'+secrets.token_hex(8)
    code=secrets.token_urlsafe(32)
    with lock:
        invitations.clear()
        invitations[code]=(time.monotonic()+300,voice,share,session,portable,mem0 and share and portable,fleet and portable,local)
    return ('J5|' if portable else 'J4|')+(local or host().split('@')[-1])+'|'+pin+'|'+code

def pair(code,extra=None,local=''):
    with lock:
        v=invitations.pop(code,None)
    if not v or time.monotonic()>v[0] or v[7]!=local: raise PermissionError()
    if local:
        token=secrets.token_urlsafe(32)
        update(digest(token.encode()),dict(id='Android · 局域网 '+secrets.token_hex(3),voice=True,
            local=local,session=v[3]))
        return token
    if v[4]:
        if extra is None: raise PermissionError()
        token=secrets.token_urlsafe(32)
        secondary=secrets.token_urlsafe(32)
        cloud=digest(secondary.encode())
        continuity.manage('allow',cloud,voice=v[1],share=v[2],fleet=v[6])
        try:
            update(digest(token.encode()),dict(id='Android · '+secrets.token_hex(3),voice=v[1],
                session=v[3],cloud=cloud,share=v[2],mem0=v[5],fleet=v[6]))
            extra.update(backup=secondary,backupPin=continuity.fingerprint())
        except Exception:
            continuity.manage('revoke',cloud)
            raise
        return token
    admin=direct()
    ticket=admin.call('ticket',role='phone')
    phone=admin.call('pair',code=ticket['code'],name='Android · '+secrets.token_hex(2))
    if phone['role']!='phone': raise PermissionError()
    data=dict(id=phone['id'],voice=v[1],session=v[3])
    update(digest(phone['token'].encode()),data)
    if v[2]: admin.call('notebook',op='share',enabled=True,id=phone['id'])
    return phone['token']

def retire(k):
    # Forget local credentials immediately. Retain only an opaque ID for board cleanup.
    with board_lock:
        d=grants().get(k)
        if not d: return
        if d.get('cloud'):
            try:terminal.code_agent.profile(d['cloud']).unlink(missing_ok=True)
            except (OSError,ValueError):pass
        board=d.get('board') or (None if d.get('cloud') or d.get('local') else d['id'])
        if board:
            update(k,dict(id=board,retired=True))
        else:
            update(k,None)
    if board and board_online:
        cleanup_board(k,board)

def cleanup_board(k,board):
    try: direct().call('device',id=board,disable=True)
    except OSError: return
    update(k,None)

def revoke(k):
    data=grants().get(k)
    if data and data.get('cloud'):
        continuity.manage('revoke',data['cloud'])
    retire(k)

def reconcile():
    while not stop.wait(45):
        for k,d in grants().items():
            if stop.is_set(): return
            if d.get('retired'):
                if board_online: cleanup_board(k,d['id'])
            elif d.get('cloud'):
                try: continuity.manage('check',d['cloud'])
                except PermissionError: retire(k)
                except Exception: pass  # An unreachable VPS does not imply revocation.

def response(s):
    a=s['ambient']
    return dict(type='state',devices=[{k:d[k] for k in ('role','name','online')} for d in s['devices']],
                environment={k:a.get(k) for k in ('soc_c','free_mb','c3','activity','shared','quiet','prompt','destination')},
                notes=a['notes'],alerts=a['alerts'],planner=s['planner'],
                tasks=[{k:t.get(k) for k in ('id','name','worker','state','witnessed','checksum','result')} for t in s['tasks'][:8]])

def sample(client):
    raw=(ROOT/'fixtures/sample.csv').read_bytes()
    return client.call('submit',name='Android-demo.csv',bound=50,nonce=uuid.uuid4().hex,
                       sha=digest(raw),raw=base64.b64encode(raw).decode())

class Page(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        from urllib.parse import parse_qs
        trusted=self.headers.get('Host')==ORIGIN[7:] and self.headers.get('Origin')==ORIGIN
        try:n=int(self.headers.get('Content-Length',0))
        except ValueError:return self.send_error(400)
        if not 0<n<4096:return self.send_error(400 if trusted else 403)
        # Drain a bounded body before rejecting it. Closing with unread bytes can
        # reset the socket on Windows before a browser receives its 403.
        self.connection.settimeout(3)
        try:raw=self.rfile.read(n)
        except TimeoutError:return self.send_error(408)
        if not trusted:return self.send_error(403)
        if len(raw)!=n:return self.send_error(400)
        try:data=parse_qs(raw.decode(),keep_blank_values=True)
        except UnicodeError:return self.send_error(400)
        if data.get('csrf')!=[CSRF]: return self.send_error(403)
        if self.path=='/restart':
            # Only the local device center can ask this instance to restart.
            # Never accept executable paths, arguments or an external target.
            if set(data)!={'csrf','confirm'} or data['confirm']!=['restart']:
                return self.send_error(400)
            with lock:
                if stop.is_set() or restart_requested.is_set():
                    return self.send_error(409)
                if not terminal.coding.acquire(blocking=False):
                    return self.page('<p>正在执行编程任务，请完成后重试。</p><a href="/">返回</a>')
                try:
                    restart_requested.set()
                    self.page('<h2>正在重启本机网关</h2><p>短暂断开后，已配对的设备会自动重连。请稍后刷新设备中心。</p><a href="/">查看连接</a>')
                finally:
                    terminal.coding.release()
            return
        if self.path=='/local':
            address=data.get('address',[''])[0]
            if not address or address not in local_addresses() or data.get('voice')!=['yes']:
                return self.send_error(400)
            try:
                future=asyncio.run_coroutine_threadsafe(self.server.lan.open(address), self.server.loop)
                future.result(5)
            except (OSError,TimeoutError,ValueError):
                return self.page('<h2>暂时无法直连</h2>请检查 Wi-Fi 和端口 28443 后重试。<p><a href="/">返回</a></p>')
            code=invite(voice=True,local=address,session=data.get('session',[''])[0])
            return self.qr(code)
        if self.path=='/invite':
            if not has_relay() or ('portable' in data and not continuity.CERT.exists()):
                return self.page('<h2>随身服务暂不可用</h2><p>可以先用同一 Wi-Fi 直连。</p><a href="/">返回连接方式</a>')
            code=invite('voice' in data,'share' in data,data.get('session',[''])[0],'portable' in data and continuity.CERT.exists(),'mem0' in data,'fleet' in data)
            return self.qr(code)
        if self.path in ('/notes','/save-note'):
            key=data.get('key',[''])[0]
            g=grants().get(key,{})
            if not g.get('cloud') or not g.get('share'): return self.send_error(403)
            try:
                if self.path=='/save-note':
                    msg=data.get('note',[''])[0].strip()
                    if not msg.isprintable() or not 1<=len(msg)<=240: return self.send_error(400)
                    continuity.manage('save',g['cloud'],text=msg,minutes=1 if 'remind' in data else 0)
                form=('<form method=post action="/save-note"><input type=hidden name=csrf value="'+CSRF+
                      '"><input type=hidden name=key value="'+html.escape(key)+'"><input type=text maxlength=240 name=note required placeholder="添加到这台手机的随身记忆">'+
                      '<button>保存</button><button name=remind value=yes>一分钟后提醒</button></form>')
                notes=continuity.manage('read',g['cloud'])['notes']
                return self.page('<h2>随身记忆</h2>'+form+(''.join('<p>'+html.escape(n['text'])+'</p>' for n in notes) or '<p>还没有记录</p>')+'<a href="/">返回设备中心</a>')
            except OSError: return self.page('暂时无法读取随身记忆')
        if self.path=='/revoke':
            try: revoke(data.get('key',[''])[0])
            except OSError: return self.page('尚未确认所有端都已撤销，请检查 随身服务或已接入设备的连接后重试。')
        elif self.path=='/close':
            with lock: invitations.clear()
        else: return self.send_error(404)
        self.send_response(303);self.send_header('Location','/');self.end_headers()
    def qr(self,code):
        out=io.BytesIO()
        qrcode.make(code).save(out,format='PNG')
        mode='随身模式' if code.startswith('J5|') else ('同一 Wi-Fi 直连' if code.split('|')[1] in local_addresses() else '远程连接')
        return self.page('<h1>'+mode+'</h1><p>在 Android 打开栖络，点击首页的「扫码配对」。</p><img width="296" alt="五分钟内有效的配对码" src="data:image/png;base64,'+
            base64.b64encode(out.getvalue()).decode()+'"><p>仅限本人，五分钟内有效一次。请勿转发。</p><details><summary>手动连接串</summary><textarea readonly>'+html.escape(code)+'</textarea></details><a href="/">返回设备中心</a>')
    def do_GET(self):
        if self.headers.get('Host')!=ORIGIN[7:] or self.path!='/': return self.send_error(403)
        field='<input type=hidden name=csrf value="'+CSRF+'">'
        try:
            if not board_online: raise OSError()
            s=direct().call('state')
            devices=''.join('<p>'+html.escape(d['name'])+' · '+('在线' if d['online'] else '离线')+'</p>' for d in s['devices'])
        except OSError: devices='<p>未连接开发板</p>'
        sid=''
        try: sid=(STATE/'current-session.txt').read_text().strip()
        except OSError: pass
        share_session=('<label><input type=checkbox name=session value="'+html.escape(sid)+'"> 电脑实时语音接续当前会话，仅限本人</label>') if sid else ''
        relay_ready=has_relay()
        portable=relay_ready and continuity.CERT.exists()
        phones=''.join('<form method=post action="/revoke">'+field+
          '<input type=hidden name=key value="'+key+'">'+html.escape(d['id'])+(' · mem0' if d.get('mem0') else '')+(' · 语音与工具' if d['voice'] else ' · 任务')+
          (' <button formaction=/notes>随身记忆</button>' if d.get('cloud') and d.get('share') else '')+' <button>撤销</button></form>' for key,d in grants().items() if not d.get('retired'))
        addresses=local_addresses()
        options=''.join('<option value="'+ip+'">'+ip+(' · 物理网卡' if ip in physical_ips else '')+'</option>' for ip in addresses)
        lan=('<form method=post action="/local">'+field+'<h2>同一 Wi-Fi 直连</h2>'
             '<p>适合在家使用。手机和电脑连接同一网络，电脑需要保持开机。</p>'
             '<label>电脑地址 <select name=address>'+options+'</select></label>'
             '<label><input type=checkbox name=voice value=yes required> 允许我的手机使用这台电脑的语音、对话和工具</label>'+share_session+
             '<p>文字对话不需要安装语音组件。请选择手机可访问的电脑地址，仅在可信网络使用。录音发给电脑，文字和相关记忆发送给所选模型。地址变化后请重新配对。</p>'
             '<button>生成直连码</button></form>' if addresses else
             '<section><h2>同一 Wi-Fi 直连</h2><p>未找到局域网地址。请连接 Wi-Fi，再刷新此页。</p></section>')
        cloud=('<form method=post action="/invite">'+field+
          ('<input type=hidden name=portable value=yes><h2>随身模式</h2><p>电脑关机后，手机仍能独立对话。需要访问电脑或开发板时，对应设备须在线。</p>'
           if portable else '<h2>远程连接</h2><p>通过服务器连接桌面服务，电脑需要保持在线。</p>')+
          '<label><input type=checkbox name=voice> 允许对话、语音和电脑工具</label>'
          '<p>仅授权自己的手机。文字和相关记忆会发送给所选模型。仅使用任务时可不勾选。</p>'
          '<details><summary>其他权限</summary>'+
          '<label><input type=checkbox name=share> 共享记忆和提醒</label>'+
          ('<p>启用共享后，电脑和手机默认共用主对话。随身服务器保存共享原文和 Pi 摘要，清空或撤配时删除。本机私聊不会上传。</p>'
           '<label><input type=checkbox name=mem0> 与电脑长期记忆同步（需开启共享）</label>'
           '<p>最近 24 条电脑记忆同步到服务器和所选模型，手机笔记导入电脑。撤销时移除同步副本。</p>'
           '<label><input type=checkbox name=fleet> 使用跨端插件</label>'
           '<p>允许读取设备信息、统计文件。跨端诊断、文件中转与设备操作还需开启共享记忆。写入需确认，持续监测可在任务页关闭。</p>' if portable else '')+
          share_session+'</details><button>'+('生成随身码' if portable else '生成远程码')+'</button></form>') if relay_ready else ''
        if not portable:
            cloud+='<details><summary>可选 · 随身模式</summary><p>如需在电脑关机后继续使用，请先配置随身服务。</p></details>'
        self.page('<h1>连接手机</h1><p>选择连接方式，生成二维码，再用手机打开栖络 点击「扫码配对」。</p>'+
          (cloud+lan if portable else lan+cloud)+
          '<form method=post action="/close">'+field+'<button class=minor>取消未使用的二维码</button></form>'+
          ('<hr><h2>已配对</h2>'+phones if phones else '')+
          ('<details><summary>开发板状态</summary>'+devices+'</details><p><a href="https://127.0.0.1:19443/">管理任务与共享权限 ↗</a></p>' if board_online else '')+
          '<hr><details><summary>网关维护</summary><p>手机会短暂断开，未使用的二维码会失效。保留设备配对、密钥与开机设置。</p>'+
          '<form method=post action="/restart">'+field+'<button name=confirm value=restart>重启本机网关</button></form></details>')
    def page(self,body):
        data=('<!doctype html><html lang=zh><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>栖络 Qilo · 设备中心</title><style>'
              'html{color-scheme:light dark;--bg:#f6f8ff;--card:#e9effa;--ink:#1d273a;--muted:#4d607c;--accent:#345ba9;--on:#fff}'
              '@media(prefers-color-scheme:dark){html{--bg:#11141b;--card:#1e232e;--ink:#edf1f9;--muted:#acb8ca;--accent:#adc8ff;--on:#102f60}}'
              '*{box-sizing:border-box}body{background:var(--bg);color:var(--ink);font:15px/1.6 system-ui;margin:4vh auto;max-width:570px;padding:20px}'
              'h1{font-size:30px;margin:6px 0}h2{margin:0;font-size:20px}a,b{color:var(--accent)}p{color:var(--muted);margin:8px 0 14px}'
              'form,section,details{background:var(--card);border-radius:24px;padding:20px 23px;margin:12px 0}form details{padding:0}'
              'label,summary{display:block;cursor:pointer;padding:7px 0}summary{color:var(--accent);display:list-item}'
              'button,select,textarea{font:inherit;border:none;padding:10px 16px;border-radius:22px;background:var(--bg);color:var(--ink)}'
              'input{accent-color:var(--accent);vertical-align:middle}input[type=checkbox]{width:18px;height:18px;margin:0 8px 2px 0}'
              'button{cursor:pointer;background:var(--accent);color:var(--on);width:100%;font-weight:600;margin:5px 0}button:hover{filter:brightness(1.1)}'
              'hr{border:0;margin:14px 0}textarea{width:100%;height:110px;resize:vertical}img{display:block;margin:20px auto;border-radius:18px;max-width:100%}'
              '.minor,form[action="/close"]{padding:0;background:none;color:var(--muted)}select{margin-left:10px}</style><b>栖络 Qilo　/　设备管理</b>'+body+'</html>').encode()
        self.send_response(200)
        self.send_header('Content-Type','text/html; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Security-Policy',"default-src 'none'; img-src data:; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'")
        self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)


EVENTS={'asr.partial','asr.completed','assistant.started','assistant.delta','assistant.audio.chunk',
        'assistant.audio.completed','assistant.completed','assistant.interrupted','session.ready','vad','error'}
async def voice_events(ws,send):
    async for raw in ws:
        e=json.loads(raw)
        if e.get('type')=='assistant.audio.chunk':
            pcm=array('f',base64.b64decode(e['data']))
            e['data']=base64.b64encode(array('h',(max(-32768,min(32767,int(v*32768))) for v in pcm))).decode()
        if e.get('type') in EVENTS:
            await send({k:e[k] for k in ('type','text','data','sample_rate','interrupted','auto_interrupt','speaking') if k in e})

def bridge_port():
    port=os.getenv('JARVIS_PORT','')
    if not port:
        try:
            match=re.search(r'(?m)^JARVIS_PORT=(\d+)\s*$',(ROOT.parent/'.env').read_text('utf-8-sig'))
            if match: port=match[1]
        except OSError: pass
    return int(port or '3030')

def text_stream(session,text):
    # The granted session is chosen by the PC, never by the remote packet.
    conn=http.client.HTTPConnection('127.0.0.1',bridge_port(),timeout=90)
    try:
        body=json.dumps(dict(stream=True,session_id=session,messages=[dict(role='user',content=text)]))
        conn.request('POST','/v1/chat/completions',body,{'Content-Type':'application/json'})
        res=conn.getresponse()
        if res.status!=200: raise OSError()
        while True:
            raw=res.readline(262145)
            if not raw or len(raw)>262144: raise OSError()
            if not raw.startswith(b'data:'): continue
            payload=raw[5:].strip()
            if payload==b'[DONE]':return
            data=json.loads(payload)
            if data.get('error'):raise OSError()
            for choice in data.get('choices',[]):
                chunk=choice.get('delta',{}).get('content')
                if isinstance(chunk,str) and chunk: yield chunk
    finally:
        conn.close()

def abort_text(session):
    if not re.fullmatch(r'jarvis-[\w.-]+',session): return
    conn=http.client.HTTPConnection('127.0.0.1',bridge_port(),timeout=3)
    try:
        conn.request('POST','/v1/sessions/'+session+'/abort')
        conn.getresponse().read(4096)
    except (OSError,http.client.HTTPException): pass
    finally: conn.close()

async def text_events(session,text,send):
    await send(dict(type='assistant.started'))
    stream=text_stream(session,text)
    received=False
    try:
        async with asyncio.timeout(300):
            while True:
                chunk=await asyncio.to_thread(next,stream,None)
                if chunk is None: break
                received=True
                await send(dict(type='assistant.delta',text=chunk))
        if not received: raise OSError()
        await send(dict(type='assistant.completed'))
    except asyncio.CancelledError:
        await asyncio.to_thread(abort_text,session)
        raise
    except (OSError,ValueError,TypeError,AttributeError,http.client.HTTPException):
        await send(dict(type='error',text='文字服务暂不可用，请打开电脑端栖络并检查模型连接。'))

async def handle(reader,writer,local=''):
    ws=pump=None
    typing=None
    async def send(data):
        writer.write(json.dumps(data,ensure_ascii=False,separators=(',',':')).encode()+b'\n')
        await asyncio.wait_for(writer.drain(),8)
    async def read(timeout):
        raw=await asyncio.wait_for(reader.readline(),timeout)
        if not raw: raise EOFError()
        o=json.loads(raw)
        if not isinstance(o,dict): raise ValueError()
        return o
    async def end():
        nonlocal ws,pump
        if pump: pump.cancel()
        if ws: await ws.close()
        ws=pump=None
    try:
        first=await read(8)
        token=first.get('token','')
        extra={}
        if 'code' in first: token=await asyncio.to_thread(pair,first['code'],extra,local)
        key=digest(token.encode())
        grant=grants().get(key)
        if not grant or grant.get('retired') or grant.get('local','')!=local: raise PermissionError()
        portable='cloud' in grant
        authorized=time.monotonic() if extra else float('-inf')
        async def validate():
            nonlocal authorized
            if not portable or time.monotonic()-authorized<25: return
            try: await asyncio.to_thread(continuity.manage,'check',grant['cloud'])
            except PermissionError:
                await asyncio.to_thread(retire,key)
                raise
            authorized=time.monotonic()
        await validate()
        client=None if portable or local else board_client(token)
        visible=False
        async def snapshot():
            nonlocal verified,client
            verified=time.monotonic()
            payload=dict(type='state',devices=[dict(name='Windows',role='worker',online=True)],
                         environment={},notes=[],alerts=[],tasks=[],planner=False)
            if local:
                payload['lan']=True
                payload['desktopVoice']=voice_online
                payload['devices'].append(dict(name='Android',role='phone',online=True))
            if portable and board_online and client is None:
                client=await asyncio.to_thread(enrol_board,key,grant)
            if client and (board_online or not portable):
                try:
                    s=await asyncio.to_thread(client.call,'state',visible=visible)
                    if s['role']!='phone' or s['id']!=grant.get('board',grant['id']): raise PermissionError()
                    payload=response(s)
                    payload['board']=True
                except OSError:
                    if not portable: raise
                    client=None
            if portable:
                payload['desktopVoice']=voice_online
            await send(payload)
        verified=0
        if extra: await send(dict(type='paired',token=token,voice=grant['voice'],**extra))
        await snapshot()
        if not extra: await send(dict(type='paired',token=token,voice=grant['voice']))
        while True:
            m=await read(16)
            t=m.get('type')
            if time.monotonic()-verified>=5 or t in ('start','text','poll'):
                if grants().get(key,{}).get('id')!=grant['id']: raise PermissionError()
                await validate()
                if t!='poll': await snapshot()
            if t=='poll':
                visible=m.get('visible') is True
                await snapshot()
            elif t=='logout':
                await asyncio.to_thread(revoke,key)
                raise PermissionError()
            elif t in ('sample','save','ack','forget'):
                if not client:
                    await send(dict(type='error',text='开发板当前离线'))
                    continue
                try:
                    if t=='sample': await asyncio.to_thread(sample,client)
                    else:
                        data={k:m[k] for k in ('id','text','minutes','revision') if k in m}
                        await asyncio.to_thread(client.call,'notebook',op=t,**data)
                    await snapshot()
                except urllib.error.HTTPError as err:
                    if err.code==401: raise PermissionError()
                    await send(dict(type='error',text='请检查共享授权、内容及任务状态'))
            elif typing and not typing.done() and t in ('interrupt','end','text','start','pcm'):
                if t in ('interrupt','end'):
                    typing.cancel()
                    await asyncio.gather(typing,return_exceptions=True)
                    await send(dict(type='assistant.interrupted'))
                elif t in ('text','start'):
                    await send(dict(type='error',text='上一条消息仍在处理，请先停止回复。'))
            elif t=='end': await end()
            elif grant['voice'] and t=='text' and not ws and local:
                text=m.get('text')
                if not isinstance(text,str) or not 0<len(text.strip())<=1200:
                    await send(dict(type='error',text='请输入 1 至 1200 个字符。'))
                    continue
                typing=asyncio.create_task(text_events(grant['session'],text,send))
            elif grant['voice'] and t in ('start','text','pcm','interrupt','play'):
                if pump and pump.done(): await end()
                if not ws:
                    if t=='pcm':
                        await send(dict(type='error',text='语音已断开，请重新连接'))
                        continue
                    if t not in ('start','text'): continue
                    try:
                        ws=await connect('ws://127.0.0.1:8111/ws/realtime',proxy=None,open_timeout=4,close_timeout=1)
                    except OSError:
                        await send(dict(type='error',text='请先在电脑上启动语音服务'))
                        continue
                    route=continuity.thread_id(grant['cloud'])+'-phone' if portable and grant.get('share') else grant['session']
                    await ws.send(json.dumps(dict(type='session.start',session_id=route,
                                   client='jarvis-android',playback_feedback=True,logging_enabled=False,tts_options={})))
                    pump=asyncio.create_task(voice_events(ws,send))
                if t=='pcm':
                    raw=base64.b64decode(m['data'],validate=True)
                    if len(raw)>8192 or len(raw)%2: raise ValueError()
                    await ws.send(raw)
                elif t=='text' and 0<len(m['text'].strip())<=1200:
                    await ws.send(json.dumps(dict(type='text.input',text=m['text'],request_id=uuid.uuid4().hex,tts_options={})))
                elif t=='interrupt': await ws.send('{"type":"interrupt"}')
                elif t=='play': await ws.send(json.dumps(dict(type='playback.state',active=m.get('active') is True)))
    except (PermissionError,urllib.error.HTTPError) as exc:
        if isinstance(exc,PermissionError) or exc.code==401:
            await send(dict(type='revoked'))
    except (EOFError,OSError,ValueError,KeyError,TypeError,AttributeError,asyncio.TimeoutError): pass
    finally:
        if typing:
            if not typing.done():typing.cancel()
            await asyncio.gather(typing,return_exceptions=True)
        writer.close()
        await end()

board_online=False
voice_online=False
board_lock=threading.Lock()

def board_client(token):
    return Client(PORT,STATE/'hub.pem',token,(STATE/'direct.txt').read_text().strip())

def enrol_board(key,grant):
    with board_lock:
        current=grants().get(key)
        if not current or current.get('retired'): raise PermissionError()
        if not current.get('board'):
            admin=direct()
            ticket=admin.call('ticket',role='phone')
            phone=admin.call('pair',code=ticket['code'],name=grant['id'])
            if phone['role']!='phone': raise PermissionError()
            current.update(board=phone['id'],board_token=phone['token'])
            with lock:
                if key not in grants(): raise PermissionError()
                update(key,current)
        grant.update(current)
        return board_client(grant['board_token'])

def monitor():
    global board_online,voice_online
    while not stop.is_set():
        try:
            with socket.create_connection(('127.0.0.1',8111),.4): voice_online=True
        except OSError: voice_online=False
        try:
            address=(STATE/'direct.txt').read_text().strip()
            with socket.create_connection((address,PORT),1) as s:
                ctx=ssl.create_default_context(cafile=str(STATE/'hub.pem'))
                with ctx.wrap_socket(s,server_hostname=address): board_online=True
        except (OSError,ValueError): board_online=False
        stop.wait(4)

class LocalServers:
    def __init__(self,context):
        self.context=context
        self.servers={}
        self.pending=set()

    async def open(self, address):
        if address in self.servers: return
        if address in self.pending or address not in local_addresses(): raise ValueError()
        self.pending.add(address)
        try:
            handler=functools.partial(handle,local=address)
            self.servers[address]=await asyncio.start_server(handler,address,28443,ssl=self.context,
                ssl_handshake_timeout=6,limit=16384,backlog=16)
        finally:
            self.pending.remove(address)

    async def cleanup(self,closing=False):
        need=set()
        if not closing:
            with lock:
                need.update(v[7] for v in invitations.values() if time.monotonic()<v[0] and v[7])
                need.update(d['local'] for d in grants().values() if d.get('local'))
            if need: need.intersection_update(await asyncio.to_thread(local_addresses))
        for address in set(self.servers)-need:
            listener=self.servers.pop(address)
            listener.close()
            await listener.wait_closed()
        for address in need-set(self.servers):
            try: await self.open(address)
            except (ValueError,OSError): pass


async def main():
    STATE.mkdir(exist_ok=True,parents=True)
    lan=LocalServers(identity())
    server=await asyncio.start_server(handle,'127.0.0.1',19445,ssl=lan.context,ssl_handshake_timeout=6,limit=16384)
    threading.Thread(target=monitor,daemon=True).start()
    threading.Thread(target=rank_interfaces,daemon=True).start()
    threading.Thread(target=reconcile,daemon=True).start()
    worker=threading.Thread(target=terminal.serve,args=(stop,),daemon=True)
    worker.start()
    panel=ThreadingHTTPServer(('127.0.0.1',19446),Page)
    panel.lan=lan
    panel.loop=asyncio.get_running_loop()
    panel_thread=threading.Thread(target=panel.serve_forever,daemon=True)
    panel_thread.start()
    if sys.stdout: print('Device center',ORIGIN,flush=True)
    with open(STATE/'mobile-relay.log','ab') as log:
        relay=threading.Thread(target=supervise,args=(stop,log),daemon=True)
        if has_relay(): relay.start()
        attach=None
        if (STATE/'auto.enabled').exists() and (STATE/'direct.txt').exists():
            from resume import attach as resume
            attach=asyncio.create_task(resume(lambda:board_online,stop))
        try:
            async with server:
                ticks=0
                while not restart_requested.is_set() and not (STATE/'mobile.stop').exists():
                    if ticks%10==0:
                        await lan.cleanup()
                        if not worker.is_alive() or (relay.ident and not relay.is_alive()) or not panel_thread.is_alive():
                            restart_requested.set()
                    ticks+=1
                    await asyncio.sleep(.5)
        finally:
            stop.set()
            if attach: await attach
            if panel_thread.is_alive(): panel.shutdown()
            panel.server_close()
            await lan.cleanup(closing=True)
            if relay.ident: relay.join(8)
            if restart_requested.is_set():
                # Finish an in-flight poll and any coding job it might have leased.
                await asyncio.to_thread(worker.join)
                with terminal.coding:
                    pass
            signal=STATE/'mobile.stop'
            if signal.exists():
                restart_requested.clear()
                signal.unlink(missing_ok=True)

def run_gateway():
    asyncio.run(main())
    if restart_requested.is_set() and not (STATE/'mobile.stop').exists():
        if '--supervised' in sys.argv: raise SystemExit(75)
        os.execv(sys.executable,[sys.executable,'-B',str(Path(__file__).resolve())])

if __name__=='__main__': run_gateway()
