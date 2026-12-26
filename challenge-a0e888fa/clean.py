"""TraceClean 2.1. Deterministic processing of transcribed aggregate tables."""
import csv, json, re, sys, tempfile
from collections import Counter,defaultdict
from datetime import datetime, timezone
from decimal import Decimal, localcontext
from fractions import Fraction
from pathlib import Path
from statistics import median
from inputs import load, read, dump, require, sha

NUM=r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?"
TRANS=str.maketrans("０１２３４５６７８９＋－−．Ｅｅ","0123456789+--.Ee")
def literal(s):
    return str(s).strip().translate(TRANS)

def unit(s):
    return s.strip().replace("µ","μ")

def number(s):
    s=literal(s)
    if len(s)>1100 or not re.fullmatch(NUM,s):
        raise ValueError("invalid number")
    d=Decimal(s)
    if abs(d.as_tuple().exponent)>1000 or len(d.as_tuple().digits)>1000:
        raise ValueError("unsupported precision")
    return Fraction(d)

def exact(x):
    with localcontext() as ctx:
        ctx.prec=5000
        value=format(Decimal(x.numerator)/Decimal(x.denominator),"f")
    return value.rstrip("0").rstrip(".") if "." in value else value

def mapping(d,normalize):
    out={normalize(k):v for k,v in d.items()}
    if len(out)!=len(d):
        raise ValueError("ambiguous normalized rule")
    return out

def compile_rules(c):
    if not c["metrics"] or set(c.get("aliases",{}).values())-set(c["metrics"]) or set(c.get("aliases",{}))&set(c["metrics"]):
        raise ValueError("invalid metrics or aliases")
    for name,r in c["metrics"].items():
        require(r,"target units missing min max decimal embedded tolerance iqr basis numeric_missing","metric "+name)
        r["units"]=mapping(r["units"],unit)
        for label,pair in r["units"].items():
            if not label or not isinstance(pair,list) or len(pair)!=2 or number(pair[0])<=0:
                raise ValueError("invalid unit rule "+label)
        if list(map(number,r["units"][unit(r["target"])]))!=[1,0]:
            raise ValueError("target must map to itself")
        r["missing"]=mapping(r.get("missing",{}),literal)
        if any(not isinstance(reason,str) or not reason.strip() for reason in r["missing"].values()):
            raise ValueError("empty missing reason")
        for k in ("min","max","tolerance"):
            if k in r:
                r[k]=number(r[k])
        if ("min" in r and "max" in r and r["min"]>r["max"]) or r.get("tolerance",0)<0:
            raise ValueError("invalid bounds")
        if r.get("decimal",".") not in [".",","] or any(type(r.get(k,False))!=bool for k in ("embedded","iqr","numeric_missing")):
            raise ValueError("invalid parsing option")
        r["_codes"]={}
        if r.get("numeric_missing"):
            for text,reason in r["missing"].items():
                try:
                    code=number(text.replace(",",".") if r.get("decimal")=="," else text)
                except ValueError:
                    continue
                if r["_codes"].setdefault(code,reason)!=reason:
                    raise ValueError("contradictory numeric missing codes")

def split_value(s,r):
    # A complete number takes precedence over a suffix such as dimensionless "1".
    if not r.get("embedded") or s in r["missing"] or re.fullmatch(r"(?:[<>]=?|[≤≥])?\s*"+NUM,s.replace(",",".")):
        return s,None
    for k in sorted(r["units"],key=len,reverse=True):
        if unit(s).endswith(k):
            prefix=s[:-len(k)]
            if prefix.strip() and (not k[0].isdigit() or prefix[-1].isspace()):
                return prefix.strip(),k
    return s,None

def missing_reason(s,r):
    if not s or s in r["missing"]:
        return r["missing"].get(s,"blank")
    if r.get("decimal")==",":
        if "." in s:
            return None
        s=s.replace(",",".")
    if r["_codes"]:
        try:
            return r["_codes"].get(number(s))
        except ValueError:
            pass
    return None

def process(e,c):
    raw=e["raw"]
    key=[]
    flags=e["flags"]
    for k in c["keys"]:
        s=raw[k].strip()
        if k in c.get("casefold",[]):
            s=s.casefold()
        if s and k in c.get("dates",{}):
            try:
                t=datetime.strptime(s,c["dates"][k])
                if t.tzinfo:
                    t=t.astimezone(timezone.utc)
                s=t.isoformat()
            except ValueError:
                flags.append("invalid_date")
        key.append(s)
    m=raw[c["metric"]].strip()
    m=c.get("aliases",{}).get(m,m)
    s=literal(raw[c["value"]])
    u=unit(raw[c["unit"]])
    e.update(key=key,metric=m,normalized=None,target=None,converted=False)
    if not all(key) or not m:
        flags.append("missing_key")
    r=c["metrics"].get(m)
    if not r:
        flags.append("unknown_metric")
        return
    e.update(target=r["target"],basis=r.get("basis",c.get("basis","rules.json / metrics / "+m)))
    if e["raw_value"]!=raw[c["value"]]:
        old,_=split_value(literal(e["raw_value"]),r)
        if missing_reason(old,r) or old.startswith(("<",">","≤","≥")):
            raise ValueError(f"record {e['record']}: cannot replace missing or censored observation")
    s,suffix=split_value(s,r)
    if suffix:
        if u and suffix!=u:
            flags.append("unit_mismatch")
        u=suffix
        e["embedded_unit"]=u
    reason=missing_reason(s,r)
    if reason:
        flags.append("missing:"+reason)
        if u and u not in r["units"]:
            flags.append("unknown_unit")
        return
    if r.get("decimal")==",":
        if "." in s:
            flags.append("invalid_numeric")
            return
        s=s.replace(",",".")
    censored=re.fullmatch(r"(<=|>=|<|>|≤|≥)\s*("+NUM+")",s)
    if censored:
        flags.append("missing:censored")
        e["operator"]=censored[1]
        s=censored[2]
    if u not in r["units"]:
        flags.append("unknown_unit")
    try:
        n=number(s)
    except (ValueError,ArithmeticError):
        flags.append("invalid_numeric")
        return
    if u not in r["units"] or "unit_mismatch" in flags:
        return
    a,b=map(number,r["units"][u])
    x=n*a+b
    e.update(scale=exact(a),offset=exact(b),input_number=exact(n))
    if censored:
        e["limit_target"]=exact(x)
        return
    e.update(normalized=exact(x),converted=raw[c["unit"]]!=r["target"] or x!=n)
    if ("min" in r and x<r["min"]) or ("max" in r and x>r["max"]):
        flags.append("outside_qc")

def classify(records,c):
    groups=defaultdict(list)
    excluded=set()
    dimensions=set(c["keys"]+[c["metric"],c["value"],c["unit"]]+c.get("ignore_context",[]))
    for e in records:
        process(e,c)
        e["flags"]=list(dict.fromkeys(e["flags"]))
        identity=(*e["key"],e["metric"])
        if e["flags"]:
            e["status"]=e["flags"][0]
            if all(identity) and not {"invalid_date","unmatched_lookup"}&set(e["flags"]):
                excluded.add(identity)
        else:
            groups[identity].append(e)
    kept=defaultdict(list)
    for identity,g in groups.items():
        values=[Fraction(Decimal(e["normalized"])) for e in g]
        m=g[0]["metric"]
        spread=max(values)-min(values)
        context=set().union(*(e["raw"] for e in g))-dimensions if len(g)>1 else set()
        diff=sorted(k for k in context if len({e["raw"].get(k) for e in g})>1)
        conflict=bool(diff) or spread>c["metrics"][m].get("tolerance",0)
        for i,e in enumerate(g):
            if diff:
                e["context_diff"]=diff
                e["flags"].append("context_conflict")
            if identity in excluded:
                e["flags"].append("mixed_quality")
            e.update(group_first=g[0]["record"],group_size=len(g),spread=exact(spread))
            e["status"]="conflict" if conflict else ("duplicate" if i else "keep")
            if conflict:
                e["flags"].append("conflict")
            if not conflict and spread:
                e["flags"].append("within_tolerance")
            if e["status"]=="keep":
                kept[m].append(e)
    diagnostics={}
    for m,r in c["metrics"].items():
        if not r.get("iqr"):
            continue
        vals=sorted(Fraction(Decimal(e["normalized"])) for e in kept[m])
        n=len(vals)
        if n<4:
            diagnostics[m]=dict(n=n,reason="n<4")
            continue
        q1,q3=median(vals[:n//2]),median(vals[-(n//2):])
        delta=(q3-q1)*Fraction(3,2)
        diagnostics[m]=dict(n=n,q1=exact(q1),q3=exact(q3),lower=exact(q1-delta),upper=exact(q3+delta))
        for e in kept[m]:
            if not q1-delta<=Fraction(Decimal(e["normalized"]))<=q3+delta:
                e["flags"].append("iqr_review")
    return diagnostics

def write_masked(out,fields,records,c):
    extra=["_record","_status","_source","_row","_column"]
    if set(extra)&set(fields):
        raise ValueError("rename reserved provenance fields: "+str(set(extra)&set(fields)))
    with (out/"masked.csv").open("w",newline="",encoding="utf8") as f:
        w=csv.DictWriter(f,fields+extra)
        w.writeheader()
        for e in records:
            loc=e["source"]
            row=project(e,c)
            if e["status"]!="keep":
                row[c["value"]]=""
            w.writerow({**row,"_record":e["record"],"_status":e["status"],"_source":loc["file"],
                        "_row":loc["row"],"_column":loc["column"]})

def project(e,c):
    return {**e["raw"],**dict(zip(c["keys"],e["key"])),c["metric"]:e["metric"],
            c["value"]:e["normalized"],c["unit"]:e["target"]}

def summarize(rows):
    counts=Counter(e["status"] for e in rows)
    flags=Counter(f for e in rows for f in e["flags"])
    missing=sum(n for k,n in flags.items() if k.startswith("missing:"))
    return dict(rows=len(rows),kept=counts["keep"],counts=dict(counts),flags=dict(flags),
                converted=sum(e["converted"] for e in rows),missing=missing,
                missing_rate=missing/len(rows) if rows else None,
                duplicate_groups=len({e["group_first"] for e in rows if e["status"]=="duplicate"}),
                conflict_groups=len({e["group_first"] for e in rows if e["status"]=="conflict"}))

def run(src,rules,out):
    c=read(rules)
    dump(out/"rules.json",c)
    compile_rules(c)
    fields,records,meta,unused=load(src,c)
    diag=classify(records,c)
    buckets=defaultdict(list)
    fields_by_source=defaultdict(list)
    for e in records:
        buckets[e["metric"]].append(e)
        fields_by_source[(e["source"]["file"],e["source"]["column"],e["metric"])].append(e)
        if e["status"]=="keep":
            e["changes"]={k:[e["raw"][k],v] for k,v in project(e,c).items() if v!=e["raw"][k]}
    dump(out/"audit.json",records)
    write_masked(out,fields,records,c)
    with (out/"clean.csv").open("w",newline="",encoding="utf8") as f:
        w=csv.DictWriter(f,fields)
        w.writeheader()
        w.writerows(project(e,c) for e in records if e["status"]=="keep")
    with (out/"ledger.csv").open("w",newline="",encoding="utf8") as f:
        w=csv.writer(f)
        w.writerow(["record","file","row","column","key","metric","raw_value","raw_unit","candidate","target","status","flags","group_first","operator","limit_target","context_diff","evidence"])
        for e in records:
            loc=e["source"]
            w.writerow([e["record"],loc["file"],loc["row"],loc["column"],json.dumps(e["key"],ensure_ascii=False),
                        e["metric"],e["raw_value"],e["raw_unit"],e["normalized"],e["target"],e["status"],
                        "|".join(e["flags"]),e.get("group_first"),e.get("operator"),e.get("limit_target"),
                        "|".join(e.get("context_diff",[]))," | ".join(x["evidence"] for x in e["repairs"])])
    with (out/"clean.csv").open(encoding="utf8",newline="") as f:
        actual=list(csv.DictReader(f))
    saved=json.loads((out/"audit.json").read_text(encoding="utf8"))
    expected=[{k:row.get(k,"") for k in fields} for row in (project(e,c) for e in saved if e["status"]=="keep")]
    if saved!=records or actual!=expected:
        raise RuntimeError("readback mismatch")
    review=[e["record"] for e in records if e["status"] not in ("keep","duplicate") or e["flags"] or e["repairs"]]
    hashes={n:sha((out/n).read_bytes()) for n in ["rules.json","audit.json","ledger.csv","clean.csv","masked.csv"]}
    hashes.update({n:sha(Path(__file__).with_name(n).read_bytes()) for n in ["clean.py","inputs.py"]})
    stats={m:summarize(buckets[m]) for m in sorted(set(c["metrics"])|set(buckets))}
    absent=[m for m,s in stats.items() if not s["rows"]]
    summary=summarize(saved)
    if summary["kept"]!=len(actual) or sum(summary["counts"].values())!=len(records):
        raise RuntimeError("count mismatch")
    field_qc=[dict(file=f,column=k,metric=m,repairs=sum(bool(e["repairs"]) for e in entries),**summarize(entries))
              for (f,k,m),entries in fields_by_source.items()]
    q=dict(version="2.1",case_id=c.get("case_id"),status="review" if review or unused or absent else "ok",field_qc=field_qc,
           source=src.name,inputs=meta,sha256=hashes,python=sys.version,**summary,
           by_metric={m:s["counts"] for m,s in stats.items()},metrics=stats,diagnostics=diag,
           fields=meta[0]["fields"] if len(meta)==1 else {},review=review,unused_lookup=unused,absent_metrics=absent,
           reconciled=True)
    dump(out/"qc.json",q)
    lines=["# 数据质量报告","",f"输入 {q['rows']} 个测量单元，保留 {q['kept']} 个，需复核 {len(review)} 个。",
           "分母为各指标原始测量格数（含重复）。主处置互斥，问题标签可重叠。换算含后续排除项。",
           "","|指标|输入|保留|缺失/删失|缺失率|越界|等值或容差重复|冲突行|换算|","|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for m,s in stats.items():
        rate=f"{s['missing_rate']:.2%}" if s["rows"] else "—"
        lines.append("|"+"|".join(map(str,[m.replace("|",r"\|"),s["rows"],s["kept"],s["missing"],rate,s["flags"].get("outside_qc",0),
                                            s["counts"].get("duplicate",0),s["counts"].get("conflict",0),s["converted"]]))+"|")
    lines+=["","## 按原表和字段追踪","","|文件|字段|指标|测量格|保留|缺失/删失|越界|重复行|冲突行|换算|涉及修正|",
            "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for f in field_qc:
        row=[f["file"],f["column"],f["metric"],f["rows"],f["kept"],f["missing"],f["flags"].get("outside_qc",0),
             f["counts"].get("duplicate",0),f["counts"].get("conflict",0),f["converted"],f["repairs"]]
        lines.append("|"+"|".join(str(x).replace("|",r"\|").replace("\n"," ") for x in row)+"|")
    lines+=["","仅 clean.csv 用于下游。ledger.csv 为全量台账，候选值不代表有效结果。详见 audit.json 的原始行、来源、规则与变更。",
            "冲突整组待查，统计离群只标记并保留。缺失、删失和无效值不填补。未匹配键、缺席指标、分布诊断与指纹见 qc.json。"]
    (out/"report.md").write_text("\n".join(lines)+"\n",encoding="utf8",newline="\n")
    artifacts=("audit.json","clean.csv","ledger.csv","masked.csv","qc.json","report.md","rules.json")
    dump(out/"manifest.json",{name:sha((out/name).read_bytes()) for name in artifacts})

def main():
    src,rules,dest=map(Path,sys.argv[1:])
    dest.mkdir(parents=True,exist_ok=False)
    try:
        with tempfile.TemporaryDirectory(dir=dest) as temp:
            run(src,rules,Path(temp))
            for p in sorted(Path(temp).iterdir(),key=lambda p:p.name=="manifest.json"):
                p.rename(dest/p.name)
    except Exception as exc:
        dump(dest/"qc.json",dict(status="failed",kind=type(exc).__name__,error=str(exc)))
        print(type(exc).__name__,str(exc),file=sys.stderr)
        sys.exit(1)

if __name__=="__main__":
    main()
