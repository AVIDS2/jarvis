"""Deterministic sensor samples and an independent decimal reference."""
import csv
import hashlib
import json
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "fixtures"
BATCH = ROOT / "batch"


def oracle(path, bound=50):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        header, *records = list(csv.reader(stream))
    result = []
    for name, fields in zip(header, zip(*records)):
        values = [Decimal(v) for v in fields]
        result.append(dict(column=name, rows=len(values),
                           mean=float(round(sum(values)/len(values), 6)),
                           min=float(min(values)), max=float(max(values)),
                           above=len([x for x in values if x > bound])))
    return dict(sha=hashlib.sha256(path.read_bytes()).hexdigest(), bound=bound, result=result)


def generate():
    BATCH.mkdir(exist_ok=True)
    refs = {}
    for i in range(1, 11):
        path = BATCH / f"sensor-{i:02}.csv"
        records = ["温度,湿度,转速"] + [
            f"{(j*i%87)-16}.5,{(j+50+i)%101},{900+(j*13+i)%245}" for j in range(100*i)]
        path.write_bytes(("\n".join(records)+"\n").encode())
        refs[path.name] = oracle(path)
    old = ROOT / "sensor-07-old.csv"
    old.write_bytes((BATCH / "sensor-07.csv").read_bytes().replace(b"-16.5", b"-15.5", 1))
    refs[old.name] = oracle(old)
    (ROOT/"invalid.csv").write_bytes(b"temp,humidity\n22,NaN\n")
    (ROOT/"reference.json").write_text(json.dumps(refs, ensure_ascii=False, indent=2),
                                       encoding="utf-8")


if __name__ == "__main__":
    generate()
