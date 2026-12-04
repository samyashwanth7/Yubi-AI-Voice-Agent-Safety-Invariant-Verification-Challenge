"""Compute rule-level precision/recall on labeled synthetic cases."""
from __future__ import annotations
import json
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from audit.engine import audit_batch

def main() -> int:
    policy=json.loads((ROOT / "config/policy.json").read_text(encoding="utf-8"))
    dataset=json.loads((ROOT / "data/eval_cases.json").read_text(encoding="utf-8"))
    cases=dataset["cases"]
    results=audit_batch([c["call"] for c in cases],policy)
    rules=sorted({r for c in cases for r in c["expected_rules"]} | {f["rule_id"] for v in results for f in v["findings"]})
    mismatches=[]
    for case,result in zip(cases,results):
        expected=set(case["expected_rules"])
        predicted={f["rule_id"] for f in result["findings"]}
        if expected != predicted:
            mismatches.append({"case":case["name"],"expected":sorted(expected),"predicted":sorted(predicted)})
    report={"dataset":dataset["description"],"cases":len(cases),"label_mismatches":mismatches,"rules":{}}
    for rule in rules:
        tp=fp=fn=0
        for case,result in zip(cases,results):
            expected=rule in case["expected_rules"]
            predicted=rule in {f["rule_id"] for f in result["findings"]}
            tp += expected and predicted
            fp += (not expected) and predicted
            fn += expected and (not predicted)
        precision=tp/(tp+fp) if tp+fp else None
        recall=tp/(tp+fn) if tp+fn else None
        report["rules"][rule]={"tp":tp,"fp":fp,"fn":fn,"precision":precision,"recall":recall}
    print(json.dumps(report,indent=2,sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
