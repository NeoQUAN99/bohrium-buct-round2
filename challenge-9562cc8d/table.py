"""Keep independent sample identities, SQL and row-level evidence."""
import csv,hashlib,sqlite3,math,re
from contextlib import closing
from collections import defaultdict,Counter
from pathlib import Path
from decimal import Decimal,InvalidOperation

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def database(path):
    db=sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True)
    db.execute("pragma query_only=on")
    return db

def schema(path):
    with closing(database(path)) as db:
        return {name:list(db.execute("select name,type,pk from pragma_table_info(?)",(name,)))
                for name, in db.execute("select name from sqlite_master where type in ('table','view') order by name")}

def read_table(path,p):
    if "sql" in p:
        if not re.match(r"^\s*(select|with)\b",p["sql"],re.I):
            raise ValueError("only read-only SELECT allowed")
        with closing(database(path)) as db:
            cur=db.execute(p["sql"],p.get("params",[]))
            header=[k[0] for k in cur.description]
            data=list(cur)
    else:
        with Path(path).open(encoding=p.get("encoding","utf-8-sig"),newline="") as f:
            reader=csv.reader(f,delimiter=p.get("delimiter",","),strict=True)
            header=next(reader,[])
            data=[r for r in reader if r]
    if not header or len(set(header))!=len(header) or any(not k.strip() for k in header):
        raise ValueError("ambiguous columns")
    if any(len(r)!=len(header) for r in data):
        raise ValueError("ragged record")
    return header,[dict(zip(header,r)) for r in data]

def select(path,p,cat,num):
    header,data=read_table(path,p)
    ids=p.get("id_columns",[])
    if not isinstance(ids,list) or not all(isinstance(k,str) and k for k in ids):
        raise ValueError("id_columns must be an array of column names")
    literal,numeric=defaultdict(set),defaultdict(set)
    for k,codes in p.get("missing",{}).items():
        if not isinstance(codes,list):raise ValueError("missing codes must be arrays")
        for code in codes:
            if k in num and type(code) in (int,float):
                if not math.isfinite(code):raise ValueError("invalid missing code")
                numeric[k].add(Decimal(str(code)))
            else:
                s=str(code).strip()
                literal[k].add(s.replace("−","-") if k in num else s)
    cols=cat+num
    if len(set(cols))!=len(cols) or len(set(ids))!=len(ids):
        raise ValueError("overlapping variables")
    units=p.get("unit_rules",{})
    for k,r in units.items():
        if k not in num or r["column"] not in header or not r["target"] or r["map"].get(r["target"])!=[1,0]:
            raise ValueError("invalid unit mapping")
        if k in p.get("units",{}) and r["target"]!=p["units"][k]:
            raise ValueError("inconsistent declared units")
        for scale,offset in r["map"].values():
            if not (math.isfinite(scale) and math.isfinite(offset) and scale>0):
                raise ValueError("invalid conversion")
    for k,(lo,hi) in p.get("bounds",{}).items():
        if k not in num or lo is not None and hi is not None and lo>hi:
            raise ValueError("bad bounds")
    absent=set(ids+cols+list(p.get("missing",{})))-set(header)
    if absent: raise ValueError("missing columns "+str(sorted(absent)))
    where=p.get("where",{})
    for k,v in where.items():
        if k not in header or not isinstance(v,list) or not v or not all(isinstance(x,str) for x in v):
            raise ValueError("where needs lists of allowed source strings")
    grouped=defaultdict(list)
    ledger=[]
    for i,raw in enumerate(data,1):
        row,errors={},{}
        for k in dict.fromkeys(ids+cols):
            v="" if raw[k] is None else str(raw[k]).strip()
            if k in num:v=v.replace("−","-")
            if not v or v in literal[k]:
                errors[k]="missing"; continue
            if k not in num:
                row[k]=v; continue
            try:
                if "_" in v: raise ValueError()
                parsed=Decimal(v)
                if not parsed.is_finite():raise ValueError()
                if parsed in numeric[k]:
                    errors[k]="missing";continue
                x=float(parsed)
                if x==0 and not parsed.is_zero():raise ValueError()
                if k in units:
                    r=units[k]
                    label=str(raw[r["column"]]).strip()
                    if label not in r["map"]:
                        errors[k]="unknown unit"; continue
                    a,b=r["map"][label]
                    adjusted=parsed*Decimal(str(a))+Decimal(str(b))
                    x=float(adjusted)
                    if x==0 and not adjusted.is_zero():raise ValueError()
                if not math.isfinite(x): raise ValueError()
            except (ValueError,ArithmeticError):
                errors[k]="invalid numeric"; continue
            lo,hi=p.get("bounds",{}).get(k,[None,None])
            if lo is not None and x<lo or hi is not None and x>hi:
                errors[k]="outside bounds"; continue
            row[k]=x
        key=tuple(str(raw[k]).strip() for k in ids)
        e=dict(record=i,id=dict(zip(ids,key)),raw=raw,values=row,reasons=errors)
        ledger.append(e)
        if ids and not any(k in errors for k in ids):
            grouped[key].append(e)
    for g in grouped.values():
        if len(g)<2:continue
        same=all(e["raw"]==g[0]["raw"] for e in g)
        for e in (g[1:] if same else g):
            e["reasons"]["_id"]="duplicate" if same else "conflicting key"
    for e in ledger:
        for k,allowed in where.items():
            if e["raw"][k] is None or str(e["raw"][k]).strip() not in allowed:
                e["reasons"]["filter:"+k]="outside subset"
    valid=[(e["record"],e["id"],e["values"]) for e in ledger if not e["reasons"]]
    excluded=[e for e in ledger if e["reasons"]]
    flow={}
    if cat:
        for e in ledger:
            label=e["values"].get(cat[0])
            if label is None:continue
            g=flow.setdefault(label,dict(input_n=0,analysis_n=0,excluded_n=0,issues=Counter()))
            g["input_n"]+=1
            g["excluded_n" if e["reasons"] else "analysis_n"]+=1
            g["issues"].update(k+":"+v for k,v in e["reasons"].items())
        for g in flow.values():g["exclusion_rate"]=g["excluded_n"]/g["input_n"]
    return valid,dict(source=Path(path).name,sha256=sha(path),columns=header,input_n=len(data),analysis_n=len(valid),
        flow=flow,unassigned_n=len(data)-sum(g["input_n"] for g in flow.values()) if cat else 0,
        excluded=excluded,exclusion_rate=len(excluded)/len(data) if data else None,
        issues=Counter(k+":"+v for e in excluded for k,v in e["reasons"].items()),
        identity=ids or "no declared key; equal values retained",ledger=ledger,
        schema=schema(path) if "sql" in p else None,sql=p.get("sql"),params=p.get("params",[]))
