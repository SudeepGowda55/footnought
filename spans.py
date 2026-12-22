"""python spans.py <label> [trace prefix]: the saved spans as a readable list."""
import json, sys
rows = [json.loads(l) for l in open(f"runs/{sys.argv[1]}.spans.jsonl")]
for s in sorted(rows, key=lambda s: s["start_timestamp"]):
    if len(sys.argv) > 2 and not s["trace_id"].startswith(sys.argv[2]):
        continue
    a = {k: v.get("value") for k, v in s["attributes"].items()}
    if not str(a.get("sentry.op", "")).startswith("gen_ai"):
        continue
    ms = round((s["end_timestamp"] - s["start_timestamp"]) * 1000)
    io = [str(a.get(k) or "")[:300] for k in ("gen_ai.tool.call.arguments", "gen_ai.tool.call.result", "error.message", "grade.result")]
    out = "" if "tool" in s["name"] else str(a.get("gen_ai.output.messages") or "")[:700]
    print(s["trace_id"][:8], s["name"][:45], s["status"], f"{ms}ms", a.get("gen_ai.usage.input_tokens"), a.get("gen_ai.usage.output_tokens"), *[x for x in io if x], out, "\n")
