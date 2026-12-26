"""Bind a reviewed result to the actual case and staged files. No path guessing."""
import json,sys,math,re
from pathlib import Path,PureWindowsPath
from inputs import dump,unique,sha
from verify import verify

def parse(path):
    return json.loads(path.read_text(encoding="utf-8-sig"),object_pairs_hook=unique,parse_constant=lambda v:int(v))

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

def reconcile(result,q):
    for k in ("rows","kept","missing","converted","duplicate_groups","conflict_groups","missing_rate"):
        if k in result and type(result[k]) in (int,float) and not same(result[k],q[k]):
            raise ValueError(k+" disagrees with qc.json")
    if isinstance(result.get("counts"),dict):
        for k,n in result["counts"].items():
            if k in q["counts"] and not same(n,q["counts"][k]):
                raise ValueError("counts."+k+" disagrees with qc.json")

def lookup(data,path):
    for k in (path if isinstance(path,list) else path.split(".")):
        data=data[int(k)] if isinstance(data,list) else data[k]
    return data

def deliver(case,src,rules,run,plan,out):
    q=verify(src,rules,run)
    spec,p=parse(case),parse(plan)
    cid=spec["case_id"]
    if not same(q["case_id"],cid) or not same(p["case_id"],cid) or type(cid) not in (str,int) or not str(cid).strip():
        raise ValueError("case_id mismatch")
    files={}
    for dst,name in p["files"].items():
        dst=relative(dst)
        source=run/relative(name)
        if not source.resolve().is_relative_to(run.resolve()) or not source.is_file() or not source.stat().st_size:
            raise ValueError("missing or external file "+name)
        files[dst]=source
    for name,digest in p.get("sha256",{}).items():
        if name not in files or sha(files[name].read_bytes())!=digest:
            raise ValueError("attachment hash mismatch: "+name)
    if not files or "result.json" in files:
        raise ValueError("invalid artifact plan")
    def bind(x):
        if isinstance(x,list):
            return [bind(v) for v in x]
        if isinstance(x,dict):
            if set(x)=={"$qc"}:
                return lookup(q,x["$qc"])
            return {k:bind(v) for k,v in x.items()}
        return x
    result=bind(p["result"])
    if not same(result.get("case_id",cid),cid):
        raise ValueError("wrong result case")
    result["case_id"]=cid
    reconcile(result,q)
    for check in p.get("checks",[]):
        actual=lookup(result,check["field"])
        if "qc" in check and not same(actual,lookup(q,check["qc"])):
            raise ValueError("nested count mismatch: "+str(check["field"]))
        if "artifact" in check:
            file=files.get(actual.removeprefix("/app/output/"))
            if file!=run/relative(check["artifact"]):
                raise ValueError("artifact binding mismatch: "+str(check["field"]))
        if not set(check).intersection({"qc","artifact"}):
            raise ValueError("missing check condition")
    validate(spec["output_contract"],result,files)
    if any(parent.as_posix() in {*files,"result.json"} for dst in files for parent in Path(dst).parents):
        raise ValueError("artifact path collision")
    import shutil, tempfile
    out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage=Path(tmp)
        for dst,source in files.items():
            target=stage/dst
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(source.read_bytes())
            if sha(target.read_bytes())!=sha(source.read_bytes()):
                raise ValueError("copy mismatch")
        dump(stage/"result.json",result)
        saved=parse(stage/"result.json")
        if not same(result,saved):
            raise ValueError("result readback mismatch")
        validate(spec["output_contract"],saved,files)
        shutil.copytree(stage,out,dirs_exist_ok=True)

if __name__=="__main__":
    deliver(*map(Path,sys.argv[1:]))
