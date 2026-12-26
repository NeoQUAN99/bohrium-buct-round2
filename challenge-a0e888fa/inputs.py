"""Read literal text, keep cell coordinates and bind repairs to exact originals."""
import csv, hashlib, io, json
from pathlib import Path
from collections import Counter

def sha(data):
    return hashlib.sha256(data).hexdigest()

def unique(pairs):
    result = {}
    for k,v in pairs:
        if k in result:
            raise ValueError("duplicate JSON key: "+k)
        result[k] = v
    return result

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique,
                      parse_float=str, parse_constant=lambda v: int(v))

def dump(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf8",newline="\n")

def require(obj, allowed, where):
    extra = set(obj)-set(allowed.split())
    if extra:
        raise ValueError(f"unsupported {where}: {sorted(extra)}")

def table(path,opt,meta):
    data = path.read_bytes()
    if opt.get("sha256") and sha(data)!=opt["sha256"]:
        raise ValueError("source hash mismatch: "+path.name)
    encs = [opt["encoding"]] if opt.get("encoding") else ["utf-8-sig","gb18030","latin-1"]
    text, codec = None, None
    for enc in encs:
        try:
            cand = data.decode(enc)
            if "\x00" not in cand and "\ufffd" not in cand:
                text, codec = cand, enc
                break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError(f"damaged text or wrong encoding: {path.name}")
    sep = opt.get("delimiter",",")
    stream = csv.reader(io.StringIO(text,newline=""),delimiter=sep,strict=True)
    names = next(stream,[])
    if not names or any(not n.strip() for n in names) or len(set(names))!=len(names):
        raise ValueError("empty table or ambiguous headers: "+path.name)
    rows,blank = [],Counter()
    for cells in stream:
        if not cells:
            continue
        if len(cells)!=len(names):
            raise ValueError(f"ragged record {path.name}:{stream.line_num}")
        row = dict(zip(names,cells))
        rows.append((stream.line_num,row))
        blank.update(k for k,v in row.items() if not v.strip())
    meta.append(dict(file=str(path),sha256=sha(data),encoding=codec,delimiter=sep,rows=len(rows),
                     fields={k:dict(blank=blank[k],blank_rate=blank[k]/len(rows) if rows else None) for k in names}))
    return names,rows

def load(src,c):
    require(c,"keys casefold dates metric value unit metrics encoding delimiter sources corrections lookup basis aliases case_id ignore_context","rules")
    keys = c["keys"]
    m,v,u = [c[k] for k in ("metric","value","unit")]
    if not isinstance(keys,list) or not keys or len(set(keys+[m,v,u]))!=len(keys)+3 or not all(keys+[m,v,u]):
        raise ValueError("invalid key or field mapping")
    if not (set(c.get("casefold",[]))|set(c.get("dates",{}))) <= set(keys):
        raise ValueError("unknown key transform")
    ignore=c.get("ignore_context",[])
    if not isinstance(ignore,list) or set(ignore)&set(keys+[m,u,v]):
        raise ValueError("invalid ignore_context")
    meta, records, fields, fixes = [],[],[],{}
    for fix in c.get("corrections",[]):
        require(fix,"file row field old new evidence","correction")
        key = (fix["file"],fix["row"],fix["field"])
        if key in fixes or type(fix["row"])!=int or fix["row"]<1 or not fix["evidence"].strip() or not isinstance(fix["new"],str):
            raise ValueError("ambiguous correction")
        fixes[key]=fix
    lookup = c.get("lookup")
    index,used = {},set()
    if lookup:
        require(lookup,"file on add encoding delimiter sha256","lookup")
        if "sources" not in c:
            raise ValueError("lookup requires sources and an input directory")
        if not lookup["on"] or not lookup["add"]:
            raise ValueError("empty lookup fields")
        cols,rows = table(src/lookup["file"],lookup,meta)
        if not rows:
            raise ValueError("empty lookup")
        if not set(lookup["on"]+lookup["add"]) <= set(cols):
            raise ValueError("missing lookup fields")
        for line,row in rows:
            k = tuple(row[n] for n in lookup["on"])
            if k in index or not all(s.strip() for s in k):
                raise ValueError(f"ambiguous lookup key at line {line}")
            index[k]=(line,row)
    sources=c.get("sources",[dict(file=src.name)])
    seen=set()
    for spec in sources:
        require(spec,"file encoding delimiter rename wide sha256","source")
        name=spec["file"]
        path=src/name if "sources" in c else src
        if path.resolve() in seen:
            raise ValueError("repeated source file")
        seen.add(path.resolve())
        cols,rows=table(path,{**c,**spec},meta)
        rename=spec.get("rename",{})
        names=[rename.get(n,n) for n in cols]
        if len(set(names))!=len(names) or set(rename)-set(cols):
            raise ValueError("ambiguous rename")
        if lookup:
            if set(lookup["on"])-set(names) or set(lookup["add"]) & set(names):
                raise ValueError("lookup field collision or missing key")
            names=names+lookup["add"]
        wide=spec.get("wide",{})
        if wide:
            outcols=list(names)
            identities=set()
            dims=list(next(iter(wide.values())).get("dimensions",{}))
            if not set(dims)<=set(keys) or set(dims)&set(names):
                raise ValueError("wide dimensions must be new key columns")
            for col,opt in wide.items():
                require(opt,"metric unit unit_col dimensions","wide field")
                values=opt.get("dimensions",{})
                if set(values)!=set(dims) or not all(isinstance(t,str) and t.strip() for t in values.values()):
                    raise ValueError("inconsistent wide dimensions")
                label=opt["metric"].strip()
                identity=(c.get("aliases",{}).get(label,label),*(values[n].strip().casefold() if n in c.get("casefold",[]) else values[n].strip() for n in dims))
                if identity in identities:
                    raise ValueError("ambiguous wide identity: add time, statistic or replicate keys")
                identities.add(identity)
                if col not in names or ("unit" in opt)==("unit_col" in opt):
                    raise ValueError("invalid wide mapping: "+col)
                outcols.remove(col)
                if "unit_col" in opt:
                    if opt["unit_col"] not in names or opt["unit_col"] in wide:
                        raise ValueError("invalid unit column")
                    if opt["unit_col"] in outcols:
                        outcols.remove(opt["unit_col"])
            if set(outcols)&{m,u,v}:
                raise ValueError("wide mapping overwrites a field")
            outcols += dims+[m,v,u]
        else:
            outcols=names
        missing=set(keys+[m,v,u])-set(outcols)
        if missing:
            raise ValueError("missing columns "+str(sorted(missing)))
        if not rows:
            raise ValueError("empty table: "+name)
        fields.extend(n for n in outcols if n not in fields)
        for i,(line,original) in enumerate(rows,1):
            row,applied={},[]
            for col,val in original.items():
                fix=fixes.pop((name,i,col),None)
                if fix:
                    if val!=fix["old"] or not val.strip() or not fix["new"].strip():
                        raise ValueError("stale correction or blank substitution")
                    applied.append(fix)
                    val=fix["new"]
                row[rename.get(col,col)]=val
            loc=dict(file=name,row=i,line_end=line)
            flags=[]
            if lookup:
                k=tuple(row[n] for n in lookup["on"])
                match=index.get(k)
                if match:
                    used.add(k)
                    loc.update(lookup_file=lookup["file"],lookup_line=match[0])
                else:
                    flags.append("unmatched_lookup")
                row.update({n:match[1][n] if match else "" for n in lookup["add"]})
            for col,opt in (wide or {v:None}).items():
                raw={n:row[n] for n in outcols if n in row}
                if opt:
                    raw.update(opt.get("dimensions",{}))
                    raw.update({m:opt["metric"],v:row[col],u:opt["unit"] if "unit" in opt else row[opt["unit_col"]]})
                related=set(outcols)|{col}
                if opt and "unit_col" in opt:
                    related.add(opt["unit_col"])
                relevant=[fix for fix in applied if rename.get(fix["field"],fix["field"]) in related]
                original_col=next((k for k,t in rename.items() if t==col),col)
                unit_col=opt.get("unit_col") if opt else u
                original_unit=next((k for k,t in rename.items() if t==unit_col),unit_col)
                records.append(dict(record=len(records)+1,line_end=line,source={**loc,"column":original_col,"unit_column":original_unit},
                                    raw_value=original.get(original_col,raw[v]),raw_unit=original.get(original_unit,raw[u]),
                                    original={k:t for k,t in original.items() if rename.get(k,k) in related},
                                    raw=raw,repairs=relevant,flags=flags.copy()))
    if fixes or not records:
        raise ValueError("unused corrections or no measurements")
    if set(ignore)-set(fields):
        raise ValueError("unknown ignore_context field")
    return fields,records,meta,[list(k) for k in index if k not in used]
