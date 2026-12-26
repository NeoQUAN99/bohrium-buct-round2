"""Convert each panel's eligible records into artists and a machine-readable mark register."""
import datetime as dt
import math
import numpy as np
from matplotlib import dates
from matplotlib.cbook import boxplot_stats
from matplotlib.ticker import MaxNLocator
from table import select

INK=["#006CA6","#B44809","#00745B","#814A92","#765300","#353B45"]
SHAPES=["o","s","^","D","v","P"]
LINES=["-","--","-.",":",(0,(5,2,1,2,1,2)),(0,(2,2))]
WHY={"scatter":"Paired quantitative observations retain individual values and reveal overlap.",
     "box":"Quartiles describe spread without a normal model; raw points keep tails visible.",
     "hist":"Common bin boundaries make frequency distributions comparable.",
     "mean":"Point intervals compare group means and explicitly defined uncertainty.",
     "bar":"Zero-based lengths compare group means.",
     "line":"Ordered x values show change; recorded gaps interrupt the line.",
     "corr":"A fixed signed scale compares pairwise linear associations on a common sample."}

def need(cond,msg):
    if not cond:raise ValueError(msg)

def label(p,k):
    text=p.get("labels",{}).get(k,k)
    unit=p.get("units",{}).get(k) or p.get("unit_rules",{}).get(k,{}).get("target")
    return f"{text} ({unit})" if unit else text

def draw(fig,ax,path,p,prefix):
    allowed=set("""case_id panels cols size_inches dpi font_size font_family kind x y group color date fit error
        log_x log_y columns group_order names why title labels units unit_rules x_label y_label group_label
        count_label bins clim point_size rotation legend_cols note sql params delimiter encoding id_columns
        missing bounds where xlim ylim""".split())
    need(not set(p)-allowed,"unknown plan keys: "+str(sorted(set(p)-allowed)))
    kind=p["kind"]
    need(kind in WHY,"unknown kind")
    x,y,g,c=[p.get(k) for k in ("x","y","group","color")]
    date=p.get("date",False)
    need(not date or kind=="line","date requires line")
    need(not c or kind=="scatter","continuous color requires scatter")
    need(not g or kind!="corr","split correlations into panels")
    need(not p.get("fit") or kind=="scatter" and p["fit"]=="ols","fit requires scatter and ols")
    need(not p.get("error") or kind in ("mean","bar"),"error requires mean/bar")
    need(not p.get("log_x") or kind in ("scatter","line","hist") and not date,"invalid log x")
    need(not p.get("log_y") or kind in ("scatter","line","box","mean"),"invalid log y")
    cat=[g] if g else []
    if "bins" in p:need(kind=="hist","bins only apply to hist")
    if "clim" in p:need(c,"clim requires color")
    if "point_size" in p:need(p["point_size"]>0,"point_size must be positive")
    if kind=="corr":
        need(not any(k in p for k in ("xlim","ylim")),"correlation axes fixed")
        num=p["columns"]
        need(2<=len(num)<=15,"use 2-15 numeric columns per correlation panel")
    else:
        num=[y]
        if kind in ("line","scatter"):
            (cat if date else num).append(x)
        if c and c not in num:num.append(c)
    rows,q=select(path,p,cat,num)
    need(rows,"no eligible records; check dictionary, keys and exclusions")
    groups={}
    for i,_,r in rows:
        groups.setdefault(r[g] if g else "All",[]).append((i,r))
    order=p.get("group_order",sorted(groups))
    need(len(order)==len(groups) and set(order)==set(groups),"group_order must cover observed groups once")
    need(len(order)<=6,"split >6 groups into labelled panels using an explicit filter")
    names=[p.get("names",{}).get(k,k) for k in order]
    need(len(set(names))==len(names) and all(str(v).strip() for v in names),"ambiguous group names")
    marks=[]
    notes=[]
    sizes={k:len(groups[k]) for k in order}
    m=dict(kind=kind,n=len(rows),group_n=sizes,order=order,names=names,provenance=q,marks=marks,
           rationale=p.get("why",WHY[kind]),notes=notes)
    ax.set_title(p.get("title",""),loc="left",pad=9,fontsize=p.get("font_size",9)+1.5,fontweight="bold")
    ax.spines[["top","right"]].set_visible(False)
    ax.set_axisbelow(True)
    ax.grid(axis="y",color="#DCE2E8",linewidth=.55)
    if p.get("where"):notes.append("Subset (original values): "+str(p["where"])+".")
    if g:notes.append("Groups: "+p.get("group_label",label(p,g))+".")
    if kind=="corr":
        a=np.array([[r[k] for k in num] for _,_,r in rows])
        need(len(rows)>=3 and np.all(np.ptp(a,axis=0)>0),"insufficient n or constant column")
        matrix=np.corrcoef(a.T)
        need(np.isfinite(matrix).all(),"undefined correlation")
        im=ax.imshow(matrix,cmap="RdBu_r",vmin=-1,vmax=1,interpolation="nearest")
        im.set_gid(prefix+"-matrix")
        fig.colorbar(im,ax=ax,shrink=.82,label="Pearson r")
        labels=[label(p,k) for k in num]
        ax.set_xticks(range(len(num)),labels,rotation=45,ha="right")
        ax.set_yticks(range(len(num)),labels)
        ax.grid(False)
        for (j,i),v in np.ndenumerate(matrix):
            ax.text(i,j,f"{v:.2f}",ha="center",va="center",color="white" if abs(v)>.58 else "#101820")
            marks.append(dict(row=num[j],column=num[i],r=float(v)))
        m.update(scale=[-1,1],records=[i for i,_,r in rows])
        notes.append("Pearson r, listwise complete observations; labels rounded to two decimals.")
        return m
    yl=p.get("y_label") or label(p,y)
    xl=p.get("x_label") or (label(p,x) if kind in ("scatter","line") else p.get("group_label",label(p,g) if g else ""))
    if kind=="hist":
        xl,yl=yl,p.get("count_label","Count")
        edges=np.histogram_bin_edges([r[y] for _,_,r in rows],bins=p.get("bins","auto"))
        need(2<=len(edges)<=501 and np.all(np.diff(edges)>0) and np.isfinite(edges).all(),"invalid or excessive bins")
        if p.get("log_x"):need(edges[0]>0,"log bins must be positive")
        m["bin_edges"]=edges.tolist()
        notes.append("Counts by common intervals [left, right), last closed at both ends.")
        ax.yaxis.set_major_locator(MaxNLocator(integer=True))
    ax.set(xlabel=xl,ylabel=yl)
    if p.get("log_x"):
        need(all(r[y if kind=="hist" else x]>0 for _,_,r in rows),"log x requires positive observations")
        ax.set_xscale("log")
        notes.append("Log10 x-axis.")
    if p.get("log_y"):
        need(all(r[y]>0 for _,_,r in rows),"log y requires positive observations")
        ax.set_yscale("log")
        notes.append("Log10 y-axis.")
    if c:
        vals=[r[c] for _,_,r in rows]
        lo,hi=p.get("clim",[min(vals),max(vals)])
        need(lo<hi and lo<=min(vals) and hi>=max(vals),"color limits clip or collapse data")
        m.update(color_field=c,scale=[lo,hi])
        notes.append(f"Color encodes {label(p,c)} from {lo:g} to {hi:g} (cividis).")
    for j,key in enumerate(order):
        subset=groups[key]
        ids=[i for i,r in subset]
        a=np.array([r[y] for _,r in subset])
        n=len(a)
        color=INK[j]
        series=prefix+"-g"+str(j)
        rec=dict(group=key,records=ids,gid=series,n=n,color=None if c else color,
                 minimum=float(min(a)),maximum=float(max(a)),mean=float(np.mean(a)),median=float(np.median(a)))
        marks.append(rec)
        if kind=="hist":
            counts,_=np.histogram(a,bins=edges)
            need(counts.sum()==n,"histogram would omit observations")
            b=np.searchsorted(edges,a,side="right")-1
            rec.update(counts=counts.tolist(),bin_index=np.minimum(b,len(edges)-2).tolist(),line=str(LINES[j]))
            ax.stairs(counts,edges,linewidth=1.6,linestyle=LINES[j],label=names[j],color=color,gid=series)
            ax.set_ylim(bottom=0)
        elif kind in ("box","scatter"):
            style=dict(color=color)
            if kind=="box":
                stats=boxplot_stats(a,whis=1.5)[0]
                rec.update(box={k:float(stats[k]) for k in ("q1","med","q3","whislo","whishi")})
                art=ax.bxp([stats],positions=[j],widths=.54,showfliers=False,manage_ticks=False,
                           medianprops={"color":"#101820","linewidth":2},boxprops={"color":color,"linewidth":1.3})
                art["boxes"][0].set_gid(series+"-box")
                u=j+np.random.default_rng(100+j).uniform(-.195,.195,n)
            else:
                u=np.array([r[x] for i,r in subset])
                rec["unique_xy"]=len(set(zip(u,a)))
                if c:
                    cv=[r[c] for i,r in subset]
                    rec["color_values"]=cv
                    style=dict(c=cv,cmap="cividis",vmin=lo,vmax=hi)
                if p.get("fit"):
                    need(n>=3 and np.ptp(u)>0 and np.ptp(a)>0,"OLS needs variation and n>=3")
                    slope,intercept=np.polyfit(u,a,1)
                    r=float(np.corrcoef(u,a)[0,1])
                    limits=np.linspace(min(u),max(u),151)
                    predicted=limits*slope+intercept
                    need(not p.get("log_y") or min(predicted)>0,"fit outside log domain")
                    ax.plot(limits,predicted,color=color,linestyle=LINES[j],lw=1.4,gid=series+"-fit")
                    rec.update(slope=float(slope),intercept=float(intercept),r=r,r2=r*r)
            rec.update(x=u.tolist(),y=a.tolist(),marker=SHAPES[j])
            dots=ax.scatter(u,a,s=p.get("point_size",14 if n<400 else 8),marker=SHAPES[j],label=names[j],
                            alpha=1 if c else .68,linewidths=.25,edgecolors="white",gid=series,**style)
            if c and j==0:fig.colorbar(dots,ax=ax,label=label(p,c),shrink=.85)
            need(np.array_equal(dots.get_offsets(),np.column_stack([u,a])),"artist offsets differ")
        elif kind=="line":
            def number(v):
                return float(dates.date2num(dt.datetime.fromisoformat(v))) if date else v
            pts={number(r[x]):(i,r[y]) for i,r in subset}
            need(len(pts)==n,"repeated x in line; aggregate explicitly or use scatter")
            excluded=[e for e in q["excluded"] if not any(k.startswith("filter:") for k in e["reasons"])]
            gaps={number(e["values"][x]) for e in excluded if x in e["values"] and
                  (not g or e["values"].get(g)==key)}-set(pts)
            need(not any(x not in e["values"] and (not g or e["values"].get(g)==key) for e in excluded),
                 "unlocated gap: resolve missing x before connecting")
            xs=sorted(set(pts)|gaps)
            ys=[pts.get(t,(None,None))[1] for t in xs]
            rec.update(x=xs,y=ys,records=[pts.get(t,(None,None))[0] for t in xs],gaps=sorted(gaps),marker=SHAPES[j])
            if date:
                ax.xaxis_date()
                all_dates=sorted({number(e["values"][x]) for e in q["ledger"] if x in e["values"] and
                                  not any(k.startswith("filter:") for k in e["reasons"])})
                if len(all_dates)<=6 and all(t.is_integer() for t in all_dates):
                    ax.set_xticks(all_dates)
                    ax.xaxis.set_major_formatter(dates.DateFormatter("%Y-%m-%d"))
                    ax.tick_params(axis="x",labelrotation=25 if len(all_dates)>3 else 0)
                    if len(all_dates)==1:ax.set_xlim(all_dates[0]-.5,all_dates[0]+.5)
                else:
                    locator=dates.AutoDateLocator(minticks=3,maxticks=6)
                    ax.xaxis.set_major_locator(locator)
                    ax.xaxis.set_major_formatter(dates.ConciseDateFormatter(locator))
            if gaps:notes.append(f"{names[j]}: {len(gaps)} explicit gaps.")
            ax.plot(xs,[np.nan if v is None else v for v in ys],marker=SHAPES[j],markersize=4,
                    linestyle=LINES[j],color=color,label=names[j],gid=series)
        else:
            err=p.get("error","sd")
            need(err in ("sd","se","ci95","none"),"unknown error type")
            half=None
            if err!="none" and n>=2:
                half=float(np.std(a,ddof=1))
                if err!="sd":half/=math.sqrt(n)
                if err=="ci95":
                    from scipy.stats import t
                    half*=float(t.ppf(.975,n-1))
            elif n<2 and err!="none":notes.append(f"{names[j]} n=1, interval unavailable.")
            center=rec["mean"]
            rec.update(half_width=half,error=err,interval=None if half is None else [center-half,center+half])
            need(not p.get("log_y") or center-(half or 0)>0,"interval crosses zero on log axis")
            if kind=="bar":
                ax.bar(j,center,color=color,width=.62,gid=series)
            ax.errorbar(j,center,yerr=half,fmt="o" if kind=="mean" else "none",color=color,
                        capsize=4,ecolor="#202932",gid=series+"-interval")
    if kind in ("box","bar","mean"):
        ax.set_xticks(range(len(order)),names,rotation=p.get("rotation",0))
        ax.set_xlim(-.6,len(order)-.4)
        if kind=="box":
            notes.append("Median, Q1–Q3, whiskers to most extreme values within 1.5 IQR; all points jittered horizontally only.")
        else:
            notes.append("Arithmetic means. "+dict(sd="Bars indicate ±1 sample SD.",se="Bars indicate ±1 SE (sample SD/√n).",
                         ci95="Two-sided 95% Student t intervals (df=n−1), assuming independent, approximately normal observations.",
                         none="No intervals.")[err])
            if kind=="bar":
                ax.axhline(0,color="#243447",lw=.8,zorder=0)
                ax.margins(y=.08)
                for patch in ax.patches:patch.sticky_edges.y.clear()
    elif g:
        legend=ax.legend(title=p.get("group_label",label(p,g)),loc="upper center",bbox_to_anchor=(.5,-.22),
                         ncol=p.get("legend_cols",min(3,len(names))),frameon=False,columnspacing=1,handletextpad=.45)
        if c:
            for handle in getattr(legend,"legend_handles",[]):
                handle.set_color("#394455")
    if p.get("fit"):notes.append("Groupwise unweighted OLS in original units over observed ranges; descriptive only.")
    if kind=="scatter":
        notes.append("One mark per observation; equal coordinates may overlap.")
        ax.margins(.07)
    for k,setter,extent in [("xlim",ax.set_xlim,ax.dataLim.intervalx),("ylim",ax.set_ylim,ax.dataLim.intervaly)]:
        if k not in p:continue
        lo,hi=p[k]
        need(not (k=="xlim" and (date or kind in ("mean","box","bar"))),"fixed categorical or date x")
        need(math.isfinite(lo) and math.isfinite(hi) and lo<hi and lo<=extent[0] and hi>=extent[1],
             "axis limits clip data or error bars")
        if p.get("log_"+k[0]):need(lo>0,"invalid log limit")
        if k=="ylim" and kind in ("hist","bar"):need(lo<=0<=hi,"include zero baseline")
        setter(lo,hi)
    return m

