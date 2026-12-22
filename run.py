"""python run.py <batch> [n]: one two-turn conversation per paper in papers.json, traced and graded against known answers."""
import json, os, re, sys, time

import sentry_sdk

import agent, tracing

label, n = sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else None
agent.CONFIG.update(agent.BATCHES[label])
os.makedirs("runs", exist_ok=True)
live, lost = tracing.init(label, f"runs/{label}.spans.jsonl")
session = time.strftime("%m%d%H%M")


def named(answer):
    lines = re.findall(r"(?im)^[\s*]*DOIS[\s*]*:(.*)$", answer)
    return {d.strip(".,;`*)( ").lower() for d in re.findall(r"10\.\d{4,9}/[^\s,`*|]+", lines[-1])} if lines else None


def grader(truth):
    def grade(answer):
        got = named(answer)
        missed, extra = sorted(set(truth) - (got or set())), sorted((got or set()) - set(truth))
        result = "no answer" if got is None else "right" if not missed and not extra else "wrong"
        return {"grade.result": result, "grade.missed": json.dumps(missed), "grade.extra": json.dumps(extra)}
    return grade


for number, p in enumerate(json.load(open("papers.json"))[:n], 1):
    history = []
    for turn, question, truth in ((1, f"Check the references in {p['doi']}. Which of them have been retracted?", p["retracted"]),
                                  (2, "Which of those were already retracted when this paper was published?", p["already"])):
        sentry_sdk.traces.new_trace()
        trace_id, seen, error = sentry_sdk.get_traceparent().split("-")[0], {}, None

        def grade(answer, g=grader(truth)):
            seen.update(g(answer), answer=answer)
            return {k: v for k, v in seen.items() if k != "answer"}
        try:
            agent.ask(history, question, f"{label}-paper{number:02d}-{session}", grade)
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
            sentry_sdk.capture_exception(e)
        row = {"doi": p["doi"], "turn": turn, "trace_id": trace_id, "error": error, "live": live, **seen}
        with open(f"runs/{label}.results.jsonl", "a") as f:
            f.write(json.dumps(row) + "\n")
        print(p["doi"], turn, trace_id, error or seen.get("grade.result"), "missed", seen.get("grade.missed"), "extra", seen.get("grade.extra"), flush=True)
        if error:
            break
sentry_sdk.flush(timeout=30)
print("sent to Sentry" if live else "saved locally only", "| lost events:", lost or "none")
