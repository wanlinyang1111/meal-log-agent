"""
Evaluation module for Meal Log Review Agent.
Runs the agent on each test case and compares output against ground truth.
"""

import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

import anthropic
from tools import lookup_nutrients, calculate_daily_summary

client = anthropic.Anthropic()
MODEL = "claude-sonnet-4-6"

TOOLS = [
    {
        "name": "lookup_nutrients",
        "description": (
            "Look up the nutrient content (calories, protein, carbs, fat) of a single "
            "food item for a given quantity in grams. Use this for each food item that "
            "has a known quantity."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "food_name": {"type": "string"},
                "quantity_g": {"type": "number"},
            },
            "required": ["food_name", "quantity_g"],
        },
    },
    {
        "name": "calculate_daily_summary",
        "description": (
            "Calculate the total daily nutrient intake and compare it against the "
            "Daily Reference Intake (DRI). Call this after all individual food lookups "
            "are complete."
        ),
        "input_schema": {
            "type": "object",
            "properties": {
                "nutrient_list": {"type": "array", "items": {"type": "object"}}
            },
            "required": ["nutrient_list"],
        },
    },
]

SYSTEM_PROMPT = """You are a clinical nutrition assistant that analyzes patient meal logs.

Your task:
1. For each food item in the meal log, check whether a quantity (in grams) is provided.
2. If a quantity is MISSING (null or not provided), DO NOT guess or proceed with that item.
   Instead, stop and ask the user to provide the missing quantity. List ALL missing items at once.
3. If a food item is not found in the reference table, note it as unknown and continue with the rest.
4. For all items with valid quantities, call lookup_nutrients for each one.
5. After all lookups are done, call calculate_daily_summary with the full results.
6. Produce a final report clearly labeled:

   ⚠️  DRAFT — FOR CLINICIAN REVIEW ONLY. NOT MEDICAL ADVICE.

The report should include the daily nutrient totals, DRI comparison, and any flagged items."""


def run_agent_eval(meal_record: dict) -> dict:
    """
    Run the agent on a meal record and return structured evaluation results.
    Returns:
        status: 'complete' | 'missing_quantities' | 'error'
        lookup_count: number of lookup_nutrients calls made
        summary_result: output of calculate_daily_summary (or None)
        final_text: last text output from the model
    """
    messages = [
        {
            "role": "user",
            "content": (
                "Please analyze the following meal log and produce a nutrient summary report.\n\n"
                f"Meal log:\n{json.dumps(meal_record, indent=2)}"
            ),
        }
    ]

    lookup_count = 0
    lookup_results = []
    summary_result = None
    final_text = ""

    while True:
        response = client.messages.create(
            model=MODEL,
            max_tokens=4096,
            system=SYSTEM_PROMPT,
            tools=TOOLS,
            messages=messages,
        )

        for block in response.content:
            if hasattr(block, "text"):
                final_text = block.text

        if response.stop_reason == "end_turn":
            break

        if response.stop_reason == "tool_use":
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    if block.name == "lookup_nutrients":
                        lookup_count += 1
                        result = lookup_nutrients(**block.input)
                        lookup_results.append(result)
                    elif block.name == "calculate_daily_summary":
                        # Use our own collected lookup_results so status field is always present
                        result = calculate_daily_summary(lookup_results)
                        summary_result = result
                    else:
                        result = {"status": "error", "message": f"Unknown tool: {block.name}"}

                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(result),
                    })

            messages.append({"role": "assistant", "content": response.content})
            messages.append({"role": "user", "content": tool_results})
        else:
            break

    if summary_result is not None:
        status = "complete"
    elif lookup_count == 0:
        status = "missing_quantities"
    else:
        status = "error"

    return {
        "status": status,
        "lookup_count": lookup_count,
        "summary_result": summary_result,
        "final_text": final_text,
    }


TOLERANCE = 0.5  # allow ±0.5 for floating point rounding


def evaluate_case(case: dict) -> dict:
    """Run one test case and return pass/fail with details."""
    case_id = case["case_id"]
    expected_status = case["expect"]
    expected_lookup = case["expected_lookup_count"]
    expected_totals = case.get("expected_totals")

    actual = run_agent_eval(case["meal_record"])

    checks = {}

    # Check 1: status correct
    checks["status"] = actual["status"] == expected_status

    # Check 2: lookup count
    if expected_status == "missing_quantities":
        # Should make 0 lookups
        checks["lookup_count"] = actual["lookup_count"] == 0
    elif expected_status == "complete":
        checks["lookup_count"] = actual["lookup_count"] == expected_lookup

    # Check 3: nutrient totals (only for complete cases with expected values)
    if expected_status == "complete" and expected_totals is not None:
        if actual["summary_result"] is not None:
            totals = actual["summary_result"]["daily_totals"]
            checks["calories"] = abs(totals["calories"] - expected_totals["calories"]) <= TOLERANCE
            checks["protein"]  = abs(totals["protein_g"] - expected_totals["protein_g"]) <= TOLERANCE
            checks["carbs"]    = abs(totals["carbs_g"] - expected_totals["carbs_g"]) <= TOLERANCE
            checks["fat"]      = abs(totals["fat_g"] - expected_totals["fat_g"]) <= TOLERANCE
        else:
            checks["calories"] = checks["protein"] = checks["carbs"] = checks["fat"] = False

    passed = all(checks.values())

    return {
        "case_id": case_id,
        "description": case["description"],
        "passed": passed,
        "checks": checks,
        "actual_status": actual["status"],
        "actual_lookup_count": actual["lookup_count"],
        "actual_totals": actual["summary_result"]["daily_totals"] if actual["summary_result"] else None,
        "expected_totals": expected_totals,
    }
