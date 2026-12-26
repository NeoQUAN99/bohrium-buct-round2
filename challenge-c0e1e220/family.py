"""Predeclared families of raw p-values across analyses of one data source."""
from pathlib import Path
import sys,math
from analyze import read,encode,sha
from deliver import verify
from inference import holm,alpha

def adjust(rows,level):
    holm(rows,level)
    # Retain unavailable tests as p=1 for multiplicity only. Never report them as observed.
    order=sorted((r for r in rows if r["p"] is not None),key=lambda r:r["p"])
    ceiling=1.
    for i in range(len(order)-1,-1,-1):
        row=order[i]
        ceiling=min(ceiling,len(rows)*row["p"]/(i+1))
        row.update(p_bh=ceiling,reject_bh=ceiling<alpha(level))

def combine(source,manifest):
    config=read(manifest)
    level=config.get("confidence",.95)
    if not 0<level<1 or config["primary"] not in ("holm","bh"):
        raise ValueError("specify primary holm or bh and valid confidence")
    root=manifest.parent
    rows=[];seen=set();cache={};labels=set()
    for item in config["tests"]:
        label=item["label"]
        if not label or label in labels:raise ValueError("repeated or empty test label")
        labels.add(label)
        plan=(root/item["plan"]).resolve()
        path=(root/item["analysis"]).resolve()
        if (plan,path) not in cache:cache[plan,path]=verify(source,plan,path)
        r=cache[plan,path]
        if r["case_id"]!=config["case_id"] or r["confidence"]!=level:
            raise ValueError("incompatible case or level")
        keys=item["path"]
        if not isinstance(keys,list) or not keys:raise ValueError("provide test path array")
        node=r
        for k in keys:
            if isinstance(node,list) and (type(k)!=int or k<0):raise ValueError("invalid test index")
            node=node[k]
        if not isinstance(node,dict) or "p" not in node:
            raise ValueError("select a test object with a raw p")
        p=node["p"]
        if p is not None and (type(p) not in (float,int) or not math.isfinite(p) or not 0<=p<=1):
            raise ValueError("invalid p")
        identity=(r["plan_sha256"],tuple(keys))
        if identity in seen:raise ValueError("repeated test")
        seen.add(identity)
        rows.append(dict(label=label,value=r["plan"]["value"],method=r["method"],path=keys,
                         analysis=item["analysis"],analysis_sha256=sha(path),source_status=r["status"],
                         analysis_n=r["provenance"]["analysis_n"],p=p,reason=node.get("reason")))
    if not rows:raise ValueError("empty family")
    adjust(rows,level)
    return dict(case_id=config["case_id"],confidence=level,primary=config["primary"],tests=rows,
                status="partial" if any(r["p"] is None or r["source_status"]=="partial" for r in rows)
                else "review" if any(r["source_status"]=="review" for r in rows) else "ok",
                family_size=len(rows),source_sha256=sha(source),manifest_sha256=sha(manifest))

if __name__=="__main__":
    source,manifest,dest=map(Path,sys.argv[1:])
    if dest.exists():raise FileExistsError("use fresh result path")
    payload=combine(source,manifest)
    dest.write_text(encode(payload),encoding="utf8")
    if read(dest)!=payload:raise ValueError("family readback mismatch")
