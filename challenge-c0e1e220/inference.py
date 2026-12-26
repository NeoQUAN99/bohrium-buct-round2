"""Two-sided contrasts and full-rank OLS. Raw-scale intervals are marginal."""
import itertools,math
import numpy as np
from scipy import stats as st
from decimal import Decimal

def alpha(level):
    return float(Decimal(1)-Decimal(str(level)))

def variance(x):
    if np.ptp(x)==0:return 0.0
    return np.var(x,ddof=1)

def basic(x,level):
    x=np.asarray(x,float)
    n=len(x)
    q1,med,q3=np.quantile(x,[.25,.5,.75])
    iqr=q3-q1
    mean=x[0] if np.ptp(x)==0 else x.mean()
    sd=np.sqrt(variance(x)) if n>1 else None
    d=dict(n=n,mean=mean,sd=sd,median=med,min=x.min(),max=x.max(),q1=q1,q3=q3,iqr=iqr,
           fences=[q1-1.5*iqr,q3+1.5*iqr],mean_ci=None,shapiro_p=None,skew=None)
    if sd and np.ptp(x)>0:
        d["mean_ci"]=interval(mean,sd/np.sqrt(n),n-1,level)
        if n>=3:
            z=(x-np.min(x))/np.ptp(x)
            d["skew"]=st.skew(z,bias=False)
            if n<=5000:d["shapiro_p"]=st.shapiro(z).pvalue
    return d

def interval(est,se,df,level):
    w=st.t.isf(alpha(level)/2,df)*se
    return [est-w,est+w]

def failed(reason):
    return dict(p=None,ci=None,reason=reason)

def contrast(x,y,level,method):
    nx,ny=len(x),len(y)
    if min(nx,ny)<2:return failed("fewer than two observations")
    if method=="rank":
        if np.ptp(np.r_[x,y])==0:return failed("all tied")
        test=st.mannwhitneyu(x,y,alternative="two-sided",method="auto")
        return dict(statistic=test.statistic,p=test.pvalue,effect=2*test.statistic/(nx*ny)-1,
                    estimand="rank-biserial, positive when A tends higher",ci=None)
    paired=method=="paired"
    diff=x-y if paired else None
    est=diff.mean() if paired else x.mean()-y.mean()
    if paired:
        df=nx-1
        se=np.sqrt(variance(diff)/nx)
    else:
        a,b=variance(x)/nx,variance(y)/ny
        if a+b==0:return dict(failed("zero sampling variance"),effect=est)
        se=np.sqrt(a+b)
        df=1/((a/(a+b))**2/(nx-1)+(b/(a+b))**2/(ny-1))
    if not se:return dict(failed("constant differences"),effect=est,differences=basic(diff,level))
    t=est/se
    res=dict(effect=est,estimand="mean A minus B",se=se,df=df,statistic=t,
             p=2*st.t.sf(abs(t),df),ci=interval(est,se,df,level))
    if paired:
        res.update(dz=est/diff.std(ddof=1),differences=basic(diff,level))
        loo=(diff.sum()-diff)/(nx-1)
    else:
        nu=nx+ny-2
        pooled=np.sqrt(((nx-1)*variance(x)+(ny-1)*variance(y))/nu)
        res.update(cohen_d=est/pooled,hedges_g_approx=(1-3/(4*nu-1))*est/pooled)
        loo=np.r_[(x.sum()-x)/(nx-1)-y.mean(),x.mean()-(y.sum()-y)/(ny-1)]
    res["leave_one_out_range"]=[loo.min(),loo.max()]
    return res

def omnibus(arrays,method):
    k=len(arrays)
    if k<2 or min(map(len,arrays))<2:return failed("need at least two groups of size >=2")
    allx=np.concatenate(arrays)
    if np.ptp(allx)==0:return failed("constant outcome")
    n=np.array(list(map(len,arrays)))
    m=np.array([x.mean() for x in arrays])
    v=np.array([variance(x) for x in arrays])
    eta=np.sum(n*(m-allx.mean())**2)/np.sum((allx-allx.mean())**2)
    if method=="rank":
        h,p=st.kruskal(*arrays)
        return dict(test="Kruskal-Wallis",statistic=h,df=k-1,p=p,
                    epsilon_squared=(h-k+1)/(len(allx)-k))
    if method=="anova":
        if not v.any():return failed("zero within variance")
        f,p=st.f_oneway(*arrays)
        return dict(test="ANOVA",statistic=f,df=[k-1,len(allx)-k],p=p,eta_squared=eta)
    if (v<=0).any():return failed("Welch omnibus undefined for constant group")
    w=n/v
    term=np.sum((1-w/w.sum())**2/(n-1))/(k*k-1)
    df=1/(3*term)
    f=np.sum(w*(m-np.average(m,weights=w))**2)/(k-1)/(1+2*(k-2)*term)
    return dict(test="Welch ANOVA",statistic=f,df=[k-1,df],p=st.f.sf(f,k-1,df),descriptive_eta_squared=eta)

def grouped(groups,p,level):
    method=p["method"]
    labels=list(groups)
    arrays=list(groups.values())
    stats={k:basic(x,level) for k,x in groups.items()}
    lev=None
    if len(groups)>1 and min(map(len,arrays))>=2:
        dev=[abs(x-np.median(x)) for x in arrays]
        if any(np.ptp(x)>0 for x in dev):
            lev=st.levene(*arrays,center="median").pvalue
    planned=p.get("expected_groups",labels)
    if len(planned)!=len(set(planned)) or not all(isinstance(k,str) and k for k in planned):
        raise ValueError("expected_groups must contain unique text labels")
    pairs=p.get("pairs")
    if pairs is None:
        if len(planned)>50:raise ValueError("specify planned pairs for high cardinality groups")
        pairs=list(itertools.combinations(planned,2))
    if not all(isinstance(pair,list) or isinstance(pair,tuple) for pair in pairs) or not all(isinstance(k,str) for pair in pairs for k in pair):
        raise ValueError("use string group labels")
    if len({frozenset(pair) for pair in pairs})!=len(pairs) or any(isinstance(pair,str) or len(pair)!=2 or pair[0]==pair[1] for pair in pairs):
        raise ValueError("invalid/repeated comparisons")
    comps=[]
    for a,b in pairs:
        x,y=groups.get(a,[]),groups.get(b,[])
        comps.append(dict(a=a,b=b,n_a=len(x),n_b=len(y),**contrast(x,y,level,method)))
    holm(comps,level)
    overall=omnibus(arrays,method) if set(planned)==set(labels) else failed("observed groups differ from plan")
    if method=="anova" and overall["p"] is not None and hasattr(st,"tukey_hsd"):
        tukey=st.tukey_hsd(*arrays)
        ci=tukey.confidence_interval(confidence_level=level)
        for c in comps:
            if c["p"] is None:continue
            i,j=labels.index(c["a"]),labels.index(c["b"])
            c.update(tukey_p=tukey.pvalue[i,j],tukey_simultaneous_ci=[ci.low[i,j],ci.high[i,j]])
    return dict(groups=stats,planned_groups=planned,levene_median_p=lev,omnibus=overall,comparisons=comps,
                family_size=len(comps),pair_method="Mann-Whitney" if method=="rank" else "Welch t",
                adjustment="Holm, including planned unavailable comparisons")

def linear(X,y,names,level,records):
    n=len(y)
    Z=np.column_stack((np.ones(n),X))
    k=Z.shape[1]
    df=n-k
    if df<=0 or np.linalg.matrix_rank(Z)<k or np.ptp(y)==0:
        return dict(reason="rank deficiency, constant outcome or insufficient residual df")
    inv=np.linalg.pinv(Z)
    beta=inv@y
    fit=Z@beta
    err=y-fit
    rss=err@err
    tss=np.sum((y-y.mean())**2)
    if rss<=np.finfo(float).eps*tss:return dict(reason="near-perfect fit; no stable error variance",r2=1-rss/tss)
    h=(Z*inv.T).sum(axis=1)
    mse=rss/df
    se=np.sqrt(np.diag(inv@inv.T)*mse)
    robust=None if max(h)>=1-1e-10 else np.linalg.norm(inv*(err/(1-h)),axis=1)
    coefs=[]
    for i,name in enumerate(["(Intercept)",*names]):
        b=beta[i]
        r=dict(term=name,estimate=b,se=se[i],t=b/se[i],p=2*st.t.sf(abs(b/se[i]),df),ci=interval(b,se[i],df,level))
        if robust is not None and robust[i]>0:
            r.update(hc3_se=robust[i],hc3_ci=interval(b,robust[i],df,level),hc3_p=2*st.t.sf(abs(b/robust[i]),df))
        coefs.append(r)
    f=max(0,(tss-rss)/(k-1)/mse)
    cook=[e**2*l/(k*mse*(1-l)**2) if l<1-1e-10 else None for e,l in zip(err,h)]
    aux=err**2
    bp=None
    if np.ptp(aux)>0:
        lm=max(0,n*(1-np.sum((aux-Z@(inv@aux))**2)/np.sum((aux-aux.mean())**2)))
        bp=st.chi2.sf(lm,k-1)
    out=dict(coefficients=coefs,df=df,r2=1-rss/tss,adjusted_r2=1-(rss/tss)*(n-1)/df,
             rmse=np.sqrt(rss/n),residual_sd=np.sqrt(mse),model_f=f,model_df=[k-1,df],model_p=st.f.sf(f,k-1,df),
             residual_summary=basic(err,level),koenker_bp_p=bp,condition_number=np.linalg.cond(Z),
             influential=[i for i,c in zip(records,cook) if c is None or c>4/n],
             residuals=[dict(record=i,fitted=a,residual=b,leverage=l,cook_d=c) for i,a,b,l,c in zip(records,fit,err,h,cook)])
    if k==2:
        out.update(slope=beta[1],intercept=beta[0],slope_ci=coefs[1]["ci"],p=coefs[1]["p"])
    if robust is not None:
        deleted=beta[:,None]-inv*(err/(1-h))
        out["loo_rmse"]=np.sqrt(np.mean((err/(1-h))**2))
        for i,coef in enumerate(coefs):
            coef["leave_one_out_range"]=[deleted[i].min(),deleted[i].max()]
            coef["max_shift_record"]=records[int(np.argmax(abs(deleted[i]-beta[i])))]
    for i,coef in enumerate(coefs[1:]):
        coef["vif"]=np.sum((X[:,i]-X[:,i].mean())**2)*np.sum(inv[i+1]**2)
        coef["standardized_beta"]=beta[i+1]*X[:,i].std()/y.std()
    holm(coefs[1:],level)
    return out


def holm(comps,level):
    floor=0
    for j,r in enumerate(sorted((c for c in comps if c["p"] is not None),key=lambda c:c["p"])):
        floor=min(1,max(floor,(len(comps)-j)*r["p"]))
        r["p_holm"]=floor
        r["reject_holm"]=bool(floor<alpha(level))

def effect_intervals(out,groups,diff,draws,seed):
    """Nonparametric percentile intervals, preserving group sizes or matched pairs."""
    if type(draws)!=int or not 200<=draws<=20000:
        raise ValueError("effect_bootstrap must be 200..20000")
    rng=np.random.default_rng(seed)
    level=out["confidence"]
    def attach(obj,name,samples):
        if name not in obj:return
        n=len(samples)
        obj[name+"_valid_resamples"]=n
        # Never silently discard a resample with undefined effect.
        if n!=draws or not np.ptp(samples):
            obj[name+"_ci"]=None
            out["warnings"].append(name+" 重采样存在退化，未报告该标准化区间。")
        else:
            obj[name+"_ci"]=np.quantile(samples,[alpha(level)/2,1-alpha(level)/2]).tolist()
    out["standardized_intervals"]=dict(method="percentile bootstrap",seed=seed,draws=draws)
    if diff is not None:
        samples=[]
        for _ in range(draws):
            d=rng.choice(diff,len(diff))
            if np.ptp(d)>0:samples.append(d.mean()/d.std(ddof=1))
        attach(out["paired"],"dz",samples)
        return
    eta=[]
    samples=[[] for _ in out["comparisons"]]
    for _ in range(draws):
        moments={}
        for k,v in groups.items():
            z=rng.choice(v,len(v))
            moments[k]=(len(z),z.mean(),np.sum((z-z.mean())**2) if np.ptp(z)>0 else 0.)
        mean=sum(n*m for n,m,_ in moments.values())/sum(n for n,_,_ in moments.values())
        between=sum(n*(m-mean)**2 for n,m,_ in moments.values())
        total=between+sum(ss for _,_,ss in moments.values())
        if total>0:eta.append(between/total)
        for i,c in enumerate(out["comparisons"]):
            if "cohen_d" not in c:continue
            na,a,ssa=moments[c["a"]]
            nb,b,ssb=moments[c["b"]]
            if ssa+ssb>0:samples[i].append((a-b)/np.sqrt((ssa+ssb)/(na+nb-2)))
    for name in ("eta_squared","descriptive_eta_squared"):
        attach(out["omnibus"],name,eta)
    for c,vals in zip(out["comparisons"],samples):
        if "cohen_d" in c:
            attach(c,"cohen_d",vals)
            correction=1-3/(4*(c["n_a"]+c["n_b"]-2)-1)
            attach(c,"hedges_g_approx",np.asarray(vals)*correction)
