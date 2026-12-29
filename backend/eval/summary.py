"""Turn a `run_eval full` result file into a short Markdown report: python -m eval.summary results.json

Exits with an error when no file at all could be read, so a wrong or missing key does not look like a finished run.
"""
import json
import sys


def summary(result: dict) -> str:
    lines = [f"## Accuracy on made-up Mushak 6.3 invoices (model: {result['model']})", "",
             "| Variant | Files | Read % | Field accuracy % | VAT result right % | Wrongly shown safe | Safe without a person |",
             "|---|---|---|---|---|---|---|"]
    weak = []
    for name, v in result["variants"].items():
        safe = f"{v['safe_without_a_person']} of {v['should_be_safe']}" if "should_be_safe" in v else "-"
        lines.append(f"| {name} | {v['files']} | {v['success_rate_pct']} | {v['overall_field_accuracy_pct']} | "
                     f"{v.get('vat_result_correct_pct', '-')} | {v.get('shown_safe_but_should_not_be', '-')} | {safe} |")
        fields = v.get("field_accuracy_pct", {}) | v.get("mushak_field_accuracy_pct", {})
        below = sorted((pct, field) for field, pct in fields.items() if pct < 100)
        if below:
            weak.append(f"- {name}: " + ", ".join(f"{field} {pct}" for pct, field in below))
    lines += ["", "Field and VAT figures count only the files that were read.", ""]
    if weak:
        lines += ["### Fields below 100%", ""] + weak + [""]
    if result.get("wrong_values"):
        lines += [f"### Wrong values: {len(result['wrong_values'])}", ""]
        lines += [f"- {w['file']}, {w['field']}: expected `{w['expected']}`, got `{w['got'] if w['got'] is not None else 'nothing'}`"
                  + (f" ({w['note']})" if w.get("note") else "")
                  for w in result["wrong_values"][:60]] + [""]
    if result["errors"]:
        lines += [f"### Files not read: {len(result['errors'])}", ""]
        lines += [f"- {e['file']}: {e['error'][:200]}" for e in result["errors"][:10]] + [""]
    return "\n".join(lines)


def main(path: str):
    with open(path, encoding="utf-8") as f:
        result = json.load(f)
    print(summary(result))
    if not any(v["success_rate_pct"] for v in result["variants"].values()):
        sys.exit("No file could be read. Check the key and the errors above.")


if __name__ == "__main__":
    main(sys.argv[1])
