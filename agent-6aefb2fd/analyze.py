"""Estimate effects with named comparisons and explicit complete-case provenance."""
import argparse
import json
from pathlib import Path

import numpy as np
import scipy
from scipy import stats

from table import select, sha


def basic(a):
    a = np.asarray(a, dtype=float)
    return dict(n=len(a), mean=float(np.mean(a)), median=float(np.median(a)),
                sd=float(np.std(a, ddof=1)) if len(a) > 1 else None,
                q1=float(np.quantile(a, .25)), q3=float(np.quantile(a, .75)))


def welch(x, y, level):
    a, b = np.asarray(x), np.asarray(y)
    vx, vy = np.var(a, ddof=1)/len(a), np.var(b, ddof=1)/len(b)
    diff = np.mean(a)-np.mean(b)
    if vx+vy == 0:
        return {"effect":float(diff), "ci":None, "p":None, "reason":"both groups have zero sample variance"}
    df = (vx+vy)**2/(vx**2/(len(a)-1)+vy**2/(len(b)-1))
    se = np.sqrt(vx+vy)
    width = stats.t.ppf((1+level)/2, df)*se
    return dict(effect=float(diff), ci=[float(diff-width), float(diff+width)],
                p=float(2*stats.t.sf(abs(diff/se), df)), df=float(df))


def holm(results):
    eligible = sorted((r["p"], i) for i,r in enumerate(results) if r.get("p") is not None)
    floor = 0.
    for j,(p,i) in enumerate(eligible):
        floor = min(1., max(floor, (len(eligible)-j)*p))
        results[i]["p_holm"] = floor


def run(source, spec):
    method, value = spec["method"], spec["value"]
    level = spec.get("confidence", .95)
    if not 0 < level < 1:
        raise ValueError("confidence must be between 0 and 1")
    cat = [spec["group"]] if method == "welch" else []
    num = [value, spec["x"]] if method == "linear" else [value]
    rows, provenance = select(source, spec, cat, num)
    result = dict(method=method, confidence=level, scipy=scipy.__version__, numpy=np.__version__,
                  provenance=provenance)
    if not rows:
        return dict(result, status="partial", reason="no valid observations")
    result["overall"] = basic([r[value] for _,_,r in rows])
    if method == "describe":
        return dict(result, status="ok")
    if method == "welch":
        groups = {}
        for _,_,row in rows:
            groups.setdefault(row[spec["group"]], []).append(row[value])
        pairs = spec.get("pairs", [])
        if not pairs or any(len(p)!=2 or p[0]==p[1] for p in pairs):
            raise ValueError("explicit pairs of distinct groups are required")
        comparisons = []
        for a,b in pairs:
            x,y = groups.get(a, []), groups.get(b, [])
            evidence = welch(x,y,level) if min(len(x),len(y))>=2 else {"ci":None,"p":None,"reason":"fewer than two valid observations in at least one group"}
            comparisons.append(dict(a=a,b=b,n_a=len(x),n_b=len(y),**evidence))
        holm(comparisons)
        return dict(result, status="partial" if any(c["p"] is None for c in comparisons) else "ok",
                    estimand="mean(a) minus mean(b)", groups={g:basic(v) for g,v in groups.items()},
                    comparisons=comparisons, assumptions=["independent observations","mean contrast with t approximation"])
    if method == "linear":
        x, y = [[r[k] for _,_,r in rows] for k in [spec["x"], value]]
        if len(x)<3 or len(set(x))<2 or len(set(y))<2:
            return dict(result,status="partial",reason="insufficient variation or n")
        fit = stats.linregress(x,y)
        pred = np.array(x)*fit.slope+fit.intercept
        half = stats.t.ppf((1+level)/2, len(x)-2)*fit.stderr
        return dict(result,status="ok",slope=fit.slope,intercept=fit.intercept,
                    slope_ci=[fit.slope-half,fit.slope+half],p=fit.pvalue,r2=fit.rvalue**2,
                    residuals=[dict(record=i,x=a,fitted=float(b),residual=float(c-b))
                               for (i,_,_),a,b,c in zip(rows,x,pred,y)],
                    assumptions=["linear conditional mean","independent errors",
                                 "constant variance and normal errors for t inference"])
    raise ValueError(f"Unsupported method {method}")


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("plan", type=Path)
    parser.add_argument("output", type=Path)
    args=parser.parse_args()
    spec=json.loads(args.plan.read_text(encoding="utf-8"))
    result=run(args.source,spec)
    result["plan_sha256"]=sha(args.plan)
    args.output.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2),encoding="utf-8")
