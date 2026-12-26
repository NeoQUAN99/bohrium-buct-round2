"""Deterministic SVG, box and whisker by group, scatter or residual plot."""
from html import escape
from pathlib import Path
import sys,json
def chart(r):
    plan=r["plan"];y=plan["value"]
    rows=[e["values"] for e in r["provenance"]["ledger"] if not e["reasons"]]
    groups=r.get("groups",{})
    if not rows:raise ValueError("no points")
    if "residuals" in r:
        pts=[(e["fitted"],e["residual"]) for e in r["residuals"]]
        title="残差与拟合值 · 横轴为拟合值，纵轴为残差"
    elif r["method"] in ("correlation","paired"):
        x=next(iter(r["predictors"]))
        pts=[(e[x],e[y]) for e in rows];title=f"横轴 {x} ({r['units'].get(x,'?')}) · 纵轴 {y}"
    else:
        groups=groups or {"overall":r["overall"]}
        pts=[(list(groups).index(e[plan["group"]]) if "groups" in r else 0,e[y]) for e in rows]
        title=y+" · 样本分布与四分位数"
    lo,hi=min(t[1] for t in pts),max(t[1] for t in pts)
    left,right=min(t[0] for t in pts),max(t[0] for t in pts)
    if groups:left,right=-.5,len(groups)-.5
    if lo==hi:lo-=1;hi+=1
    if left==right:left-=1;right+=1
    def X(x):return 68+(x-left)/(right-left)*655
    def Y(y):return 256-(y-lo)/(hi-lo)*196
    s=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 780 310" font-family="sans-serif" font-size="13" fill="#344961"><rect width="780" height="310" fill="white"/>']
    def text(x,y,t,anchor="middle"):
        s.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}">{escape(str(t))}</text>')
    def line(x,y,a,b,color="#dee6ec",w=1):
        s.append(f'<path d="M{x} {y} L{a} {b}" stroke="{color}" stroke-width="{w}"/>')
    text(20,25,title+" ("+r["units"].get(y,"单位待核")+f") · n={len(rows)}","start")
    for i in range(5):
        v=lo+i*(hi-lo)/4
        line(68,Y(v),723,Y(v));text(60,Y(v)+4,f"{v:.4g}","end")
        if not groups:
            z=left+i*(right-left)/4;text(X(z),283,f"{z:.4g}")
    if "residuals" in r:line(68,Y(0),723,Y(0),"#d77b49",2)
    colors=["#087e80","#6365b4","#ce702c"]
    for i,(a,b) in enumerate(pts):
        jitter=((i*37%101)/100-.5)*.32 if groups else 0
        color=colors[int(a)%3] if groups else colors[0]
        s.append(f'<circle cx="{X(a+jitter):.2f}" cy="{Y(b):.2f}" r="2.8" fill="{color}" opacity=".42"/>')
    for i,(label,d) in enumerate(groups.items()):
        x=X(i);c=colors[i%3];w=min(38,155/len(groups))
        low,high=d["fences"]
        v=[y for a,y in pts if a==i and low<=y<=high]
        line(x,Y(min(v)),x,Y(max(v)),c,2)
        s.append(f'<rect x="{x-w}" y="{Y(d["q3"])}" width="{2*w}" height="{Y(d["q1"])-Y(d["q3"])}" fill="{c}" fill-opacity=".15" stroke="{c}" stroke-width="2"/>')
        line(x-w,Y(d["median"]),x+w,Y(d["median"]),c,3)
        text(x,282,label);text(x,300,"n="+str(d["n"]))
    return "".join(s)+"</svg>"
if __name__=="__main__":
    p=Path(sys.argv[1])
    p.with_suffix(".svg").write_text(chart(json.loads(p.read_text(encoding="utf8"))),encoding="utf8")
