"""Check stored results independently, then replay using the original inputs."""
import csv,json,sys,tempfile
from collections import Counter
from fractions import Fraction
from pathlib import Path
from inputs import sha,read
from clean import run,number

def verify(src,rules,folder):
    manifest=read(folder/"manifest.json")
    names=("clean.csv","masked.csv","audit.json","ledger.csv","qc.json","report.md","rules.json")
    for name in names:
        if sha((folder/name).read_bytes())!=manifest.get(name):
            raise ValueError("changed file: "+name)
    q=json.loads((folder/"qc.json").read_text(encoding="utf8"))
    audit=read(folder/"audit.json")
    c=read(rules)
    with (folder/"clean.csv").open(encoding="utf8",newline="") as f:
        rows=list(csv.DictReader(f))
    with (folder/"ledger.csv").open(encoding="utf8",newline="") as f:
        ledger=list(csv.DictReader(f))
    with (folder/"masked.csv").open(encoding="utf8",newline="") as f:
        masked=list(csv.DictReader(f))
    if len(masked)!=len(audit) or any(r["_status"]!=e["status"] or
            r[c["value"]]!=(e["normalized"] if e["status"]=="keep" else "") for r,e in zip(masked,audit)):
        raise ValueError("masked rows mismatch")
    if len(rows)!=q["kept"] or len(ledger)!=len(audit) or len(audit)!=q["rows"] or Counter(e["status"] for e in audit)!=q["counts"]:
        raise ValueError("count mismatch")
    actual=Counter((e["source"]["file"],e["source"]["column"],e["metric"],e["status"]) for e in audit)
    reported=Counter()
    for f in q["field_qc"]:
        if f["rows"]!=sum(f["counts"].values()) or f["kept"]!=f["counts"].get("keep",0):
            raise ValueError("field count mismatch")
        for status,n in f["counts"].items():
            reported[f["file"],f["column"],f["metric"],status]+=n
    if actual!=reported:
        raise ValueError("field allocation mismatch")
    seen=set()
    for i,(entry,line) in enumerate(zip(audit,ledger),1):
        if entry["record"]!=i or line["record"]!=str(i) or line["status"]!=entry["status"]:
            raise ValueError(f"ledger mismatch at {i}")
        if entry["status"]!="keep":
            continue
        row=rows[len(seen)]
        key=tuple(row[k] for k in [*c["keys"],c["metric"]])
        if key in seen or key!=tuple(entry["key"]+[entry["metric"]]):
            raise ValueError(f"key mismatch at {i}")
        seen.add(key)
        rule=c["metrics"][entry["metric"]]
        x=Fraction(row[c["value"]])
        if row[c["unit"]]!=rule["target"] or (x-Fraction(entry["offset"]))/Fraction(entry["scale"])!=Fraction(entry["input_number"]):
            raise ValueError(f"non-reversible value at {i}")
        if "min" in rule and x<number(rule["min"]) or "max" in rule and x>number(rule["max"]):
            raise ValueError(f"out of range at {i}")
    if len(seen)!=len(rows):
        raise ValueError("extra clean rows")
    with tempfile.TemporaryDirectory() as tmp:
        run(src,rules,Path(tmp))
        for name in (*names,"manifest.json"):
            if (Path(tmp)/name).read_bytes()!=(folder/name).read_bytes():
                raise ValueError("replay mismatch: "+name)
    return q

if __name__=="__main__":
    q=verify(*map(Path,sys.argv[1:]))
    print(json.dumps(dict(replayed=True,rows=q["rows"],kept=q["kept"],status=q["status"])))
