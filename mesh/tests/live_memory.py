"""Opt-in, synthetic memory fixture. Does not send notebook data to a model."""
import sys
from pathlib import Path
import uuid

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from launch import direct
from island import run

def main():
    hub=direct()
    text="QA-"+uuid.uuid4().hex[:10]
    uid=hub.call("notebook",op="save",text=text,voice=False)["id"]
    try:
        assert text not in run("recall")["notes"]
        hub.call("notebook",op="save",id=uid,revision=1,text=text,voice=True)
        assert text in run("recall")["notes"]
        hub.call("notebook",op="save",id=uid,revision=2,text=text,voice=False)
        assert text not in run("recall")["notes"]
    finally:
        note=next((n for n in hub.call("state")["ambient"]["notes"] if n["id"]==uid),None)
        if note:
            hub.call("notebook",op="forget",id=uid,revision=note["revision"])
    assert not any(n["id"]==uid for n in hub.call("state")["ambient"]["notes"])
    print("PASS explicit voice opt-in, recall, revoke and delete on real hub")

if __name__=="__main__":
    main()
