"""Evidence Statistics. No automatic test switching or outcome-dependent deletion."""
import sys,json,sqlite3,platform,math,itertools
from pathlib import Path
import numpy as np
import scipy
from scipy import stats as st
from table import select,sha,schema
from inference import basic,contrast,linear,grouped,alpha

def serial(x):
    if isinstance(x,np.generic):return x.item()
    raise TypeError(str(type(x)))

def encode(obj):
    return json.dumps(obj,ensure_ascii=False,indent=2,default=serial,allow_nan=False)

def read(path):
    def unique(items):
        d=dict(items)
        if len(d)!=len(items):raise ValueError("duplicate JSON key")
        return d
    return json.loads(Path(path).read_text(encoding="utf-8-sig"),object_pairs_hook=unique,parse_constant=lambda x:int(x))

def run(path,p):
    m,y=p["method"],p["value"]
    allowed="case_id method value x group pairs confidence id_columns missing bounds sql params encoding delimiter unit_rules units basis threshold seed design expected_n expected_groups effect_bootstrap"
    if set(p)-set(allowed.split()):raise ValueError("unknown plan keys "+str(set(p)-set(allowed.split())))
    level=p.get("confidence",.95)
    if not 0<level<1 or not 0<1-level<1:raise ValueError("invalid confidence")
    multi=m in ("welch","anova","rank")
    if not multi and m not in ("describe","linear","paired","correlation"):raise ValueError("unsupported design")
    if p.get("design","paired" if m=="paired" else "independent")!=("paired" if m=="paired" else "independent"):raise ValueError("design and method disagree")
    if m=="paired" and not p.get("id_columns"):raise ValueError("pair ID required")
    x=p.get("x",[])
    xs=[x] if isinstance(x,str) else x
    if m in ("linear","paired","correlation") and not xs or m=="paired" and len(xs)!=1:
        raise ValueError("specify predictors or one matched field")
    if multi and xs:raise ValueError("group comparisons do not adjust for covariates")
    if m in ("correlation","linear","paired") and "group" in p:raise ValueError("group would be ignored; filter or encode it explicitly")
    if not multi and "pairs" in p and m!="describe":raise ValueError("pairs only apply to group tests")
    if set(p.get("id_columns",[]))&set([y,*xs]):raise ValueError("do not use measurement columns as identifiers")
    cat=[p["group"]] if multi or m=="describe" and "group" in p else []
    rows,prov=select(path,p,cat,[y,*xs])
    units={**p.get("units",{}),**{k:v["target"] for k,v in p.get("unit_rules",{}).items()}}
    warnings=[]
    if not units.get(y):warnings.append("结局单位未确认，量纲解释待核。")
    for var in xs:
        if not units.get(var):warnings.append(var+" 单位未确认，请查字段字典。")
    if not p.get("id_columns"):warnings.append("没有指定观测主键，无法排除重复抽样。")
    if prov["excluded"]:warnings.append("仅分析完整有效记录，若缺失与结局有关，估计可能偏移。")
    if prov["exclusion_rate"] and prov["exclusion_rate"]>.2:warnings.append("排除超过两成，请核对选择偏差并做敏感性分析。")
    if "expected_n" in p and p["expected_n"]!=prov["input_n"]:warnings.append("原始行数不符，检查数据版本及查询。")
    out=dict(method=m,case_id=p.get("case_id"),confidence=level,provenance=prov,plan=p,units=units,
        environment=dict(python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__,sqlite=sqlite3.sqlite_version),
        warnings=warnings,status="ok",scripts={s:sha(Path(__file__).with_name(s)) for s in ["analyze.py","inference.py","table.py"]})
    if not rows:return dict(out,status="partial",reason="no valid observations")
    if p.get("expected_n",prov["input_n"])!=prov["input_n"]:out["status"]="partial"
    def vector(k):return np.array([r[k] for _,_,r in rows])
    Y=vector(y)
    records=[i for i,_,_ in rows]
    out["overall"]=basic(Y,level)
    out["predictors"]={k:basic(vector(k),level) for k in xs}
    groups={}
    if cat:
        labels=vector(cat[0])
        groups={k:Y[labels==k] for k in sorted(set(labels.tolist()))}
        planned=p.get("expected_groups",sorted(prov["flow"]))
        if set(planned)!=set(groups):
            warnings.append("组别与计划不一致或存在整组缺失，请核查原始标签。暂不作总体推断。")
            out["status"]="partial"
        if multi:
            out.update(grouped(groups,{**p,"expected_groups":planned},level))
            if any(r["p"] is None for r in out["comparisons"]) or out["omnibus"]["p"] is None:
                out["status"]="partial"
            if out["levene_median_p"] is not None and out["levene_median_p"]<alpha(level):
                warnings.append("方差齐性存疑，等方差方法需谨慎，优先核查 Welch 敏感性结果。")
            if any(b["sd"]==0 for b in out["groups"].values()):
                warnings.append("存在组内常量，标准误和近似检验可能退化。")
            if m=="rank":
                seed=p.get("seed",2026)
                out.update(seed=seed,bootstrap="independent within-group percentile, 999 resamples")
                rng=np.random.default_rng(seed)
                for r in out["comparisons"]:
                    if r["p"] is None:continue
                    a,b=groups[r["a"]],groups[r["b"]]
                    boot=[]
                    for _ in range(999):
                        aa=rng.choice(a,len(a));bb=np.sort(rng.choice(b,len(b)))
                        boot.append(np.mean(np.searchsorted(bb,aa)+np.searchsorted(bb,aa,side="right"))/len(b)-1)
                    r["ci"]=np.quantile(boot,[(1-level)/2,(1+level)/2]).tolist()
        else:out["groups"]={k:basic(v,level) for k,v in groups.items()}
    elif m=="paired":
        if not units.get(y) or units.get(y)!=units.get(xs[0]):raise ValueError("missing or incompatible pair units")
        out["paired"]=contrast(Y,vector(xs[0]),level,"paired")
        if out["paired"]["p"] is None:out["status"]="partial"
    elif m=="linear":
        out.update(linear(np.column_stack([vector(k) for k in xs]),Y,xs,level,records))
        if out.get("koenker_bp_p",1) is not None and out.get("koenker_bp_p",1)<alpha(level):
            warnings.append("残差异方差预警，请比较 HC3 稳健区间。")
        if out.get("influential"):warnings.append("存在高影响观测，按记录号查原表，未自动删除。")
        if any(b.get("vif",0)>5 for b in out.get("coefficients",[])):
            warnings.append("部分 VIF 超过 5，请检查共线性，单个条件斜率可能不稳定。")
        if any("hc3_ci" not in b for b in out.get("coefficients",[])):
            warnings.append("杠杆接近 1 或稳健标准误退化，部分 HC3 区间不可估。")
    elif m=="correlation":
        results=[]
        for k in xs:
            X=vector(k)
            if len(Y)<4 or not np.ptp(Y) or not np.ptp(X):
                results.append(dict(x=k,**dict(p=None,reason="n<4 or constant input")))
                out["status"]="partial";continue
            r,pv=st.pearsonr(X,Y)
            z=st.norm.isf((1-level)/2)/np.sqrt(len(Y)-3)
            ci=[r,r] if abs(r)>=1 else np.tanh(np.arctanh(r)+np.array([-z,z])).tolist()
            results.append(dict(x=k,r=r,p=pv,ci=ci,spearman=st.spearmanr(X,Y)[0]))
        from inference import holm
        holm(results,level)
        out["correlations"]=results
    if "effect_bootstrap" in p:
        if m not in ("welch","anova","paired"):raise ValueError("effect_bootstrap needs mean comparisons")
        from inference import effect_intervals
        effect_intervals(out,groups,Y-vector(xs[0]) if m=="paired" else None,p["effect_bootstrap"],p.get("seed",2026))
    if out.get("reason"):out["status"]="partial"
    out["outlier_records"]=[]
    out["outlier_basis"]="paired difference" if m=="paired" else "within-group outcome" if cat else "outcome"
    basis=basic(Y-vector(xs[0]),level) if m=="paired" else out["overall"]
    for i,_,row in rows:
        b=out["groups"][row[cat[0]]] if cat else basis
        value=row[y]-row[xs[0]] if m=="paired" else row[y]
        if not b["fences"][0]<=value<=b["fences"][1]:out["outlier_records"].append(i)
    if out["outlier_records"]:warnings.append("存在 1.5 IQR 围栏外观测，已保留，请核查真实极端值或录入错误。")
    diag=out.get("groups",{"all":out.get("residual_summary",out.get("paired",{}).get("differences",out["overall"]))})
    if any(b["n"]<5 for b in diag.values()):warnings.append("存在不足 5 条的样本，区间或近似检验可能不稳定。")
    if any(b["shapiro_p"] is not None and b["shapiro_p"]<alpha(level) for b in diag.values()):
        warnings.append("正态性诊断提示偏离，结合分布和样本量评估推断稳健性。")
    if out["status"]=="ok" and warnings:out["status"]="review"
    return out

def fmt(v):
    return "不可估" if v is None else f"{v:.6g}"

def prob(p):
    return "极小（数值舍入至零）" if p==0 else fmt(p)

def report(r):
    p=r["plan"];q=r["provenance"];unit=r["units"].get(p["value"],"单位待核")
    lines=["# 统计分析与结果解读","",f"结局 {p['value']}（{unit}），方法 {r['method']}，状态 {r['status']}。",
        f"读入 {q['input_n']} 条，纳入 {q['analysis_n']} 条，排除 {len(q['excluded'])} 条。",str(p.get("basis","请核对字段字典及研究设计。"))]
    if r.get("reason"):lines.append(r["reason"])
    def interval(c):
        return "不可估" if c is None else f"[{fmt(c[0])}, {fmt(c[1])}]"
    lines.append(f"来源 {q['source']}，主键 {q['identity']}，查询记录见 JSON 的 provenance。")
    if q["flow"]:
        for k,f in q["flow"].items():
            lines.append(f"- {k}  读入 {f['input_n']}，排除 {f['excluded_n']}（{f['exclusion_rate']:.2%}），纳入 {f['analysis_n']}。")
        if q["unassigned_n"]:lines.append(f"分组字段缺失 {q['unassigned_n']} 条。")
    for k,b in [("总体",r.get("overall")),*r.get("groups",{}).items()]:
        if b:lines.append(f"- {k}  n={b['n']}，均值 {fmt(b['mean'])}，{100*r['confidence']:g}% 均值 t 区间 {interval(b['mean_ci'])}，样本标准差 {fmt(b['sd'])}，中位数 {fmt(b['median'])}，Q1 至 Q3 为 {fmt(b['q1'])} 至 {fmt(b['q3'])}。")
    if "omnibus" in r:
        o=r["omnibus"]
        lines.append(f"\n总体检验 {o.get('test','')}，统计量 {fmt(o.get('statistic'))}，df={o.get('df')}，p={prob(o['p'])}。"+o.get("reason",""))
        if o["p"] is not None:
            lines.append(("总体检验提示至少一组不同，具体组别须看校正比较。" if o["p"]<alpha(r["confidence"]) else "总体差异证据不足。")+
                         " 组间比较方法为 "+r["pair_method"]+"。")
        for name in ("descriptive_eta_squared","eta_squared","epsilon_squared"):
            if name in o:lines.append(name+" = "+fmt(o[name])+("，重采样区间 "+interval(o[name+"_ci"]) if name+"_ci" in o else "")+"。")
        lines.append("按中位数计算的 Levene 检验 p="+fmt(r["levene_median_p"])+"。")
        lines.append(f"预设 {r['family_size']} 个对比。缺组或不可估比较保留在 Holm 校正族中。")
        if r["method"]=="rank":lines.append("秩二列相关正值表示左组倾向更高。区间用组内重采样 999 次的百分位法估计。秩差不能直接解释成中位数差。")
    lines.append(f"\n以下区间置信水平为 {100*r['confidence']:g}%，默认逐项计算。")
    for a in r.get("comparisons",[])+([r["paired"]] if "paired" in r else []):
        title=f"{a['a']} 对 {a['b']}" if "a" in a else f"{p['value']} 减 {p['x']}"
        if a["p"] is None:
            lines.append(title+" 无法估计。"+a["reason"]);continue
        rank=r["method"]=="rank"
        label="秩二列相关" if rank else "均值差"
        decision=a.get("p_holm",a["p"])<alpha(r["confidence"])
        text=f"- {title}，{label} {fmt(a['effect'])} {'' if rank else unit}，区间 {interval(a['ci'])}，双侧 p={prob(a['p'])}"
        if "p_holm" in a:text+=f"，Holm 校正 p={prob(a['p_holm'])}"
        text+=", 统计量 "+fmt(a["statistic"])
        if "df" in a:text+="，df="+fmt(a["df"])
        if "hedges_g_approx" in a:text+="，近似 Hedges g="+fmt(a["hedges_g_approx"])
        if "dz" in a:text+="，配对 dz="+fmt(a["dz"])
        for name in ("hedges_g_approx","dz"):
            if name+"_ci" in a:text+="，该标准化量的重采样区间 "+interval(a[name+"_ci"])
        text+="。有统计差异证据。" if decision else "。证据不足，不能认定等效。"
        if "tukey_p" in a:text+="另列等方差假设下 Tukey 同时区间 "+interval(a["tukey_simultaneous_ci"])+"，Tukey p="+prob(a["tukey_p"])+"。"
        if "leave_one_out_range" in a:text+="逐一去掉一个观测单位后的均值差范围 "+interval(a["leave_one_out_range"])+"。"
        if p.get("threshold") is not None and not rank:
            lo,hi=a["ci"];d=p["threshold"]
            if not d>0:raise ValueError("threshold must be positive")
            text+=f"对照实际意义阈值 ±{d}，逐项区间"+("整体越过阈值。" if lo>d or hi< -d else "完全位于阈值内。" if lo> -d and hi<d else "与阈值交叠，实际意义未定。")
        lines.append(text)
    if "coefficients" in r:
        lines.append(f"模型 F={fmt(r['model_f'])}，自由度 {r['model_df']}，p={prob(r['model_p'])}，Koenker 异方差诊断 p={prob(r['koenker_bp_p'])}。")
        lines.append(f"\n回归 R²={fmt(r['r2'])}，调整 R²={fmt(r['adjusted_r2'])}，残差自由度 {r['df']}。控制其他列后，每单位变化的条件关联如下。")
        for b in r["coefficients"]:
            line=f"- {b['term']} 系数 {fmt(b['estimate'])}，区间 {interval(b['ci'])}，p={prob(b['p'])}，HC3 区间 {interval(b.get('hc3_ci'))}，HC3 p={prob(b.get('hc3_p'))}。"
            if "vif" in b:
                u=r["units"].get(b["term"],"待核")
                line+=f"单位为 {unit} 每 {u}，标准化系数 {fmt(b['standardized_beta'])}，VIF={fmt(b['vif'])}，常规斜率族 Holm p={prob(b['p_holm'])}。"
                if "leave_one_out_range" in b:line+=f"逐一删行后系数范围 {interval(b['leave_one_out_range'])}，最大变化对应记录 {b['max_shift_record']}。"
            lines.append(line)
        if "loo_rmse" in r:lines.append(f"样本内 RMSE={fmt(r['rmse'])}，逐一留出 RMSE={fmt(r['loo_rmse'])}。重复配方或相关观测下，逐行留出不能代表对新批次的泛化。")
    for a in r.get("correlations",[]):
        lines.append(f"- {a['x']} Pearson r={fmt(a.get('r'))}，区间 {interval(a.get('ci'))}，Holm p={fmt(a.get('p_holm'))}，Spearman ρ={fmt(a.get('spearman'))}。")
    if "overall" in r:
        diag=r.get("groups",{"残差" if "residuals" in r else "配对差" if "differences" in r.get("paired",{}) else "总体":r.get("residual_summary",r.get("paired",{}).get("differences",r["overall"]))})
        lines.append("Shapiro–Wilk 诊断 "+"，".join(str(k)+" p="+fmt(b["shapiro_p"]) for k,b in diag.items())+"。")
        lines.append(f"围栏口径 {r['outlier_basis']}，围栏外观测 {len(r['outlier_records'])} 条，保留在主分析中。排除原因可重叠，按字段计为 {dict(q['issues'])}。")
    if "threshold" not in p:lines.append("未指定实际意义阈值，请结合领域背景判断量级。")
    lines+=["","## 解读边界",*r["warnings"],"区间描述参数估计的不确定性。独立性需由设计保证，统计显著不保证实际意义，关联不能证明因果。逐项区间可能与多重校正结论不同。"]
    return "\n\n".join(lines)+"\n"

if __name__=="__main__":
    if sys.argv[1]=="--schema":
        print(encode(schema(sys.argv[2])))
    else:
        path,plan,dest=map(Path,sys.argv[1:])
        if dest.exists() or dest.with_suffix(".md").exists():raise FileExistsError("use fresh output")
        r=run(path,read(plan))
        r["plan_sha256"]=sha(plan)
        text=report(r)
        dest.write_text(encode(r),encoding="utf8")
        dest.with_suffix(".md").write_text(text,encoding="utf8")
