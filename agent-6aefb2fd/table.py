"""Load a selected CSV or a single read-only SQLite SELECT and preserve row identity."""
import csv
import hashlib
import math
import sqlite3
from contextlib import closing
from pathlib import Path


def read_table(source, spec):
    source = Path(source)
    if "sql" in spec:
        statement = spec["sql"].strip()
        if statement.split(maxsplit=1)[0].lower() not in {"select", "with"}:
            raise ValueError("Use one read-only SELECT or WITH query")
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            conn.execute("PRAGMA query_only=ON")
            cursor = conn.execute(statement, spec.get("params", []))
            header = [d[0] for d in cursor.description]
            data = list(cursor)
    else:
        with source.open(encoding=spec.get("encoding", "utf-8-sig"), newline="") as file:
            reader = csv.reader(file, delimiter=spec.get("delimiter", ","), strict=True)
            header = next(reader, [])
            data = list(reader)
    if not header or len(header) != len(set(header)) or any(not name for name in header):
        raise ValueError("Empty or ambiguous headers")
    if any(len(row) != len(header) for row in data):
        raise ValueError("Ragged records")
    return header, [dict(zip(header, row)) for row in data]


def finite(raw, missing):
    if raw is None or str(raw).strip() in missing:
        raise ValueError("missing")
    try:
        x = float(raw)
    except (ValueError, TypeError) as error:
        raise ValueError("invalid number") from error
    if not math.isfinite(x):
        raise ValueError("nonfinite number")
    return x


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def select(source, spec, categoricals, numerics):
    header, rows = read_table(source, spec)
    needed = list(dict.fromkeys([*categoricals, *numerics, *spec.get("id_columns", [])]))
    absent = [k for k in needed if k not in header]
    if absent:
        raise ValueError(f"Missing required columns {absent}")
    valid, exclusions = [], []
    for index, row in enumerate(rows, 1):
        errors = {}
        subsets = {}
        for key in categoricals:
            v = row[key]
            if v is None or str(v).strip() in spec.get("missing", {}).get(key, [""]):
                errors[key] = "missing category"
            else:
                subsets[key] = str(v).strip()
        for key in numerics:
            try:
                v = finite(row[key], spec.get("missing", {}).get(key, [""]))
                lower, upper = spec.get("bounds", {}).get(key, [None, None])
                if (lower is not None and v < lower) or (upper is not None and v > upper):
                    raise ValueError("outside configured bounds")
                subsets[key] = v
            except ValueError as error:
                errors[key] = str(error)
        identity = {k: row[k] for k in spec.get("id_columns", [])}
        if errors:
            exclusions.append({"record": index, "id": identity, "raw": {k: row[k] for k in errors},
                               "reasons": errors})
        else:
            valid.append((index, identity, subsets))
    assert len(valid) + len(exclusions) == len(rows)
    return valid, dict(source=Path(source).name, sha256=sha(source), columns=header, input_n=len(rows),
                       analysis_n=len(valid), excluded=exclusions,
                       sql=spec.get("sql"), params=spec.get("params", []))
