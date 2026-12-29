"""A per-pair ordered conversation, with a single writer and device-bound Pi continuations."""
import asyncio
import hashlib
import json
import re
import secrets
import time


class Federation:
    def __init__(self,broker):
        self.b=broker
        self.s=broker.store
        self.db=self.s.db
        self.frames={}
        self.active={}
        self.runners={}
        self.phone={}
        self.ready={}
        self.last={}
        self.changes=set()
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS submissions(
              k TEXT REFERENCES phones ON DELETE CASCADE,nonce TEXT,stamp INTEGER,
              PRIMARY KEY(k,nonce));
        """)
        fields={r[1] for r in self.db.execute('PRAGMA table_info(turns)')}
        for name,decl in (('helpers','TEXT'),('uid','TEXT'),('source','TEXT'),('owner','TEXT'),('phase',"TEXT DEFAULT 'done'"),('stamp','INTEGER')):
            if name not in fields:self.db.execute('ALTER TABLE turns ADD COLUMN '+name+' '+decl)
        # Never repeat a side effect after a process crash. Pending jobs have their own durable state.
        with self.db:
            self.db.execute("UPDATE turns SET phase='interrupted' WHERE phase IN ('running','queued')")

    def enabled(self,k):
        g=self.s.grant(k)
        return g['voice'] and g['shared']

    def rows(self,k):
        return self.db.execute('SELECT rowid,* FROM turns WHERE k=? ORDER BY rowid',(k,)).fetchall()

    def view(self,k,before=9223372036854775807):
        if type(before)!=int or not 0<before<=9223372036854775807:raise ValueError()
        if not self.enabled(k):return None
        allowed=self.s.kernel.allowed(k)
        jobs={j['id']:j for j in self.s.kernel.jobs(k) if j['kind'] in allowed}
        rows=[]
        size=0
        more=None
        for t in self.db.execute('SELECT rowid,* FROM turns WHERE k=? AND rowid<? ORDER BY rowid DESC',(k,before)):
            if t['source']=='initiative' and t['phase']!='done':continue
            links=json.loads(t['trace'] or '[]')
            if any((self.s.receipt(k,jobs,v) or {}).get('kind') not in allowed for v in links):continue
            cost=len((t['question']+t['answer']).encode())+len(links)*240+360
            if rows and (size+cost>48000 or len(rows)>=32):
                more=rows[-1]['seq']
                break
            size+=cost
            rows.append(dict(seq=t['rowid'],id=t['uid'] or str(t['rowid']),source=t['source'] or 'phone',
                helpers=json.loads(t['helpers'] or '[]'),owner=t['owner'] or 'vps',stamp=t['stamp'],phase=t['phase'],question=t['question'],answer=t['answer'],
                tasks=[dict(id=v,name=jobs[v]['name'],state=jobs[v]['state']) for v in links]))
        live=['vps']
        for site in ('phone','pc','x3'):
            if site=='phone' and k in self.phone or site in allowed and time.monotonic()-self.ready.get((k,site),-100)<16:
                live.append(site)
        return dict(nodes=live,turns=rows[::-1],before=more,through=self.s.checkpoint(k)[0],generation=self.s.generation(k))

    def changed(self,k):
        if k in self.changes or not self.b.sessions.get(k):return
        def flush():
            self.changes.discard(k)
            self.publish(k)
        self.changes.add(k)
        asyncio.get_running_loop().call_later(.04,flush)

    def publish(self,k,force=True):
        now=time.monotonic()
        if not force and now-self.last.get(k,0)<.18:return
        if not self.b.sessions.get(k):return
        self.last[k]=now
        try:
            state=dict(self.s.state(k),kernel=self.s.kernel.snapshot(k))
        except PermissionError:return
        data=json.dumps(state,ensure_ascii=False,separators=(',',':')).encode()+b'\n'
        for client in tuple(self.b.sessions.get(k,())):
            if not client.is_closing() and client.transport.get_write_buffer_size()<98304:client.write(data)

    def submit(self,k,m,source,stream=None):
        uid=m['nonce']
        if not isinstance(m['text'],str):raise ValueError()
        text=m['text'].strip()
        owner=m.get('owner','vps')
        if not isinstance(uid,str) or not self.enabled(k) or not re.fullmatch(r'[A-Za-z0-9_-]{8,64}',uid) or not text:
            raise ValueError()
        if self.db.execute('SELECT 1 FROM submissions WHERE k=? AND nonce=?',(k,uid)).fetchone():
            self.publish(k)
            return False
        if owner not in self.view(k)['nodes'] or k in self.b.busy and k not in self.runners:raise ValueError()
        if len(self.runners)>=6 and k not in self.runners:raise ValueError()
        pending=self.db.execute("SELECT 1 FROM turns WHERE k=? AND phase IN ('queued','running')",(k,)).fetchall()
        if len(pending)>=3:raise ValueError()
        stamp=int(time.time())
        with self.db:
            self.db.execute('DELETE FROM submissions WHERE stamp<?',(stamp-604800,))
            self.db.execute('INSERT INTO submissions VALUES(?,?,?)',(k,uid,stamp))
            self.db.execute("""INSERT INTO turns(k,uid,source,owner,phase,question,answer,stamp)
                VALUES(?,?,?,?,'queued',?,'',?)""",(k,uid,source,owner,text,stamp))
        if stream:self.active[k,uid]=stream
        if k not in self.runners:
            self.b.busy.add(k)
            self.runners[k]=asyncio.create_task(self.drain(k))
        self.publish(k)
        return True

    def cancel(self,k,uid):
        with self.db:
            changed=self.db.execute("UPDATE turns SET phase='interrupted' WHERE k=? AND uid=? AND phase IN ('running','queued')",(k,uid)).rowcount
        if changed:
            self.b.initiative.finish(k,uid,'interrupted')
            self.notify(k,uid,'assistant.interrupted')
            self.active.pop((k,uid),None)
            running=self.active.get(k)
            if running and running[0]==uid:running[1].cancel()
            self.publish(k)

    def revoked(self,k):
        self.phone.pop(k,None)
        self.last.pop(k,None)
        for site in ('pc','phone','x3'):
            self.ready.pop((k,site),None)
        running=self.active.get(k)
        if running:running[1].cancel()

    def valid(self,k,uid):
        if not self.enabled(k) or not self.db.execute("SELECT 1 FROM turns WHERE k=? AND uid=? AND phase='running'",(k,uid)).fetchone():
            raise ValueError()

    def update(self,k,uid,**fields):
        self.valid(k,uid)
        with self.db:
            self.db.execute("UPDATE turns SET "+','.join(name+'=?' for name in fields)+" WHERE k=? AND uid=?",(*fields.values(),k,uid))

    def notify(self,k,uid,kind,text=''):
        w=self.active.get((k,uid))
        if w and not w.is_closing() and w.transport.get_write_buffer_size()<98304:
            w.write(json.dumps(dict(type=kind,turn=uid,text=text),ensure_ascii=False).encode()+b'\n')

    async def drain(self,k):
        try:
            while True:
                row=self.db.execute("SELECT rowid,* FROM turns WHERE k=? AND phase='queued' ORDER BY rowid LIMIT 1",(k,)).fetchone()
                if not row:return
                uid=row['uid']
                with self.db:self.db.execute("UPDATE turns SET phase='running' WHERE k=? AND uid=?",(k,uid))
                self.notify(k,uid,'assistant.started')
                self.publish(k)
                task=asyncio.create_task(self.execute(k,row))
                self.active[k]=(uid,task)
                try:
                    answer=await asyncio.wait_for(task,105)
                    phase,answer=self.b.initiative.finish(k,uid,'done',answer)
                    self.update(k,uid,answer=answer,phase=phase)
                    self.notify(k,uid,'assistant.completed')
                except asyncio.CancelledError:
                    if not task.cancelled():raise
                except Exception:
                    self.b.initiative.finish(k,uid,'failed')
                    with self.db:self.db.execute("UPDATE turns SET phase='failed' WHERE k=? AND uid=? AND phase='running'",(k,uid))
                    self.notify(k,uid,'error','本轮未完成，请查看任务回执后再试')
                finally:
                    self.active.pop(k,None)
                    self.active.pop((k,uid),None)
                    self.publish(k)
        finally:
            self.runners.pop(k,None)
            self.b.busy.discard(k)
            for key in list(self.active):
                if isinstance(key,tuple) and key[0]==k:self.active.pop(key,None)

    def packet(self,k,site,reply=None):
        self.ready[k,site]=time.monotonic()
        frame=self.frames.get((k,site))
        if not frame:return
        packet,fut=frame
        if reply is not None:
            if reply.get('ticket')==packet['ticket'] and not fut.done():fut.set_result(reply['result'])
            return
        if not fut.done():return packet

    async def exchange(self,k,site,uid,frame):
        self.valid(k,uid)
        if site!='phone' and site not in self.s.kernel.allowed(k):raise ValueError()
        packet=dict(kind='pi',ticket=secrets.token_hex(16),scope=hashlib.sha256(('vault:'+k).encode()).hexdigest(),frame=frame)
        fut=asyncio.get_running_loop().create_future()
        self.frames[k,site]=(packet,fut)
        try:
            if site=='phone':
                # Reconnect may replace the phone's pinned socket while the WebView is still alive.
                # Resend only a continuation with its original ticket, never a kernel job.
                data=json.dumps(dict(type='pi',**packet),ensure_ascii=False,separators=(',',':')).encode()+b'\n'
                for _ in range(5):
                    w=self.phone.get(k)
                    if w and not w.is_closing():w.write(data)
                    done,_pending=await asyncio.wait([fut],timeout=2)
                    if done:return fut.result()
                    self.valid(k,uid)
                raise TimeoutError()
            self.s.kernel.wake()
            return await asyncio.wait_for(fut,9)
        finally:self.frames.pop((k,site),None)

    async def context(self,k,uid,text,primary):
        messages=self.s.messages(k,text,charge=primary)
        if not primary:return messages
        prior=[m for m in messages if 'seq' in m]
        through,previous=self.s.checkpoint(k)
        # Only probe the SDK for histories large enough to need compaction.
        if len(json.dumps(prior,ensure_ascii=False).encode())+len(previous.encode())<16000:return messages
        generation=self.s.generation(k)
        revision=self.db.total_changes
        result=await self.b.pi.request(k,dict(type='compact',messages=prior,previous=previous))
        self.valid(k,uid)
        if generation!=self.s.generation(k):raise ValueError()
        if revision!=self.db.total_changes:
            current=self.s.messages(k,text,False)
            if prior!=[m for m in current if 'seq' in m]:return current
            messages=current
        if result.get('through') in {m['seq'] for m in prior} and result.get('text'):
            with self.db:
                self.db.execute('INSERT OR REPLACE INTO summaries VALUES(?,?,?)',(k,result['through'],result['text']))
            return self.s.messages(k,text,False)
        return messages

    async def execute(self,k,row,parent=None):
        uid,site,text=row['uid'],row['owner'],row['question']
        proactive=bool(self.db.execute("SELECT 1 FROM turns WHERE k=? AND uid=? AND source='initiative'",(k,uid)).fetchone())
        messages=await self.context(k,uid,text,parent is None)
        if proactive and parent is None:
            messages[-1]['content']=self.b.initiative.prompt(k,uid)
        kernel=self.s.kernel
        plugins=[p for p in kernel.catalog(k) if p['enabled']]
        trace=[] if parent is None else parent
        helpers=[]
        if parent is not None:
            plugins=[p for p in plugins if kernel.can_delegate(k,site,p['key'])]
            messages[0]['content']+=' 你在'+site+'上作为协作节点。仅处理委派目标。写操作只可发起待确认请求，必须如实报告回执。权限与主节点相同。'
        else:
            peers=[v for v in self.view(k)['nodes'] if v!=site]
            if peers:
                plugins.append(dict(key='delegate',name='向在线 Pi 节点委派子任务，写入须已授权并由用户确认',
                   hint='终端|完整子任务。可用终端 '+','.join(peers)+'。用户指定委派时由该节点执行，不得绕过拒绝。'))
                messages[0]['content']+=' 你正在'+site+'执行。用户明确指定其他节点协作或独立分析时用 kernel_delegate 委派，自行汇总结果。'
        if proactive and parent is None:
            plugins.append(dict(key='outcome',name='结束本次主动评估，记录选择和面向用户的简短结论',
                hint='quiet|理由 或 notify|提醒正文 或 later|分钟|复查说明 或 handoff|节点|交接说明。最终选择只提交一次。'))
        permitted={p['key'] for p in plugins}
        answer=''
        async def emit(e):
            nonlocal answer
            answer+=e['text']
            if len(answer)>12000:raise ValueError()
            if parent is not None:return
            self.update(k,uid,answer=answer)
            self.notify(k,uid,'assistant.delta',e['text'])
            self.publish(k,False)
        async def invoke(call):
            self.valid(k,uid)
            if proactive and not self.b.initiative.allowed(k):raise ValueError()
            if call['kind']=='progress':return [job for job in kernel.snapshot(k)['jobs'] if job['kind'] in kernel.allowed(k)][:5]
            if call['kind'] not in permitted:raise ValueError()
            if call['kind']=='outcome':return self.b.initiative.outcome(k,uid,call['arg'])
            if call['kind']=='delegate':
                peer,goal=call.get('arg','').split('|',1)
                if peer not in peers or not goal.strip() or len(goal)>600:raise ValueError()
                helpers.append(dict(site=peer,phase='running'))
                self.update(k,uid,helpers=json.dumps(helpers))
                self.publish(k)
                try:
                    async with asyncio.timeout(32):
                        response=await self.execute(k,dict(uid=uid,owner=peer,question=goal),trace)
                    helpers[-1]['phase']='done'
                    return dict(source=peer,result=response)
                except (ValueError,KeyError,TimeoutError):
                    helpers[-1]['phase']='failed'
                    return dict(source=peer,error='协作节点未完成，请核对已收到的回执')
                finally:
                    self.update(k,uid,helpers=json.dumps(helpers))
                    self.publish(k)
            nonce=hashlib.sha256((uid+':'+str(len(trace))).encode()).hexdigest()
            request=dict(op='run',kind=call['kind'],arg=call.get('arg',''),nonce=nonce)
            origin='initiative' if proactive else 'agent'
            if parent is None:job=kernel.act(k,request,origin)
            else:
                with self.db:job=kernel.submit(k,request,origin,site)
            trace.append(job['id'])
            self.update(k,uid,trace=json.dumps(trace))
            self.publish(k)
            for _ in range(56):
                if job['state'] not in ('queued','running'):break
                await asyncio.sleep(.2)
                self.valid(k,uid)
                kernel.tick(k)
                job=next(j for j in kernel.jobs(k) if j['id']==job['id'])
            self.publish(k)
            return kernel.view(job)
        if site=='vps':
            return (await self.b.pi.request(k,dict(type='chat',messages=messages,plugins=plugins),emit,invoke))['answer']

        # The selected node owns Pi's tool validation, call order and continuation.
        # The proxy only executes a request matching an actual model tool call.
        rid=secrets.token_hex(16)
        seq=0
        async def step(op,**fields):
            nonlocal seq
            packet=dict(turn=rid,seq=seq,op=op,**fields)
            seq+=1
            return await self.exchange(k,site,uid,packet)
        event=await step('start',text=text,plugins=plugins)
        trail=[]
        count=0
        while True:
            self.valid(k,uid)
            if event['type']!='infer' or event['observations']!=count:raise ValueError()
            msg=await self.b.pi.request(k,dict(type='step',messages=messages,plugins=plugins,
                trail=trail),emit)
            trail.append(msg)
            calls=[c for c in msg['content'] if c['type']=='toolCall']
            event=await step('model',message=dict(content=msg['content'],stopReason=msg['stopReason']))
            if not calls:
                if event['type']!='done' or not answer.strip():raise ValueError()
                return answer
            for c in calls:
                if event['type']!='tool' or c['id']!=event['id'] or c['name']!='kernel_'+event['kind'] or event.get('arg','')!=c['arguments'].get('arg',''):raise ValueError()
                count+=1
                try:
                    data=await invoke(event)
                    error=False
                except (ValueError,KeyError,TypeError):
                    data='未获授权或参数错误'
                    error=True
                trail.append(dict(role='toolResult',toolCallId=c['id'],toolName=c['name'],isError=error,
                    content=[dict(type='text',text=json.dumps(data,ensure_ascii=False))],timestamp=int(time.time()*1000)))
                event=await step('result',data=data,error=error)
        raise ValueError()
