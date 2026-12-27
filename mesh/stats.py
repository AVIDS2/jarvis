"""Portable CSV statistics contract. Python 3.10+, standard library only."""
import csv
import hashlib
import io
import math
import re
import statistics

MAX_BYTES = 512 * 1024
MAX_ROWS = 10000


def digest(data):
    return hashlib.sha256(data).hexdigest()


def parse(raw, threshold):
    if not (0 < len(raw) <= MAX_BYTES):
        raise ValueError("CSV 大小需在 1 B 至 512 KiB 之间")
    if type(threshold) not in (int, float) or not 0 <= threshold <= 1e12:
        raise ValueError("阈值需为 0 至 10¹² 之间的数字")
    try:
        reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        columns = next(reader, [])
        if not 1 <= len(columns) <= 16 or len(set(columns)) != len(columns):
            raise ValueError("需要 1 至 16 个不重名的列标题")
        if not all(re.fullmatch(r"[\w\u4e00-\u9fff][\w .%()/\-]{0,39}", c) for c in columns):
            raise ValueError("列名请以文字、数字或下划线开头，最多 40 个字符")
        values = [[] for _ in columns]
        for line, row in enumerate(reader, 2):
            if line > MAX_ROWS + 1:
                raise ValueError("数据行不能超过 10000 行")
            if len(row) != len(columns):
                raise ValueError(f"第 {line} 行列数不一致")
            for col, field in zip(values, row):
                try:
                    number = float(field)
                    if not math.isfinite(number) or abs(number) > 1e12:
                        raise ValueError()
                except ValueError:
                    raise ValueError(f"第 {line} 行包含空值或无效数字") from None
                col.append(number)
        if not values[0]:
            raise ValueError("没有数据行")
    except (UnicodeError, csv.Error):
        raise ValueError("请选择 UTF-8 的标准 CSV 文件") from None
    return columns, values


def analyze(raw, threshold):
    columns, values = parse(raw, threshold)
    return [{"column": name, "rows": len(v), "mean": round(statistics.fmean(v), 6),
             "min": min(v), "max": max(v), "above": sum(x > threshold for x in v)}
            for name, v in zip(columns, values)]


def report(rows, threshold):
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(["column", "rows", "mean", "min", "max", "threshold", "above"])
    for row in rows:
        writer.writerow([row[k] for k in ("column", "rows", "mean", "min", "max")]
                        + [threshold, row["above"]])
    return out.getvalue().encode("utf-8-sig")
