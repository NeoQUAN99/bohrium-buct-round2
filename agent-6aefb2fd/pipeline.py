"""Orchestrate independent stages and leave a readable checkpoint after each stage."""
import argparse
import json
from pathlib import Path

from table import sha


def run(source, plan, output):
    if set(plan["stages"]) - {"statistics", "plot"} or not plan["stages"]:
        raise ValueError("Expected statistics and/or plot stages")
    output.mkdir(parents=True, exist_ok=False)
    report = dict(source=source.name, input_sha256=sha(source), status="running", stages={})
    staging = output/"run-log.tmp"
    def checkpoint():
        staging.write_text(json.dumps(report,ensure_ascii=False,allow_nan=False,indent=2),encoding="utf-8")
        staging.replace(output/"run-log.json")
    checkpoint()
    for name, spec in plan["stages"].items():
        config = {**plan.get("data",{}),**spec}
        try:
            if name=="statistics":
                from analyze import run as analyze
                result = analyze(source,config)
                path=output/"analysis.json"
                path.write_text(json.dumps(result,ensure_ascii=False,allow_nan=False,indent=2),encoding="utf-8")
                q=result["provenance"]
                report["stages"][name]=dict(status=result["status"],input_n=q["input_n"],
                                            analysis_n=q["analysis_n"],output=path.name)
            else:
                from plot_data import run as plot
                result=plot(source,config,output/"plot")
                report["stages"][name]=dict(status="ok",input_n=result["input_n"],analysis_n=result["analysis_n"],
                                            output="plot/figure-evidence.json")
        except Exception as error:
            report["stages"][name]=dict(status="failed",error_type=type(error).__name__,message=str(error))
        checkpoint()
    stages=list(report["stages"].values())
    report["status"]=("ok" if all(s["status"]=="ok" for s in stages) else
                      "failed" if all(s["status"]=="failed" for s in stages) else "partial")
    report["cohort_note"]="Compare stage eligibility by source record and field; equal sample sizes do not prove identical cohorts."
    checkpoint()
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    for key in ["source","plan","output"]: parser.add_argument(key,type=Path)
    args=parser.parse_args()
    report=run(args.source,json.loads(args.plan.read_text(encoding="utf-8")),args.output)
    raise SystemExit({"ok":0,"partial":2,"failed":1}[report["status"]])
