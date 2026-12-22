"""python report.py <batch>[:papers] ...: numbers per batch, from the span copies on disk."""
import json, re, statistics as st, sys
from collections import Counter, defaultdict

PRICE = {"openai/gpt-oss-20b": (0.17, 0.36), "openai.gpt-oss-20b-1:0": (0.07, 0.30)}  # USD per 1M tokens, models.dev, 22 Dec 2026


def words(raw):  # the same lookup with the punctuation or word order changed is still the same lookup
    return " ".join(sorted(set(re.findall(r"[a-z0-9]{3,}", str(raw).lower()))))


table = defaultdict(dict)
for arg in sys.argv[1:]:
    label, _, first = arg.partition(":")  # 1-before:5 = only the first 5 papers
    traces = defaultdict(list)
    for line in open(f"runs/{label}.spans.jsonl"):
        s = json.loads(line)
        s["a"] = {k: v.get("value") for k, v in s["attributes"].items()}
        traces[s["trace_id"]].append(s)
    rows = [json.loads(l) for l in open(f"runs/{label}.results.jsonl")]
    if first:
        keep = list(dict.fromkeys(r["doi"] for r in rows))[:int(first)]
        rows = [r for r in rows if r["doi"] in keep]
    turns = []
    for r in rows:
        ss = sorted(traces[r["trace_id"]], key=lambda s: s["start_timestamp"])
        chats = [s for s in ss if s["a"].get("sentry.op") == "gen_ai.chat"]
        tools = [s for s in ss if s["a"].get("sentry.op") == "gen_ai.execute_tool"]
        root = next(s for s in ss if s["a"].get("sentry.op") == "gen_ai.invoke_agent")
        tok = lambda k: sum(s["a"].get("gen_ai.usage." + k) or 0 for s in chats)
        cost = sum((s["a"].get("gen_ai.usage.input_tokens", 0) * PRICE[s["a"]["gen_ai.request.model"]][0] + s["a"].get("gen_ai.usage.output_tokens", 0) * PRICE[s["a"]["gen_ai.request.model"]][1]) / 1e6 for s in chats)
        seen = Counter((s["a"]["gen_ai.tool.name"], words(s["a"]["gen_ai.tool.call.arguments"])) for s in tools)
        turns.append({"turn": r["turn"], "result": "crash" if r["error"] else r["grade.result"], "calls": sum(s["status"] == "ok" for s in chats), "tools": len(tools),
                      "repeats": sum(seen.values()) - len(seen), "in": tok("input_tokens"), "out": tok("output_tokens"), "cost": cost,
                      "secs": root["end_timestamp"] - root["start_timestamp"], "tool_errors": sum(s["status"] == "error" for s in tools),
                      "leaked": sum("<|" in s["a"]["gen_ai.tool.name"] for s in tools) + sum("agent.leaked_tool_name" in s["a"] for s in chats), "chat_errors": sum(s["status"] == "error" for s in chats)})
    for t, group in (("turn 1", [x for x in turns if x["turn"] == 1]), ("turn 2", [x for x in turns if x["turn"] == 2]), ("all", turns)):
        if not group:
            continue
        col, c = f"{arg} {t}", Counter(x["result"] for x in group)
        table["turns"][col] = len(group)
        for k in ("right", "wrong", "no answer", "crash"):
            table[k][col] = c[k]
        table["model calls, mean"][col] = round(st.mean(x["calls"] for x in group), 1)
        for k in ("tools", "repeats", "tool_errors", "leaked", "chat_errors", "in", "out"):
            table[k][col] = sum(x[k] for x in group)
        table["seconds, median"][col] = round(st.median(x["secs"] for x in group), 1)
        table["seconds, max"][col] = round(max(x["secs"] for x in group), 1)
        table["cost USD"][col] = round(sum(x["cost"] for x in group), 4)
cols = list(table["turns"])
print("| |" + "|".join(cols) + "|\n|---|" + "---|" * len(cols))
for k, v in table.items():
    print(f"|{k}|" + "|".join(str(v.get(c, "")) for c in cols) + "|")
