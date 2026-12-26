"""Replay the analysis before exporting a case-bound result."""
import sys,math,re,json
from pathlib import Path,PureWindowsPath
from analyze import run,encode,read,report,sha
def relative(name):
    if not isinstance(name,str) or not name or "\\" in name or PureWindowsPath(name).drive or any(k in ("",".","..") for k in name.split("/")):
        raise ValueError("unsafe relative path")
    return name

def same(a,b):
    if isinstance(a,bool) or isinstance(b,bool):
        return type(a)==type(b) and a==b
    if isinstance(a,dict) and isinstance(b,dict):
        return a.keys()==b.keys() and all(same(a[k],b[k]) for k in a)
    if isinstance(a,list) and isinstance(b,list):
        return len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
    return a==b

def validate(spec,value,files,key="result"):
    if isinstance(spec,list):
        if key=="result" and all(isinstance(k,str) for k in spec):
            if not isinstance(value,dict):raise ValueError(key+" expected object")
            missing=set(spec)-set(value)
            if missing:raise ValueError(key+" missing "+str(sorted(missing)))
            return
        if not isinstance(value,list) or (len(spec)!=1 and len(spec)!=len(value)):
            raise ValueError(key+" array mismatch")
        for i,x in enumerate(value):
            validate(spec[0 if len(spec)==1 else i],x,files,f"{key}[{i}]")
        return
    types={"path","paths","object","array","number","integer","string","boolean","null"}
    aliases={"dict":"object","list":"array","float":"number","bool":"boolean","file":"path"}
    if isinstance(spec,str):
        spec=aliases.get(spec,spec)
        spec={"type":spec} if spec in types else {"type":"path","value":spec}
    if not isinstance(spec,dict):
        raise ValueError(key+" unsupported schema")
    t=spec.get("type")
    if isinstance(t,str):t=aliases.get(t,t)
    if not isinstance(t,str):
        if "properties" not in spec:
            spec={"properties":spec}
        t="object"
    if t not in types:
        raise ValueError(key+" unknown type "+t)
    if any(k in spec and not same(value,spec[k]) for k in ("value","const")) or "enum" in spec and not any(same(value,v) for v in spec["enum"]):
        raise ValueError(key+" unexpected value")
    if t=="object":
        if not isinstance(value,dict):
            raise ValueError(key+" expected object")
        props=spec.get("properties",{})
        req=spec.get("required")
        if not isinstance(req,list):
            req=[k for k,v in props.items() if not isinstance(v,dict) or v.get("required") is not False and not v.get("optional")]
        if set(req)-set(value):
            raise ValueError(key+" missing "+str(sorted(set(req)-set(value))))
        extra=set(value)-set(props)
        if key=="result":
            extra.discard("case_id")
        if spec.get("additionalProperties") is False and extra:
            raise ValueError(key+" extra fields")
        if isinstance(spec.get("additionalProperties"),dict):
            for k in extra:
                validate(spec["additionalProperties"],value[k],files,key+"."+k)
        for k in set(value)&set(props):
            validate(props[k],value[k],files,key+"."+k)
    elif t in ("array","paths"):
        if not isinstance(value,list) or len(value)<spec.get("minItems",0) or len(value)>spec.get("maxItems",len(value)):
            raise ValueError(key+" invalid array")
        if spec.get("uniqueItems") and len({json.dumps(x,sort_keys=True) for x in value})!=len(value):
            raise ValueError(key+" duplicate array items")
        for x in value:
            if t=="paths" or "items" in spec:
                validate(spec.get("items","path"),x,files,key+"[]")
    elif t=="path":
        if not isinstance(value,str) or relative(value.removeprefix("/app/output/")) not in files:
            raise ValueError(key+" missing artifact")
    elif t=="number":
        if type(value) not in (int,float) or not math.isfinite(value):
            raise ValueError(key+" expected finite number")
    elif type(value)!={"integer":int,"string":str,"boolean":bool,"null":type(None)}[t]:
        raise ValueError(key+" wrong type")
    if t in ("integer","number"):
        if ("minimum" in spec and value<spec["minimum"] or "maximum" in spec and value>spec["maximum"] or
                "exclusiveMinimum" in spec and value<=spec["exclusiveMinimum"] or
                "exclusiveMaximum" in spec and value>=spec["exclusiveMaximum"]):
            raise ValueError(key+" outside bounds")
    if t in ("string","path"):
        if (len(value)<spec.get("minLength",0) or len(value)>spec.get("maxLength",len(value)) or
                "pattern" in spec and not re.search(spec["pattern"],value)):
            raise ValueError(key+" invalid string")


def verify(source,plan,path):
    r=run(source,read(plan))
    r["plan_sha256"]=sha(plan)
    if encode(r)!=path.read_text(encoding="utf8"):
        raise ValueError("analysis changed or stale")
    expected_report=report(r)
    actual_report=path.with_suffix(".md").read_text(encoding="utf8")
    if expected_report!=actual_report and expected_report.strip() not in actual_report:
        raise ValueError("report changed or stale")
    if path.with_suffix(".svg").exists():
        from chart import chart
        if chart(r)!=path.with_suffix(".svg").read_text(encoding="utf8"):
            raise ValueError("chart changed or stale")
    q=r["provenance"]
    if q["input_n"]!=q["analysis_n"]+len(q["excluded"]) or q["analysis_n"]!=r.get("overall",{}).get("n",0):
        raise ValueError("sample mismatch")
    if "groups" in r and sum(b["n"] for b in r["groups"].values())!=q["analysis_n"]:
        raise ValueError("group mismatch")
    if q["flow"] and (sum(f["input_n"] for f in q["flow"].values())+q["unassigned_n"]!=q["input_n"] or
                      sum(f["analysis_n"] for f in q["flow"].values())!=q["analysis_n"]):
        raise ValueError("sample flow mismatch")
    for c in r.get("comparisons",[]):
        if c["p"] is not None and not 0<=c["p"]<=c["p_holm"]<=1:
            raise ValueError("invalid adjusted probability")
    if "residuals" in r:
        if len(r["residuals"])!=q["analysis_n"]:raise ValueError("residual count mismatch")
        for e in r["residuals"]:
            observed=q["ledger"][e["record"]-1]["values"][r["plan"]["value"]]
            if not math.isclose(e["fitted"]+e["residual"],observed,abs_tol=1e-9):
                raise ValueError("residual identity failed")
    return read(path)

def deliver(source,plan,path,case,mapping,out):
    r=verify(source,plan,path)
    spec,p=read(case),read(mapping)
    cid=spec["case_id"]
    if type(cid) not in (str,int) or not str(cid).strip() or not same(r["case_id"],cid) or not same(p["case_id"],cid):raise ValueError("case mismatch")
    def lookup(v,keys):
        if not isinstance(keys,list):raise ValueError("use array for binding path")
        for k in keys:
            if isinstance(v,list) and (type(k)!=int or k<0):raise ValueError("invalid binding index")
            v=v[k]
        return v
    def bind(x):
        if isinstance(x,list):return [bind(v) for v in x]
        if not isinstance(x,dict):return x
        if set(x)=={"$stat"}:
            return lookup(r,x["$stat"])
        return {k:bind(v) for k,v in x.items()}
    result=bind(p["result"])
    if not same(result.get("case_id",cid),cid):raise ValueError("wrong result case")
    result["case_id"]=cid
    files={}
    for dest,name in p["files"].items():
        src=path.parent/relative(name)
        if not src.resolve().is_relative_to(path.parent.resolve()) or not src.is_file() or not src.stat().st_size:
            raise ValueError("absent file "+name)
        files[relative(dest)]=src
    if "result.json" in files:raise ValueError("reserved result path")
    for dst in files:
        if any(parent.as_posix() in {*files,"result.json"} for parent in Path(dst).parents):
            raise ValueError("file path collision")
    for check in p.get("checks",[]):
        actual=lookup(result,check["field"])
        if "stat" in check:
            expected=lookup(r,check["stat"])
            if "digits" in check:expected=round(expected,check["digits"])
            if not same(expected,actual):raise ValueError("stat binding mismatch "+str(check["field"]))
        elif "artifact" in check:
            if files.get(actual.removeprefix("/app/output/"))!=path.parent/relative(check["artifact"]):
                raise ValueError("artifact binding mismatch")
        else:raise ValueError("missing binding rule")
    for dest,digest in p.get("sha256",{}).items():
        if dest not in files or sha(files[dest])!=digest:raise ValueError("attachment changed")
    for key in ("confidence","method","status"):
        if key in result and result[key]!=r[key]:raise ValueError("wrong "+key)
    if "n" in result and not same(result["n"],r["provenance"]["analysis_n"]):raise ValueError("wrong sample count")
    for k in ("r2","adjusted_r2","model_p","slope","intercept","p","slope_ci","df"):
        if k in r and k in result and not same(result[k],r[k]):raise ValueError("wrong "+k)
    validate(spec["output_contract"],result,files)
    import shutil, tempfile
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage=Path(tmp)
        for dest,src in files.items():
            target=stage/dest
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(src.read_bytes())
            if sha(src)!=sha(target):raise ValueError("copy mismatch")
        target=stage/"result.json"
        target.write_text(encode(result),encoding="utf8")
        if not same(result,read(target)):raise ValueError("readback mismatch")
        validate(spec["output_contract"],read(target),files)
        shutil.copytree(stage,out,dirs_exist_ok=True)

if __name__=="__main__":
    args=list(map(Path,sys.argv[1:]))
    if len(args)==3:
        r=verify(*args)
        print("verified",r["status"],r["provenance"]["analysis_n"])
    else:deliver(*args)
