"""Fail closed on missing/malformed CodeQL output or reported findings.
Used only after a successful pinned CodeQL analysis, not a standalone scanner.
"""
import json
import pathlib
import sys
def count_results(paths):
    if not paths: raise ValueError("missing SARIF output")
    runs=0
    findings=0
    for p in paths:
        if p.stat().st_size>64*1024*1024: raise ValueError("oversized SARIF")
        report=json.loads(p.read_bytes())
        if report.get("version")!="2.1.0" or not isinstance(report.get("runs"),list) or not report["runs"]: raise ValueError("invalid SARIF")
        for run in report["runs"]:
            driver=run.get("tool",{}).get("driver",{})
            if driver.get("name")!="CodeQL" or not isinstance(run.get("results"),list): raise ValueError("not a CodeQL result list")
            if any(i.get("executionSuccessful") is False for i in run.get("invocations",[])): raise ValueError("analysis unsuccessful")
            runs+=1;findings+=len(run["results"])
    return runs,findings
if __name__=="__main__":
    root=pathlib.Path(sys.argv[1])
    runs,findings=count_results(sorted(root.rglob("*.sarif")))
    print(f"CodeQL SARIF runs: {runs}; reported results: {findings}")
    if findings: raise SystemExit("CodeQL findings require independent review; no silent pass.")
