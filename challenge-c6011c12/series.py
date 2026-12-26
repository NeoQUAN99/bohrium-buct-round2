"""Batch series assembly. All plan file references are relative to their declaring JSON."""
import argparse
from collections import Counter
import copy
import csv
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET

from drawing import parse, tag, index, check, declarations, install, sha, xml, audit
from drawing import specified, check_group, glyphs, FitError


def read(path):
    def unique(pairs):
        result=dict(pairs)
        check(len(result)==len(pairs),"duplicate JSON key")
        return result
    return json.loads(path.read_text(encoding="utf-8-sig"),object_pairs_hook=unique)


def write(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2,allow_nan=False),encoding="utf8")


def inventory(path):
    root=parse(path)
    nodes=index(root,True)
    info=[]
    for key,n in nodes.items():
        item=dict(id=key,kind=tag(n))
        if tag(n)=="text":item["text"]="".join(n.itertext())
        item["attributes"]={k:v[:110] for k,v in n.attrib.items() if k!="id"}
        info.append(item)
    return dict(file=path.name,sha256=sha(path.read_bytes()),canvas=root.attrib,objects=info)


def terms(spec,base):
    if not spec:return {}
    result={}
    path=base/spec["file"]
    text=None
    for enc in ("utf-8-sig","gb18030","latin-1"):
        try:
            text=path.read_text(encoding=enc)
            break
        except UnicodeDecodeError:
            continue
    check(text is not None,"cannot decode terms file")
    import io
    for row in csv.DictReader(io.StringIO(text,newline=""),delimiter=spec.get("delimiter",",")):
        k=row[spec["from"]]
        v=row[spec["to"]]
        check(k.strip() and v.strip() and k not in result,"blank or ambiguous term")
        result[k]=v
    return result


def modify(source,fig,roles,base,table,svg,png,fonts):
    original=parse(source)
    if "sha256" in fig:check(sha(source.read_bytes())==fig["sha256"],"stale source")
    index(original,True)
    root=copy.deepcopy(original)
    nodes=index(root)
    parents={child:parent for parent in root.iter() for child in parent}
    old=index(original)
    check(not any(tag(n)=="style" and "!important" in (n.text or "").lower()
                  for n in root.iter()),"resolve !important styles on working copy first")
    items=fig["objects"]
    counts=Counter(o["role"] for o in items)
    check(items and counts==Counter(fig["counts"]) and all(type(x)==int and x>=0 for x in fig["counts"].values()),
          f"{source.name}: role counts differ")
    selected={o["id"] for o in items}
    check(len(selected)==len(items) and selected<=nodes.keys(),f"duplicate or missing targets {selected-nodes.keys()}")
    for kind,ids in fig.get("complete",{}).items():
        actual={k for k,n in nodes.items() if tag(n)==kind}
        check(actual==set(ids) and actual<=selected,f"incomplete {kind} inventory")
    records=[]
    changed_text={}
    for o in items:
        check(set(o)<=set("id role stage old term slot bounds".split()),"unknown object key or per-figure style override")
        key=o["id"]
        node=nodes[key]
        role=roles[o["role"]]
        kind=tag(node)
        check(kind in role["kinds"],f"{key}: unexpected node type")
        check(kind in {"rect","path","circle","ellipse","polygon","polyline","line","use","g","image","text"},
              "unsupported target")
        if "stage" in role:
            check(role["stage"]==o.get("stage"),f"{key}: wrong asset stage")
            ancestor=node
            while ancestor is not None and ancestor.get("data-stage") is None:
                ancestor=parents.get(ancestor)
            if ancestor is not None:
                check(ancestor.get("data-stage")==o["stage"],f"{key}: inconsistent source stage")
        row=dict(id=key,role=o["role"],kind=kind,stage=o.get("stage"))
        if "bounds" in o:row["bounds"]=o["bounds"]
        style=role.get("style",{})
        if kind=="g" and "asset" not in role:check_group(node,style)
        declarations(node,style)
        if kind=="text":
            text="".join(node.itertext())
            check(text==o["old"],f"{key}: stale original text")
            row.update(old=text,text=text)
            if "term" in o:
                check(o["term"]==text and text in table,f"{key}: missing exact term")
                check(not len(node),"complex tspan requires explicit per-span editing")
                node.text=table[text]
                row["text"]=changed_text[key]=node.text
            if o["role"] in fonts:
                info=fonts[o["role"]]
                row["checked_family"]=glyphs(info["path"],style["font-family"],row["text"],info["face"])
                row["font_sha256"]=info["sha256"]
            for child in list(node.iter())[1:]:
                check(tag(child)=="tspan","unsupported text path")
                # Keep superscripts, emphasis and relative sizes; inherit the rest.
                custom=specified(child)
                controlled={k:v for k,v in style.items() if k in custom and
                            k not in {"font-size","font-style","font-weight","letter-spacing","opacity"}}
                declarations(child,controlled)
        else:
            check("term" not in o and "old" not in o,"term requires text")
        if "asset" in role:
            check(not any(n.get("id") in selected for n in list(node.iter())[1:]),"nested icon edit")
            if node.get("data-role") is not None:
                check(node.get("data-role")==o["role"],f"{key}: source role mismatch")
            row["asset_sha256"]=install(node,base/role["asset"],o.get("slot"))
            check(row["asset_sha256"]==role["sha256"],"wrong asset bytes")
            if "slot" in o:row["slot"]=o["slot"]
        records.append(row)
    # Undo only explicitly approved attributes, text and dedicated icon contents on a copy.
    proof=copy.deepcopy(root)
    verify=index(proof)
    for row in records:
        k=row["id"]
        a,b=verify[k],old[k]
        if "asset_sha256" in row:
            if tag(a)=="g":a[:]=copy.deepcopy(list(b))
            else:
                for name in ("href","{http://www.w3.org/1999/xlink}href","preserveAspectRatio"):
                    a.attrib.pop(name,None)
                    if name in b.attrib:a.set(name,b.get(name))
        if k in changed_text:a.text=b.text
        for dst,src in (zip(a.iter(),b.iter()) if tag(a)=="text" else [(a,b)]):
            for prop in ["style",*roles[row["role"]].get("style",{})]:
                dst.attrib.pop(prop,None)
                if prop in src.attrib:dst.set(prop,src.get(prop))
    check(ET.canonicalize(xml(proof))==ET.canonicalize(xml(original)),"unexpected structure or geometry change")
    svg.write_bytes(xml(root))
    protected=fig.get("protected",[])
    image,engine=audit(svg,xml(root),records,original if protected else None,protected)
    image.save(png)
    from PIL import Image
    with Image.open(png) as saved:
        check(saved.size==image.size and saved.tobytes()==image.tobytes(),"PNG readback failed")
    return dict(source=source.name,source_sha256=sha(source.read_bytes()),counts=dict(counts),objects=records,
                svg_sha256=sha(svg.read_bytes()),png_sha256=sha(png.read_bytes()),renderer=engine,
                dimensions=image.size,protected=protected,visual_review="pending")


def batch(path,work):
    base=path.resolve().parent
    plan=read(path)
    lib=base/plan["library"]
    rules=read(lib)
    roles=rules["roles"]
    table=terms(plan.get("terms"),base)
    check(plan["figures"] and roles,"empty series")
    sources=[(base/f["source"]).resolve() for f in plan["figures"]]
    check(len(set(sources))==len(sources),"repeated source; use the actual individual originals")
    if "inventory" in plan:
        manifest=read(base/plan["inventory"])
        check(manifest["case_id"]==plan["case_id"],"inventory case mismatch")
        expected=[Path(f).name for f in manifest["files"] if Path(f).match("series_*.svg")]
        check(expected and sorted(expected)==sorted(p.name for p in sources),
              "series inventory mismatch: check originals and reference-only figures")
    if "required_sources" in plan:
        check(Counter(sources)==Counter((base/f).resolve() for f in plan["required_sources"]),
              "required source inventory mismatch")
    if work.exists() and not work.is_dir():raise ValueError("work path is not a directory")
    work.parent.mkdir(parents=True,exist_ok=True)
    used=set()
    with tempfile.TemporaryDirectory(dir=work.parent) as temp:
        root=Path(temp)
        (root/"assets").mkdir()
        fonts={}
        for name,role in roles.items():
            check(set(role)<=set("kinds style asset stage sha256 description font_file font_index min_font_size".split()),"unknown role property")
            check(isinstance(role["kinds"],list) and role["kinds"],"missing SVG kinds")
            if "min_font_size" in role:
                size=role["style"]["font-size"]
                minimum=role["min_font_size"]
                check(role["kinds"]==["text"] and type(minimum)==type(size)==int and 0<minimum<=size,
                      "fit requires text role with positive integer pixel sizes")
            font=plan.get("font_files",{}).get(name,role.pop("font_file",None))
            if font:
                fp=lib.parent/font
                fonts[name]={"path":fp,"face":role.get("font_index",0),"sha256":sha(fp.read_bytes())}
            if "asset" in role:
                src=lib.parent/role["asset"]
                data=src.read_bytes()
                h=sha(data)
                check(role.get("sha256",h)==h,f"{name}: asset hash mismatch")
                prefix=h[:16]+"-"
                rel="assets/"+prefix+src.name.removeprefix(prefix)
                (root/rel).write_bytes(data)
                role.update(asset=rel,sha256=h)
        if "asset_map" in plan:
            mapping=read(base/plan["asset_map"])
            for stage,file in mapping.items():
                expected=sha((base/Path(plan["asset_map"]).parent/file).read_bytes())
                matches=[r for r in roles.values() if r.get("stage")==stage and "asset" in r]
                check(len(matches)==1 and matches[0]["sha256"]==expected,f"{stage}: stage map differs from library")
            check(all(r.get("stage") in mapping for r in roles.values() if "asset" in r),
                  "unmapped library asset")
        jobs=[]
        for fig in plan["figures"]:
            if plan.get("require_all_terms"):
                texts=index(parse(base/fig["source"]),True)
                expected={k for k,n in texts.items() if tag(n)=="text" and "".join(n.itertext()) in table}
                check(expected=={o["id"] for o in fig["objects"] if "term" in o},"missing or extra term occurrence")
            stem=fig["name"]
            check(stem and Path(stem).name==stem and not any(c in stem for c in "/\\:") and
                  stem.casefold() not in used,"duplicate or invalid figure name")
            used.add(stem.casefold())
            svg,png=root/(stem+".svg"),root/(stem+".png")
            jobs.append((fig,svg,png))
        # Fit at the series level: a label may never shrink in only one figure.
        adjustments=[]
        while True:
            reports=[]
            try:
                for fig,svg,png in jobs:
                    report=modify(base/fig["source"],fig,roles,root,table,svg,png,fonts)
                    reports.append(dict(name=fig["name"],svg=svg.name,png=png.name,**report))
                break
            except FitError as err:
                role=roles[err.role]
                if "min_font_size" not in role:raise
                style=role["style"]
                if style["font-size"]<=role["min_font_size"]:raise
                style["font-size"]-=1
                adjustments.append(dict(figure=fig["name"],role=err.role,size=style["font-size"],reason=str(err)))
        if plan.get("require_all_terms"):
            check(set(table)=={o["term"] for f in plan["figures"] for o in f["objects"] if "term" in o},
                  "unused term")
        write(root/"library.json",rules)
        write(root/"mapping.json",dict(case_id=plan["case_id"],figures=reports,terms=table,adjustments=adjustments,
              library_sha256=sha((root/"library.json").read_bytes())))
        write(root/"audit.json",{"mapping_sha256":sha((root/"mapping.json").read_bytes()),
              "plan_sha256":sha(path.read_bytes()),"library_source_sha256":sha(lib.read_bytes())})
        shutil.copytree(root,work,dirs_exist_ok=True)
    return reports


if __name__=="__main__":
    p=argparse.ArgumentParser()
    commands=p.add_subparsers(dest="cmd",required=True)
    commands.add_parser("scan").add_argument("inputs",type=Path,nargs="+")
    run=commands.add_parser("build")
    run.add_argument("plan",type=Path)
    run.add_argument("work",type=Path)
    a=p.parse_args()
    try:
        if a.cmd=="scan":print(json.dumps([inventory(f) for f in a.inputs],ensure_ascii=False,indent=2))
        else:
            for r in batch(a.plan,a.work):print(r["name"],r["counts"],r["renderer"],"visual review pending")
    except (ValueError,TypeError,KeyError,OSError,ET.ParseError,subprocess.SubprocessError) as err:
        p.exit(2,f"series failed: {err}\n")
