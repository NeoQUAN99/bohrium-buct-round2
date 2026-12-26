"""Package a checked series with explicit case-specific paths. Does not infer a hidden schema."""
import argparse
from pathlib import Path, PurePosixPath
import tempfile
import shutil
from PIL import Image
from drawing import check, sha
from series import read, write


def relative(value):
    p=PurePosixPath(value)
    check(isinstance(value,str) and p.parts and not p.is_absolute() and ".." not in p.parts
          and str(p)==value and "\\" not in value and ":" not in value,"expected relative output path")
    return p


def field(rule,value,key,files,schema=False):
    check(isinstance(rule,dict),"adapt contract field "+key)
    if "value" in rule:check(value==rule["value"],"fixed contract value "+key)
    if "const" in rule:check(value==rule["const"],"wrong constant "+key)
    if "enum" in rule:check(value in rule["enum"],"wrong option "+key)
    kind=rule.get("type","object" if "properties" in rule else "path" if "value" in rule else None)
    aliases={"dict":"object","list":"array","float":"number","bool":"boolean","file":"path"}
    if isinstance(kind,str):kind=aliases.get(kind,kind)
    if kind=="path" or (kind=="string" and rule.get("format")=="path"):
        check(isinstance(value,str) and value in files,"missing output path "+key)
    elif kind in ("paths","list[path]","list","array"):
        check(isinstance(value,list),"expected array "+key)
        paths=kind in ("paths","list[path]")
        check(len(value)>=rule.get("minItems",int(paths)) and len(value)<=rule.get("maxItems",len(value)),
              "array length "+key)
        child={"type":"path"} if paths else rule.get("items")
        if child is not None:
            if isinstance(child,str):child={"type":child}
            for i,v in enumerate(value):field(child,v,f"{key}[{i}]",files,schema)
    elif kind in ("object","dict"):
        check(isinstance(value,dict),"expected object "+key)
        if "properties" in rule or "required" in rule:
            required=rule.get("required",[] if schema else None)
            if isinstance(required,list):
                check(set(required)<=value.keys(),"missing nested key "+key)
            for name,child in rule.get("properties",{}).items():
                if name in value:field(child,value[name],key+"."+name,files,schema)
                elif not isinstance(required,list) and child.get("required",True):
                    raise ValueError("missing nested key "+key+"."+name)
            if rule.get("additionalProperties") is False:
                check(value.keys()<=rule.get("properties",{}).keys(),"unexpected nested key "+key)
    elif kind=="string":check(isinstance(value,str),"expected string "+key)
    elif kind=="integer":check(type(value)==int,"expected integer "+key)
    elif kind=="number":check(type(value) in (int,float),"expected number "+key)
    elif kind=="boolean":check(type(value)==bool,"expected boolean "+key)
    else:raise ValueError("adapt unknown output type "+key)


def validate(spec,result,files):
    check(isinstance(result,dict),"result must be an object")
    if isinstance(spec,list) and all(isinstance(k,str) for k in spec):
        missing=set(spec)-set(result)
        check(not missing,"missing result keys "+str(sorted(missing)))
        return
    check(isinstance(spec,dict),"adapt non-dictionary contract manually")
    if isinstance(spec.get("properties"),dict) and spec.get("type","object")=="object":
        # The platform requires case_id even when it is external to the artifact schema.
        fields=spec["properties"]
        body=dict(result)
        if "case_id" not in fields and "case_id" not in spec.get("required",[]):
            body.pop("case_id",None)
        field(spec,body,"result",files,True)
        return
    for key,rule in spec.items():
        check(isinstance(rule,dict),"adapt contract field "+key)
        if rule.get("required",True):check(key in result,"missing result key "+key)
        if key not in result:continue
        field(rule,result[key],key,files)


def package(case_path,work,binding_path,out):
    case=read(case_path)
    binding=read(binding_path)
    audit=read(work/"audit.json")
    check(sha((work/"mapping.json").read_bytes())==audit["mapping_sha256"],"stale mapping evidence")
    mapping=read(work/"mapping.json")
    check(mapping["case_id"]==case["case_id"],"wrong case")
    result=binding["result"]
    result.setdefault("case_id",case["case_id"])
    check(result["case_id"]==case["case_id"],"stale result")
    files=binding["files"]  # destination relative path -> batch file
    check(len({k.casefold() for k in files})==len(files) and all(k.casefold()!="result.json" for k in files),
          "conflicting output names")
    validate(case["output_contract"],result,files)
    check("library.json" in files.values(),"missing reusable library configuration")
    check("mapping.json" in files.values(),"missing object mapping")
    check(len(set(files.values()))==len(files),"ambiguous duplicate file mapping")
    expected={"library.json":mapping["library_sha256"],"mapping.json":sha((work/"mapping.json").read_bytes())}
    for r in mapping["figures"]:
        for fmt in ("svg","png"):expected[r[fmt]]=r[fmt+"_sha256"]
        formats=binding.get("formats",["svg","png"])
        check(formats and set(formats)<={"svg","png"},"bad figure formats")
        check(all(r[fmt] in files.values() for fmt in formats),"omitted figure or preview "+r["name"])
    library=read(work/"library.json")
    for role in library["roles"].values():
        if "asset" in role:expected[role["asset"]]=role["sha256"]
    for f,h in expected.items():
        p=work/relative(f)
        check(p.is_file() and not p.is_symlink() and sha(p.read_bytes())==h,"stale file "+f)
    for dst,src in files.items():
        relative(dst)
        check(src in expected,"unknown batch file "+src)
        check(Path(dst).suffix.lower()==Path(src).suffix.lower(),"wrong output format "+dst)
        if src=="library.json":
            for role in library["roles"].values():
                if "asset" in role:
                    sibling=str(relative(dst).parent/role["asset"])
                    check(files.get(sibling)==role["asset"],"library missing relative asset "+sibling)
    with tempfile.TemporaryDirectory(dir=work.parent) as tmp:
        stage=Path(tmp)
        for dst,src in files.items():
            p=stage/dst
            p.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(work/src,p)
            check(sha(p.read_bytes())==expected[src],"copy verification failed")
            if src=="mapping.json":
                delivered=read(p)
                reverse={value:key for key,value in files.items()}
                for row in delivered["figures"]:
                    for fmt in ("svg","png"):
                        if row[fmt] in reverse:
                            row[fmt]=reverse[row[fmt]]
                        else:
                            del row[fmt],row[fmt+"_sha256"]
                write(p,delivered)
                check(read(p)==delivered,"mapping readback failed")
            if src.endswith(".png"):
                with Image.open(p) as im:im.verify()
        write(stage/"result.json",result)
        check(read(stage/"result.json")==result,"result readback failed")
        out.mkdir(parents=True,exist_ok=True)
        shutil.copytree(stage,out,dirs_exist_ok=True)
        for p in stage.rglob("*"):
            if p.is_file():check((out/p.relative_to(stage)).read_bytes()==p.read_bytes(),"delivery changed")
    return result


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("case","work","binding","out"):p.add_argument(name,type=Path)
    args=p.parse_args()
    try:
        print(package(args.case,args.work,args.binding,args.out))
    except (KeyError,TypeError,ValueError,OSError) as exc:
        p.exit(2,f"delivery failed: {exc}\n")
