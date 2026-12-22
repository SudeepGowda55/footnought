"""python site_data.py: writes site/data.js, the recorded runs shown on the web page. Needs the local runs/*.spans.jsonl."""
import json, re, subprocess, sys
from datetime import datetime, timedelta, timezone

BATCHES = ["1-before", "3b-control", "3-reasoning-kept", "4-final", "5-code-counts"]
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
# Author names as they appear in the recorded text. The page shows [author] instead.
NAMES = [
    rf"(?:(?:& )?[A-Z][a-z]+(?: [A-Z][a-z]+)*, (?:[A-Z]\. ?)+,? ?)+",         # Surname, F., Other, G., & Third, H.
    rf"\b[A-Z][a-z]+ [A-Z]{{1,2}}\b(?:, [A-Z][a-z]+ [A-Z]{{1,2}}\b)*(?=\.? (?:(?:19|20)\d\d|\*))",  # Surname FG 2009, or Surname F, Other G. *Title
    rf"\b(?!(?:{MONTHS}|Reference|In)\b)[A-Z][a-z]+(?=\s(?:19|20)\d\d(?:,|\s\(10\.))",  # Surname 2014, or Surname 2006 (10.1016/...
]
masked = set()


def clean(text):
    def hide(m):
        masked.update(w for w in re.findall(r"[A-Z][a-z]+", m[0]))
        return "[author]" + (" " if m[0].endswith(" ") else "")
    for pattern in NAMES:
        text = re.sub(pattern, hide, text)
    return text


def spans(batch, trace):
    out = [json.loads(l) for l in open(f"runs/{batch}.spans.jsonl") if trace in l]
    for s in out:
        s["a"] = {k: v.get("value") for k, v in s["attributes"].items()}
    return sorted((s for s in out if s["trace_id"] == trace), key=lambda s: s["start_timestamp"])


def replay(batch, trace):
    ss = spans(batch, trace)
    root = next(s for s in ss if s["a"].get("sentry.op") == "gen_ai.invoke_agent")
    start, frames, refs = root["start_timestamp"], [], []
    for s in ss:
        a, op = s["a"], s["a"].get("sentry.op")
        if op == "gen_ai.chat":
            said = json.loads(a["gen_ai.output.messages"])[0]["parts"]
            frames.append({"at": round(s["start_timestamp"] - start, 1), "tokens": a["gen_ai.usage.input_tokens"], "tools": [],
                           "said": [{"kind": p["type"], "text": clean(p["content"])} for p in said if p["type"] != "tool_call"]})
        elif op == "gen_ai.execute_tool":
            name, args, got = a["gen_ai.tool.name"], json.loads(a["gen_ai.tool.call.arguments"]), json.loads(a["gen_ai.tool.call.result"])
            if name == "list_references":
                refs = [{"n": r["n"], "doi": r["doi"], "text": r["text"]} for r in got]
                hit, got = [], {"references": len(refs), "without_doi": sum(not r["doi"] for r in refs)}
            elif name == "find_doi":
                hit = [r["n"] for r in refs if not r["doi"] and r["text"].rstrip(".") == args["text"].rstrip(".")]
                got = [{k: m[k] for k in ("doi", "title", "published")} for m in got]
                args = {"text": clean(args["text"])}
            else:
                asked = {d.lower() for d in args["dois"]}
                hit = [r["n"] for r in refs if r["doi"] and r["doi"].lower() in asked]
            frames[-1]["tools"].append({"name": name, "args": args, "result": got, "refs": hit})
    answer = json.loads(root["a"]["gen_ai.output.messages"])[0]["parts"][0]["content"]
    return {"batch": batch, "trace": trace, "status": root["status"], "grade": root["a"]["grade.result"], "answer": clean(answer),
            "question": json.loads(root["a"]["gen_ai.input.messages"])[-1]["parts"][0]["content"],
            "seconds": round(root["end_timestamp"] - start, 1), "frames": frames,
            "refs": [{**r, "text": clean(r["text"])} for r in refs],
            "date": datetime.fromtimestamp(start, timezone(timedelta(hours=5, minutes=30))).strftime("%d %B %Y")}


def table():
    lines = subprocess.run([sys.executable, "report.py", *BATCHES], capture_output=True, text=True, check=True).stdout.splitlines()
    cells = [[c.strip() for c in l.strip("|").split("|")] for l in lines]
    keep = [i for i, c in enumerate(cells[0]) if c.endswith(" all")]
    # report.py leaves the empty first heading out after strip, so line the columns up from the right
    return {row[0]: [float(row[i - len(cells[0])]) for i in keep] for row in cells[2:]}


rows = {b: [json.loads(l) for l in open(f"runs/{b}.results.jsonl")] for b in BATCHES}
papers = {p["doi"]: p for p in json.load(open("papers.json"))}
data = {
    "before": replay("1-before", "9857e097eb894148ade36926b14b5172"),
    "after": replay("3-reasoning-kept", "348c0c796fff4c9db4dbef39ad7d0f58"),
    "batches": BATCHES,
    "table": table(),
    "turns": {b: ["crashed" if r["error"] else r["grade.result"] for r in rows[b]] for b in BATCHES},
    "papers": [{"doi": d, "published": papers[d]["published"], "refs": papers[d]["refs"], "retracted": papers[d]["retracted"], "already": papers[d]["already"],
                "turns": [{"trace": r["trace_id"], "grade": r["grade.result"], "answer": clean(r["answer"])} for r in rows["5-code-counts"] if r["doi"] == d]}
               for d in dict.fromkeys(r["doi"] for r in rows["5-code-counts"])],
}
text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))

finds = [t for f in data["before"]["frames"] for t in f["tools"] if t["name"] == "find_doi"]
assert len(finds) == 12 and all(t["refs"] == [5] for t in finds), "the first run should make the same search 12 times"
assert len(data["before"]["frames"]) == 14 and data["before"]["answer"] == "" and "We need to break out" in data["before"]["frames"][7]["said"][0]["text"]
assert len(data["after"]["frames"]) == 6 and data["after"]["grade"] == "right"
assert [data["table"][k][-1] for k in ("right", "wrong", "no answer")] == [28, 1, 3] and len(data["papers"]) == 16
assert not re.search(r"/Users/|/home/|[\w.+-]+@[\w-]+\.\w|gsk_|sk-[A-Za-z0-9]|ABSK|AKIA|Bearer |https?://\w+@|ingest\.", text), "private value in the page data"
left = [w for w in masked if re.search(rf"\b{w}\b", text)]
assert not left, f"author names left: {left}"
open("site/data.js", "w").write("window.DATA=" + text + ";\n")
print(len(text), "bytes, names removed:", len(masked))
if "-v" in sys.argv:
    print(sorted(masked))
