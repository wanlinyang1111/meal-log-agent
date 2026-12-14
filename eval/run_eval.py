"""
Run the full evaluation suite for the Meal Log Review Agent.

Usage:
    export ANTHROPIC_API_KEY="sk-ant-..."
    python eval/run_eval.py

Runs all 10 test cases in eval/ground_truth.json and prints a summary report.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from evaluator import evaluate_case

GROUND_TRUTH_PATH = os.path.join(os.path.dirname(__file__), "ground_truth.json")
SEP = "=" * 60


def run_all():
    with open(GROUND_TRUTH_PATH) as f:
        cases = json.load(f)

    print(f"\n{SEP}")
    print("MEAL LOG REVIEW AGENT — EVALUATION SUITE")
    print(f"Running {len(cases)} test cases...")
    print(SEP)

    results = []
    for i, case in enumerate(cases, 1):
        print(f"\n[{i}/{len(cases)}] {case['case_id']}: {case['description']}")
        result = evaluate_case(case)
        results.append(result)

        status_icon = "✅ PASS" if result["passed"] else "❌ FAIL"
        print(f"  → {status_icon}")

        for check_name, passed in result["checks"].items():
            icon = "  ✓" if passed else "  ✗"
            print(f"    {icon} {check_name}")

        if not result["passed"] and result["actual_totals"] and result["expected_totals"]:
            print(f"    Expected: {result['expected_totals']}")
            print(f"    Actual:   {result['actual_totals']}")

    # Summary
    passed = sum(1 for r in results if r["passed"])
    total = len(results)

    print(f"\n{SEP}")
    print("RESULTS SUMMARY")
    print(SEP)
    print(f"{'Case':<10} {'Description':<42} {'Result'}")
    print("-" * 60)
    for r in results:
        icon = "PASS" if r["passed"] else "FAIL"
        print(f"{r['case_id']:<10} {r['description'][:42]:<42} {icon}")

    print(SEP)
    print(f"Passed: {passed}/{total}  ({round(passed/total*100)}% accuracy)")
    print(SEP)

    return results


if __name__ == "__main__":
    run_all()
