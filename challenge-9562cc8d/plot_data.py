"""Render and replay audited scientific figures. All file arguments are explicit."""
import csv,json,sys,platform,sqlite3,shutil,warnings,tempfile,os
from pathlib import Path
import xml.etree.ElementTree as ET
from table import sha,schema,read_table
sys.dont_write_bytecode=True

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def encode(data):
    return json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2)+"\n"

def save(path,data):
    path.write_text(data,encoding="utf8",newline="\n")

def inspect(path):
    if path.suffix.lower()==".json":
        case=read(path)
        for f in case.get("input_files",[]):
            if not isinstance(f,dict) or not f.get("path"):continue
            src=(path.parent/f["path"]).resolve()
            if not src.is_relative_to(path.resolve().parent) or not src.is_file():
                raise ValueError("check input path "+str(f["path"]))
            if src.stat().st_size!=f.get("bytes",src.stat().st_size) or sha(src)!=f.get("sha256",sha(src)):
                raise ValueError("input fingerprint mismatch "+src.name)
        print(encode({k:case.get(k) for k in ["case_id","task_file","input_files","output_contract"]}))
    elif path.suffix.lower() in (".db",".sqlite",".sqlite3"):
        print(encode(schema(path)))
    else:
        h,r=read_table(path,{})
        print(encode(dict(columns=h,records=len(r),preview=r[:3],sha256=sha(path))))

def caption(m):
    q=m["provenance"]
    series=", ".join(f"{name} n={m['group_n'][k]}" for k,name in zip(m["order"],m["names"]))
    lines=[m["panel"]+"  "+m["title"],m["rationale"]]
    if m["kind"]!="corr":lines.append(f"X: {m['xlabel']}. Y: {m['ylabel']}.")
    lines.append(f"{q['source']} — {m['n']}/{q['input_n']} retained ({series}); excluded {len(q['excluded'])}.")
    if q["issues"]:lines.append("Flags (may overlap): "+", ".join(f"{k} ×{v}" for k,v in q["issues"].items())+".")
    lines.extend(m["notes"])
    if m["kind"]=="scatter":
        for s,name in zip(m["marks"],m["names"]):
            if "slope" in s:
                lines.append(f"{name}: y = {s['slope']:.5g} x {s['intercept']:+.5g}, R² = {s['r2']:.4g}.")
    return " ".join(lines)

def visible_ticks(axis):
    return [t.label1 for t in axis._update_ticks() if t.label1.get_visible()]

def layout_check(fig):
    from matplotlib.text import Text
    renderer=fig.canvas.get_renderer()
    texts=[]
    for ax in fig.axes:
        texts.extend([ax._left_title,ax.title,ax.xaxis.label,ax.yaxis.label,*ax.texts,*visible_ticks(ax.xaxis),*visible_ticks(ax.yaxis)])
        if ax.get_legend():texts.extend(ax.get_legend().findobj(Text))
    for t in texts:
        if not t.get_visible() or not t.get_text().strip():continue
        b=t.get_window_extent(renderer)
        if b.width and b.height and (b.x0<-.5 or b.y0<-.5 or b.x1>fig.bbox.width+.5 or b.y1>fig.bbox.height+.5):
            raise ValueError("text off canvas: "+t.get_text()+"; increase size_inches")
    for ax in fig.axes:
        for axis in (ax.xaxis,ax.yaxis):
            boxes=[t.get_window_extent(renderer) for t in visible_ticks(axis) if t.get_text()]
            if any(a.overlaps(b) for i,a in enumerate(boxes) for b in boxes[:i]):
                raise ValueError("overlapping ticks: increase size, rotate or wrap labels")
        if ax.get_legend():
            leg=ax.get_legend().get_window_extent(renderer)
            if any(t.get_text() and leg.overlaps(t.get_window_extent(renderer)) for t in [ax.xaxis.label,*visible_ticks(ax.xaxis)]):
                raise ValueError("legend overlaps x labels; increase figure height")

def svg_check(fig,axes,panels,path):
    import numpy as np
    root=ET.parse(path).getroot()
    nodes={e.get("id"):e for e in root.iter() if e.get("id")}
    width,height=map(float,root.get("viewBox").split()[2:])
    if not np.allclose([width,height],fig.get_size_inches()*72):raise ValueError("wrong SVG dimensions")
    for ax,m in zip(axes,panels):
        if m["kind"] not in ("scatter","box"):continue
        for mark in m["marks"]:
            node=nodes[mark["gid"]]
            xy=np.array([[float(t.get("x")),float(t.get("y"))] for t in node.iter("{http://www.w3.org/2000/svg}use")])
            want=ax.transData.transform(np.column_stack([mark["x"],mark["y"]]))*72/fig.dpi
            want[:,1]=height-want[:,1]
            if xy.shape!=want.shape or not np.allclose(xy,want,atol=.002,rtol=0):
                raise ValueError("SVG points differ from transformed observations")
            mark["svg_checked"]=len(xy)
            mark["max_delta_pt"]=float(np.abs(xy-want).max())

def render(source,plan,out):
    import matplotlib as mpl
    mpl.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager as fm
    import numpy as np
    from PIL import Image,ImageOps,__version__ as pillow
    from panels import draw,need
    p=read(plan)
    ps=p.get("panels",[{}])
    need(1<=len(ps)<=12,"use 1-12 panels per figure")
    cols=p.get("cols",min(2,len(ps)))
    need(1<=cols<=len(ps),"invalid cols")
    rows=(len(ps)+cols-1)//cols
    width,height=p.get("size_inches",[5.2*cols,4.35*rows])
    dpi=p.get("dpi",300)
    size=p.get("font_size",9)
    need(type(dpi)==int and dpi>=300 and min(width,height)>0 and width*height*dpi*dpi<=60e6 and size>=7,
         "require >=300 dpi, >=7 pt and <=60 MP; split large figures")
    family=p.get("font_family","DejaVu Sans")
    font=Path(fm.findfont(fm.FontProperties(family=[family]),fallback_to_default=False))
    need(not out.exists() or not any(out.iterdir()),"use empty output directory")
    out.mkdir(exist_ok=True,parents=True)
    params={"svg.hashsalt":"evidence-plotting-v2","svg.fonttype":"none","pdf.fonttype":42,"font.family":family,
            "font.size":size,"figure.facecolor":"white","axes.facecolor":"white","axes.linewidth":.8,
            "text.color":"#192F42","axes.labelcolor":"#192F42","axes.edgecolor":"#435566",
            "axes.titlecolor":"#192F42","axes.formatter.useoffset":False,"text.parse_math":False,
            "axes.unicode_minus":True,"path.simplify":False,"savefig.bbox":None}
    with warnings.catch_warnings(),plt.rc_context(params):
        warnings.filterwarnings("error",message=".*Glyph .*missing.*")
        warnings.filterwarnings("error",message=".*constrained_layout not applied.*")
        fig,aa=plt.subplots(rows,cols,figsize=(width,height),layout="constrained",squeeze=False,dpi=120)
        try:
            axes=list(aa.flat)
            for ax in axes[len(ps):]:fig.delaxes(ax)
            panels=[]
            for i,sub in enumerate(ps):
                if "panels" in p and set(sub)&{"case_id","panels","cols","size_inches","dpi","font_size","font_family"}:
                    raise ValueError("place figure settings at top level")
                cfg={**p,**sub}
                key=chr(65+i)
                cfg["title"]=((key+"   ") if len(ps)>1 else "")+cfg.get("title","")
                m=draw(fig,axes[i],source,cfg,key)
                m.update(panel=key,title=sub.get("title",p.get("title","")),xlabel=axes[i].get_xlabel(),ylabel=axes[i].get_ylabel())
                if cfg.get("note"):m["notes"].append(cfg["note"])
                panels.append(m)
            fig.canvas.draw()
            fig.set_layout_engine("none")
            fig.canvas.draw()
            layout_check(fig)
            for ax,m in zip(axes,panels):
                m["axes"]={key:dict(scale=axis.get_scale(),limits=list(map(float,axis.get_view_interval())),
                           ticks=[t.get_text() for t in visible_ticks(axis)],offset=axis.get_offset_text().get_text())
                           for key,axis in zip("xy",[ax.xaxis,ax.yaxis])}
            fig.savefig(out/"figure.png",dpi=dpi)
            fig.savefig(out/"figure.svg",metadata={"Date":None})
            svg_check(fig,axes,panels,out/"figure.svg")
            fig.savefig(out/"figure.pdf",metadata={"CreationDate":None,"ModDate":None})
        finally:
            plt.close(fig)
    pdf=(out/"figure.pdf").read_bytes()
    need(pdf.startswith(b"%PDF") and b"/FontFile" in pdf and pdf.strip().endswith(b"%%EOF"),"check PDF font embedding")
    with Image.open(out/"figure.png") as im:
        im.load()
        pixel=list(im.size)
        need(abs(im.width-width*dpi)<=1 and abs(im.height-height*dpi)<=1 and
             all(abs(v-dpi)<.05 for v in im.info["dpi"]),"PNG size/dpi mismatch")
        im.thumbnail((1200,950))
        gray=ImageOps.grayscale(im)
        need(gray.getextrema()[0]<210,"blank PNG")
        gray.save(out/"gray.png")
    with (out/"plot-data.csv").open("w",newline="",encoding="utf8") as f:
        wr=csv.writer(f)
        wr.writerow(["panel","source_record","id_json","values_json"])
        for m in panels:
            q=m["provenance"]
            good=[e for e in q["ledger"] if not e["reasons"]]
            need(len(good)==m["n"]==sum(m["group_n"].values())==q["input_n"]-len(q["excluded"]),"unbalanced records")
            for e in good:wr.writerow([m["panel"],e["record"],json.dumps(e["id"],ensure_ascii=False),json.dumps(e["values"],ensure_ascii=False)])
    captions="\n\n".join(caption(m) for m in panels)+"\n"
    save(out/"caption.md",captions)
    for name in ["plot_data.py","panels.py","table.py"]:
        shutil.copyfile(Path(__file__).with_name(name),out/name)
    shutil.copyfile(plan,out/"plan.json")
    meta=dict(case_id=p.get("case_id"),source=source.name,source_sha256=sha(source),plan=p,panels=panels,caption=captions,
              versions=dict(python=platform.python_version(),matplotlib=mpl.__version__,numpy=np.__version__,
                            pillow=pillow,sqlite=sqlite3.sqlite_version,scipy=getattr(sys.modules.get("scipy"),"__version__",None)),
              export=dict(font=family,font_sha256=sha(font),dpi=dpi,pixels=pixel,inches=[width,height],font_size=size,
                          pdf_font_stream=True,svg_text=True),
              replay="python plot_data.py SOURCE plan.json NEW_DIRECTORY",
              hashes={f.name:sha(f) for f in sorted(out.iterdir()) if f.is_file()})
    save(out/"figure-evidence.json",encode(meta))
    return meta

def verify(source,plan,out):
    with tempfile.TemporaryDirectory() as tmp:
        fresh=Path(tmp)
        data=render(source,plan,fresh)
        for f in fresh.iterdir():
            if f.name=="caption.md":
                fc=f.read_text(encoding="utf8")
                ac=(out/f.name).read_text(encoding="utf8")
                if fc!=ac and fc.strip() not in ac:
                    raise ValueError("changed or stale artifact: "+f.name)
            elif sha(out/f.name)!=sha(f):raise ValueError("changed or stale artifact: "+f.name)
        return data

if __name__=="__main__":
    args=list(map(Path,sys.argv[1:]))
    if len(args)==1:inspect(*args)
    elif len(args)==3:
        result=render(*args)
        for m in result["panels"]:print(caption(m))
    else:raise SystemExit("plot_data.py CASE_OR_TABLE | SOURCE PLAN EMPTY_DIRECTORY")

