"""One household. Pairing alone never grants access to the shared notebook."""
import re
import secrets
from pathlib import Path

from protocol import clock, require
from edge_load import Forecast

SCHEMA = """
CREATE TABLE IF NOT EXISTS notebook(
 id TEXT PRIMARY KEY, owner TEXT, text TEXT, created REAL, due REAL,
 voice INTEGER, revision INTEGER, ack INTEGER);
CREATE TABLE IF NOT EXISTS readers(device TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS preferences(slot INTEGER PRIMARY KEY, quiet INTEGER, route TEXT);
INSERT OR IGNORE INTO preferences VALUES(1,0,'auto');
CREATE TABLE IF NOT EXISTS alerts(
 id TEXT PRIMARY KEY, kind TEXT, created REAL, ack INTEGER DEFAULT 0);
"""
SENSOR_TTL = 11
ALERTS = {"heat":"开发板芯片温度偏高，建议暂停新增计算",
          "pressure":"开发板可用内存偏低，请检查负载",
          "return":"检测到活动，有未完成的跨端任务",
          "finished":"跨端统计已核验，可以查看结果",
          "stalled":"任务在等待电脑，请检查执行端或授权",
          "fault":"演示页验证失败，已恢复上次版本"}


def board():
    # Only host telemetry. A missing sensor is unknown, never zero or room temperature.
    temp = free = None
    try:
        zone = Path("/sys/class/thermal/thermal_zone0")
        if (zone/"type").read_text().strip()=="soc-thermal":
            value = int((zone/"temp").read_text()) / 1000
            if -40 <= value <= 150:
                temp = round(value,1)
    except (ValueError,OSError):
        pass
    try:
        free = int(re.search(r"MemAvailable:\s+(\d+)",Path("/proc/meminfo").read_text())[1])//1024
    except (OSError,TypeError,ValueError):
        pass
    return dict(soc_c=temp,free_mb=free)


def granted(db,who,role):
    return role=="admin" or bool(db.execute("SELECT 1 FROM readers WHERE device=?",(who,)).fetchone())


def notify(db,kind,now,uid=None):
    if uid is None:
        if db.execute("SELECT 1 FROM alerts WHERE kind=? AND created>?",(kind,now-900)).fetchone():
            return
        uid=secrets.token_hex(10)
    db.execute("INSERT OR IGNORE INTO alerts(id,kind,created) VALUES(?,?,?)",(uid,kind,now))


class Ambient:
    def __init__(self):
        self.sample={}
        self.forecast=Forecast()
        self.checked=None
        self.serial=None
        self.command=None
        self.foreground={}
        self.desktop_state="unknown"
        self.start=clock()
        self.hot=0
        self.low=0
        self.present_until=0

    def tick(self,db):
        now=clock()
        if self.checked is not None and now-self.checked<10:
            return
        self.checked=now
        self.sample=board()
        self.sample.update(self.forecast.observe(now,self.sample))
        self.hot=self.hot+1 if (self.sample["soc_c"] or 0)>=75 else 0
        free=self.sample["free_mb"]
        self.low=self.low+1 if free is not None and free<300 else 0
        if self.hot>=2: notify(db,"heat",now)
        if self.low>=2: notify(db,"pressure",now)
        for row in db.execute("SELECT id,phase FROM missions WHERE created>=? AND phase IN ('complete','reverted','paused') AND (phase!='complete' OR json_extract(data,'$.goal')='statistics') ORDER BY created DESC LIMIT 12",(max(self.start,now-86400),)):
            notify(db,{"complete":"finished","reverted":"fault","paused":"stalled"}[row["phase"]],now,"job-"+row["id"])
        db.execute("DELETE FROM alerts WHERE created<?",(now-172800,))

    def serial_event(self,db,b):
        now=clock()
        boot,seq,kind,motion=[b.get(k) for k in ("boot","seq","kind","motion")]
        require(isinstance(boot,str) and re.fullmatch("[0-9a-f]{8}",boot)
                and type(seq) is int and 0<seq<=4294967295 and type(motion) is bool
                and kind in ("beat","sense","stop","resume"))
        old=self.serial
        if old is None or old["boot"]!=boot or now-old["at"]>=SENSOR_TTL:
            require(kind=="beat","需重新握手",409)
            self.command=None
            self.present_until=0
        else:
            require(seq>old["seq"],"已处理或乱序",409)
        self.serial=dict(boot=boot,seq=seq,at=now,motion=motion)
        if motion:
            if now>=self.present_until and db.execute("SELECT 1 FROM tasks WHERE state IN ('running','planning','queued')").fetchone():
                notify(db,"return",now)
            self.present_until=now+45
        if kind in ("stop","resume"):
            self.command=dict(id=boot+"-"+str(seq),kind=kind,at=now)
        return {"ok":True}

    def view(self,db,who,role,b):
        now=clock()
        if b.get("visible") is True and role=="phone":
            self.foreground[who]=now
        if self.checked is None:
            self.tick(db)
        online=bool(self.serial and now-self.serial["at"]<SENSOR_TTL)
        allowed=granted(db,who,role)
        result=dict(**self.sample,c3=online,activity=online and now<self.present_until,
                    shared=allowed,notes=[],alerts=[])
        if not allowed:
            return result
        if role=="admin":
            result["readers"]=[r[0] for r in db.execute("SELECT device FROM readers")]
        prefs=db.execute("SELECT * FROM preferences WHERE slot=1").fetchone()
        result.update(quiet=bool(prefs["quiet"]),route=prefs["route"])
        mobile=[x[0] for x in db.execute("SELECT id FROM devices JOIN readers ON device=id WHERE revoked=0")
                if now-self.foreground.get(x[0],-1e9)<10]
        desktop=who=="admin" and b.get("island") is True
        if desktop:
            self.foreground["island"]=now
            idle=b.get("idle")
            self.desktop_state=idle if idle in ("active","idle","locked") else "unknown"
            if self.command and now-self.command["at"]<5 and online and self.desktop_state!="locked":
                result["command"]=self.command
                self.command=None
        here=now-self.foreground.get("island",-1e9)<12
        result["desktop_state"]=self.desktop_state if here else "unknown"
        here=here and self.desktop_state!="locked"
        target="island" if here else ""
        if mobile and (prefs["route"]=="phone" or
                       (prefs["route"]=="auto" and (not here or (not result["activity"] and self.desktop_state!="active")))):
            target=sorted(mobile)[0]
        if prefs["route"]=="phone" and not mobile: target=""
        result["destination"]="desktop" if target=="island" else "phone" if target else "inbox"
        result["prompt"]=not prefs["quiet"] and (desktop and target=="island" or who==target)
        for r in db.execute("SELECT * FROM notebook ORDER BY created DESC"):
            note=dict(r)
            note["mine"]=note.pop("owner")==who
            result["notes"].append(note)
            if note["due"] and note["due"]<=now and not note["ack"]:
                result["alerts"].append(dict(id=r["id"],kind="due",text=r["text"],created=r["due"]))
        for r in db.execute("SELECT id,kind,created FROM alerts WHERE ack=0 ORDER BY created DESC LIMIT 12"):
            label=ALERTS[r["kind"]]
            if r["id"].startswith("job-"):
                label+=" · "+r["id"][-6:]
            result["alerts"].append(dict(**dict(r),text=label))
        result["alerts"].sort(key=lambda x:x["created"],reverse=True)
        return result

    def edit(self,db,who,role,b):
        require(role in ("admin","phone"),"无权限",403)
        action=b.get("op")
        uid=b.get("id","")
        require(isinstance(uid,str) and len(uid)<=64)
        if action=="share":
            require(role=="admin" and type(b.get("enabled")) is bool,"仅管理端可授权",403)
            require(db.execute("SELECT 1 FROM devices WHERE role='phone' AND id=? AND revoked=0",(uid,)).fetchone())
            db.execute("INSERT OR IGNORE INTO readers VALUES(?)" if b["enabled"] else
                       "DELETE FROM readers WHERE device=?",(uid,))
        elif action=="prefs":
            require(role=="admin","仅管理端可更改",403)
            require(type(b.get("quiet")) is bool and b.get("route") in ("auto","phone","desktop"))
            db.execute("UPDATE preferences SET quiet=?,route=? WHERE slot=1",(b["quiet"],b["route"]))
        else:
            require(granted(db,who,role),"此设备未获共享授权",403)
            if action=="ack":
                db.execute("UPDATE alerts SET ack=1 WHERE id=?",(uid,))
                db.execute("UPDATE notebook SET ack=1 WHERE id=?",(uid,))
                return {"ok":True}
            require(action in ("save","forget"))
            if uid:
                note=db.execute("SELECT * FROM notebook WHERE id=?",(uid,)).fetchone()
                require(note and (role=="admin" or note["owner"]==who),"无编辑权限",403)
                require(note["revision"]==b.get("revision"),"内容已更新，请刷新",409)
            if action=="forget":
                require(uid)
                db.execute("DELETE FROM notebook WHERE id=?",(uid,))
            else:
                text=b.get("text")
                minutes=b.get("minutes",0)
                require(isinstance(text,str) and 1<=len(text.strip())<=240 and text.isprintable())
                require(type(minutes) is int and 0<=minutes<=525600)
                voice=b.get("voice",False)
                require(type(voice) is bool and (role=="admin" or not voice),"仅管理端可开放语音读取",403)
                now=clock()
                due=now+60*minutes if minutes else None
                if not uid:
                    require(db.execute("SELECT COUNT(*) FROM notebook").fetchone()[0]<64,"共享本已满，请先清理")
                    uid=secrets.token_hex(12)
                    db.execute("INSERT INTO notebook VALUES(?,?,?,?,?,?,1,0)",(uid,who,text.strip(),now,due,voice))
                else:
                    db.execute("UPDATE notebook SET text=?,created=?,due=?,voice=?,revision=revision+1,ack=0 WHERE id=?",
                               (text.strip(),now,due,voice,uid))
        return dict(ok=True,id=uid)
