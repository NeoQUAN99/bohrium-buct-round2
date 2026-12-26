"""Produce reproducible, editable plots plus the exact plotted records."""
import argparse
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from table import select, sha


def run(source, spec, output):
    kind = spec["kind"]
    if kind not in {"scatter", "box", "hist"}:
        raise ValueError("kind must be scatter, box or hist")
    y, x, group = spec["y"], spec.get("x"), spec.get("group")
    cats = [group] if group else []
    nums = list(dict.fromkeys([x,y])) if kind == "scatter" else [y]
    rows, provenance = select(source, spec, cats, nums)
    if not rows:
        raise ValueError("No valid rows for plot")
    output.mkdir(parents=True, exist_ok=True)
    groups = {}
    for _, _, row in rows:
        groups.setdefault(row[group] if group else "All", []).append(row)
    order = spec.get("group_order",sorted(groups))
    if len(order)!=len(groups) or set(order)!=set(groups):
        raise ValueError("group_order must cover every plotted group exactly once")
    colors = ["#0072B2","#D55E00","#009E73","#CC79A7","#56B4E9","#555555"]
    markers = ["o","s","^","D","v","P"]
    with plt.rc_context({"svg.fonttype":"none", "pdf.fonttype":42, "font.size":11,
                         "font.family":spec.get("font_family","DejaVu Sans")}):
        fig, ax = plt.subplots(figsize=spec.get("size_inches",[6.6,4.4]), layout="constrained")
        if kind=="box":
            ax.boxplot([[r[y] for r in groups[k]] for k in order], tick_labels=order, showfliers=False)
            for i,k in enumerate(order,1):
                data=groups[k]
                positions=[i+(((j*31)%101)/100-.5)*.25 for j in range(len(data))]
                ax.scatter(positions,[r[y] for r in data],s=12,alpha=.60,color=colors[(i-1)%6])
            ax.set(xlabel=spec.get("x_label", group or ""),ylabel=spec["y_label"])
        elif kind=="hist":
            import numpy as np
            bins = np.histogram_bin_edges([r[y] for _,_,r in rows], bins=spec.get("bins","auto"))
            for i,k in enumerate(order):
                ax.hist([r[y] for r in groups[k]],bins=bins,histtype="step",linewidth=1.6,
                        color=colors[i%6],linestyle=["solid","dashed","dotted"][i%3],label=k)
            provenance["bin_edges"] = bins.tolist()
            ax.set(xlabel=spec["y_label"], ylabel="Count")
        else:
            for i,k in enumerate(order):
                data=groups[k]
                ax.scatter([r[x] for r in data],[r[y] for r in data],s=24,alpha=.7,
                           color=colors[i%6],marker=markers[i%6],label=k)
            ax.set(xlabel=spec["x_label"],ylabel=spec["y_label"])
        if group and kind!="box":
            ax.legend(title=spec.get("group_label",group), frameon=False)
        ax.set_title(spec.get("title",""),loc="left",pad=10)
        ax.spines[["top","right"]].set_visible(False)
        fig.savefig(output/"figure.svg")
        fig.savefig(output/"figure.png",dpi=spec.get("dpi",300))
        plt.close(fig)
    with (output/"plot-data.csv").open("w",newline="",encoding="utf-8") as file:
        fields=["source_record"] + [f"id:{k}" for k in spec.get("id_columns",[])] + ["field:"+k for k in dict.fromkeys(cats+nums)]
        writer=csv.DictWriter(file,fields)
        writer.writeheader()
        for index,identity,row in rows:
            writer.writerow(dict(source_record=index,**{f"id:{k}":v for k,v in identity.items()},
                                 **{"field:"+k:v for k,v in row.items()}))
    provenance.update(kind=kind,group_n={k:len(groups[k]) for k in order}, dpi=spec.get("dpi",300),
                      plot_data_sha256=sha(output/"plot-data.csv"), matplotlib=matplotlib.__version__)
    (output/"figure-evidence.json").write_text(json.dumps(provenance,ensure_ascii=False,indent=2),encoding="utf-8")
    return provenance


if __name__=="__main__":
    p=argparse.ArgumentParser()
    for key in ["source","plan","output"]: p.add_argument(key,type=Path)
    a=p.parse_args()
    run(a.source,json.loads(a.plan.read_text(encoding="utf-8")),a.output)
