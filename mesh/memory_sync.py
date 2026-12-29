"""Mirror explicit notes to a per-device Mem0 namespace inside the existing worker."""
import hashlib
import json
import threading
import time
from pathlib import Path


class Mirror:
    def __init__(self,memory,path,grants,manage):
        self.memory=memory
        self.path=Path(path)/'mobile-index.json'
        self.grants=grants
        self.manage=manage
        self.known=set(json.loads(self.path.read_text())) if self.path.exists() else set()
        self.live={}
        self.stop=threading.Event()

    def devices(self):
        return {'mobile_'+g['cloud']:g['cloud'] for g in self.grants().values()
                if g.get('mem0') and g.get('share') and g.get('cloud') and not g.get('retired')}

    def owners(self,user):
        if user!='local_user':
            return []
        try:
            return [u for u in self.devices() if self.live.get(u,0)>time.monotonic()]
        except (OSError,ValueError):
            return []

    def save(self):
        temp=self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(sorted(self.known)))
        temp.replace(self.path)

    def facts(self):
        rows=self.memory.get_all(user_id='local_user',limit=10000)['results']
        rows.sort(key=lambda r:str(r.get('updated_at') or r.get('created_at')),reverse=True)
        facts=[]
        for row in rows:
            text=row['memory'].strip()
            if 0<len(text)<=240:
                key=hashlib.sha256((row['id']+'\0'+text).encode()).hexdigest()[:32]
                facts.append(dict(id='m'+key,text=text))
            if len(facts)==24:break
        return facts

    def refresh(self):
        devices=self.devices()
        facts=self.facts() if devices else []
        for owner,key in list(devices.items()):
            try:
                result=self.manage('sync',key,facts=facts)
            except PermissionError:
                del devices[owner]
                continue
            except (TimeoutError,OSError):
                continue
            if owner not in self.devices():
                del devices[owner]
                continue
            if owner not in self.known:
                self.known.add(owner)
                self.save()
            desired={r['id']:r['text'] for r in result['notes'] if r.get('source')!='mem0'}
            desired.update({r['id']:r['text'] for r in result.get('habits',[])})
            for row in self.memory.get_all(user_id=owner,limit=128)['results']:
                note=(row.get('metadata') or {}).get('note_id')
                if note in desired and row['memory']==desired[note]:
                    del desired[note]
                else:
                    self.memory.delete(row['id'])
            for note,text in desired.items():
                self.memory.add(text,user_id=owner,metadata={'note_id':note},infer=False)
            self.live[owner]=time.monotonic()+45
        for owner in self.known-set(devices):
            self.live.pop(owner,None)
            self.memory.delete_all(user_id=owner)
            self.known.remove(owner)
            self.save()

    def run(self):
        while not self.stop.is_set():
            try:
                self.refresh()
            except Exception:
                # Never include a memory, credential or remote response in diagnostics.
                self.live.clear()
            self.stop.wait(12)
