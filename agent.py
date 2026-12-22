"""footnought: reads a paper's reference list and says which cited works have been retracted."""
import json, os, re, time, urllib.error, urllib.parse, urllib.request

import sentry_sdk
import sentry_sdk.ai

NAME = "footnought"
SYSTEM = """You check the reference list of a published paper for work that has been retracted.
Use the tools for every fact; do not answer from memory. Cover the whole reference list. References without a DOI can be looked up with find_doi.
Only a retraction counts. Corrections and expressions of concern are not retractions.
Finish every answer with two lines:
DOIS: the DOIs your answer names as retracted, comma separated, or none
NOT CHECKED: how many references you could not check"""
# Same open weights on two hosts. Groq's free tier stops at 100 requests a day, then Bedrock takes over.
HOSTS = [
    {"provider": "groq", "url": "https://api.groq.com/openai/v1", "model": "openai/gpt-oss-20b", "key": "GROQ_API_KEY"},
    {"provider": "aws.bedrock", "url": "https://bedrock-runtime.ap-southeast-2.amazonaws.com/openai/v1", "model": "openai.gpt-oss-20b-1:0", "key": "AWS_BEARER_TOKEN_BEDROCK"},
]
HOSTS = [h for h in HOSTS if os.environ.get(h["key"]) and h["provider"] == os.environ.get("HOST", h["provider"])]
if not HOSTS:
    raise SystemExit("Set GROQ_API_KEY or AWS_BEARER_TOKEN_BEDROCK first. If HOST is set, it must be groq or aws.bedrock and match a key you set.")

# "1-before" is how the agent was first written. From "4-final" on, the code also marks a turn with no answer as an error.
BATCHES = {
    "1-before": {"reasoning": "dropped", "bedrock_api": "openai-style", "max_steps": 14, "inline_notices": False, "code_counts": False},
    "2-wrong-fix": {"reasoning": "returned", "bedrock_api": "openai-style", "max_steps": 14, "inline_notices": False, "code_counts": False},
    "3b-control": {"reasoning": "dropped", "bedrock_api": "converse", "max_steps": 14, "inline_notices": False, "code_counts": False},
    "3-reasoning-kept": {"reasoning": "returned", "bedrock_api": "converse", "max_steps": 14, "inline_notices": False, "code_counts": False},
    "4-final": {"reasoning": "returned", "bedrock_api": "converse", "max_steps": 40, "inline_notices": True, "code_counts": False},
    "5-code-counts": {"reasoning": "returned", "bedrock_api": "converse", "max_steps": 40, "inline_notices": True, "code_counts": True},
}
CONFIG = dict(BATCHES["5-code-counts"])


def fn(name, desc, **props):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": list(props)}}}


DOI = {"type": "string", "description": "a DOI such as 10.1000/xyz123"}
TOOLS = [
    fn("get_paper", "Title, publication date and number of references of a paper.", doi=DOI),
    fn("list_references", "The reference list of a paper.", doi=DOI),
    fn("find_doi", "Look up the DOI of a reference from its text. Returns the closest matches.", text={"type": "string"}),
    fn("check_status", "Retractions, corrections and other notices recorded for a list of DOIs.", dois={"type": "array", "items": DOI}),
]

INLINE = [
    TOOLS[0],
    fn("list_references", "The reference list of a paper, with the retractions, corrections and other notices already looked up for every reference that has a DOI. Those need no further check.", doi=DOI),
    fn("find_doi", "Look up a reference that has no DOI from its text. Returns the closest matches, each with its status already looked up.", text={"type": "string"}),
]


def tools():
    return INLINE if CONFIG["inline_notices"] else TOOLS


# ---- tools (Crossref, which carries the Retraction Watch data) ----

_last = 0.0


def crossref(path):
    global _last
    req = urllib.request.Request("https://api.crossref.org/" + path, headers={"User-Agent": "footnought/0.1"})
    for pause in (4, 12, 30, None):
        time.sleep(max(0, _last + 1.1 - time.time()))  # Crossref allows 1 anonymous request per second
        try:
            return json.load(urllib.request.urlopen(req, timeout=40))["message"]
        except urllib.error.HTTPError as e:
            if e.code not in (429, 503) or pause is None:
                raise
            time.sleep(pause)
        finally:
            _last = time.time()


def q(s):
    return urllib.parse.quote(s, safe="")


def day(d):
    return "-".join(f"{x:02d}" for x in d["date-parts"][0] if x) if d else None


def get_paper(doi):
    m = crossref("works/" + q(doi))
    return {"doi": m["DOI"], "title": (m.get("title") or [""])[0], "published": day(m.get("published")), "references": len(m.get("reference", []))}


def list_references(doi):
    out = []
    for i, r in enumerate(crossref("works/" + q(doi)).get("reference", []), 1):
        text = r.get("unstructured") or " ".join(str(r[k]) for k in ("author", "year", "article-title", "volume-title", "journal-title", "volume", "first-page") if r.get(k))
        out.append({"n": i, "doi": r.get("DOI"), "text": text[:160]})
    if CONFIG["inline_notices"]:
        status = {m["DOI"].lower(): notices(m) for m in by_doi([r["doi"] for r in out if r["doi"]])}
        for r in out:
            if r["doi"]:
                r["status"] = status.get(r["doi"].lower(), "not checked, unknown DOI")
    return out


def notices(m):
    return "; ".join(sorted({f"{u['type']} {day(u['updated'])}" for u in m.get("updated-by", [])})) or "checked, no notices"


def find_doi(text):
    items = crossref(f"works?query.bibliographic={q(text)}&rows=3&select=DOI,title,published,author,updated-by")["items"]
    return [{"doi": m["DOI"], "title": (m.get("title") or [""])[0][:120], "published": day(m.get("published")),
             "author": (m.get("author") or [{}])[0].get("family"), **({"status": notices(m)} if CONFIG["inline_notices"] else {})} for m in items]


def by_doi(dois):
    for i in range(0, len(dois), 20):
        yield from crossref(f"works?filter={','.join('doi:' + q(d) for d in dois[i:i + 20])}&rows=100&select=DOI,title,updated-by")["items"]


def check_status(dois):
    found, updates = [], []
    for m in by_doi(dois):
        found.append(m["DOI"])
        for u in m.get("updated-by", []):
            updates.append({"doi": m["DOI"], "title": (m.get("title") or [""])[0][:120], "type": u["type"], "date": day(u["updated"])})
    return {"checked": len(found), "notices": updates}


FUNCS = {f.__name__: f for f in (get_paper, list_references, find_doi, check_status)}

# ---- traced model and tool calls ----


def outgoing(messages):
    """What the model gets back of its own reasoning: nothing (before), or the reasoning of the current turn (after)."""
    turn = max(i for i, m in enumerate(messages) if m["role"] == "user")
    return [m if CONFIG["reasoning"] != "dropped" and i > turn else {k: v for k, v in m.items() if k != "reasoning"} for i, m in enumerate(messages)]


def parts(m):
    """OpenAI chat message -> the {role, parts} shape Sentry's Conversations view reads."""
    if m["role"] == "tool":
        return {"role": "tool", "parts": [{"type": "tool_call_response", "id": m["tool_call_id"], "content": m["content"]}]}
    p = [{"type": "reasoning", "content": m["reasoning"]}] if m.get("reasoning") else []
    if m.get("content"):
        p.append({"type": "text", "content": m["content"]})
    for c in m.get("tool_calls") or []:
        p.append({"type": "tool_call", "id": c["id"], "name": c["function"]["name"], "arguments": c["function"]["arguments"]})
    return {"role": m["role"], "parts": p}


def post(url, key, body):
    req = urllib.request.Request(url, json.dumps(body).encode(), {
        "Authorization": "Bearer " + os.environ[key], "Content-Type": "application/json", "User-Agent": "footnought/0.1"})
    return json.load(urllib.request.urlopen(req, timeout=120))


def request(host, messages):
    if host["provider"] == "aws.bedrock" and CONFIG["bedrock_api"] == "converse":
        return converse(host, messages)
    return post(host["url"] + "/chat/completions", host["key"], {
        "model": host["model"], "messages": [{"role": "system", "content": SYSTEM}] + messages, "tools": tools(), "max_tokens": 2000, "temperature": 0})


def converse(host, messages):
    """Bedrock's own API, in and out of the OpenAI shape. Its OpenAI-style endpoint accepts reasoning fields and ignores them; this one reads them."""
    out = []
    for m in messages:
        if m["role"] == "tool":
            block = [{"toolResult": {"toolUseId": m["tool_call_id"], "content": [{"text": m["content"]}]}}]
        else:
            block = [{"reasoningContent": {"reasoningText": {"text": m["reasoning"]}}}] if m.get("reasoning") else []
            block += [{"text": m["content"]}] if m.get("content") else []
            block += [{"toolUse": {"toolUseId": c["id"], "name": c["function"]["name"], "input": json.loads(c["function"]["arguments"])}} for c in m.get("tool_calls") or []]
        if not block:  # an empty reply from an earlier turn; Converse rejects empty messages
            continue
        role = "assistant" if m["role"] == "assistant" else "user"
        if out and out[-1]["role"] == role:
            out[-1]["content"] += block
        else:
            out.append({"role": role, "content": block})
    r = post(f"{host['url'].removesuffix('/openai/v1')}/model/{host['model']}/converse", host["key"], {
        "system": [{"text": SYSTEM}], "messages": out, "inferenceConfig": {"maxTokens": 2000, "temperature": 0},
        "toolConfig": {"tools": [{"toolSpec": {"name": f["name"], "description": f["description"], "inputSchema": {"json": f["parameters"]}}} for f in (t["function"] for t in tools())]}})
    m, u = {"role": "assistant", "content": "", "reasoning": "", "tool_calls": []}, r["usage"]
    for b in r["output"]["message"]["content"]:
        if "reasoningContent" in b:
            m["reasoning"] += b["reasoningContent"]["reasoningText"]["text"]
        elif "toolUse" in b:
            raw = b["toolUse"]["name"]
            name = raw.split("<|")[0]  # gpt-oss sometimes leaks "<|channel|>commentary" here, and Converse rejects its own output next turn
            if name != raw:
                sentry_sdk.get_current_span().set_attribute("agent.leaked_tool_name", raw)
            m["tool_calls"].append({"id": b["toolUse"]["toolUseId"], "type": "function", "function": {"name": name, "arguments": json.dumps(b["toolUse"]["input"])}})
        else:
            m["content"] += b["text"]
    finish = {"tool_use": "tool_calls", "end_turn": "stop", "max_tokens": "length"}.get(r["stopReason"], r["stopReason"])
    return {"id": None, "model": host["model"], "choices": [{"message": m, "finish_reason": finish}],
            "usage": {"prompt_tokens": u["inputTokens"], "completion_tokens": u["outputTokens"], "total_tokens": u["totalTokens"]}}


def chat(messages):
    """One model reply. Waits out short rate limits; at a daily cap it moves to the next host, or stops if there is none."""
    messages, failures = outgoing(messages), 0
    while True:
        host = HOSTS[0]
        with sentry_sdk.start_span(name=f"chat {host['model']}", attributes={
            "sentry.op": "gen_ai.chat", "gen_ai.operation.name": "chat", "gen_ai.provider.name": host["provider"],
            "gen_ai.request.model": host["model"], "gen_ai.agent.name": NAME, "gen_ai.request.temperature": 0.0, "gen_ai.request.max_tokens": 2000,
            "gen_ai.system_instructions": SYSTEM, "gen_ai.tool.definitions": json.dumps([t["function"] for t in tools()]),
            "gen_ai.input.messages": json.dumps([parts(m) for m in messages]),
        }) as span:
            try:
                r = request(host, messages)
            except urllib.error.HTTPError as e:
                span.status = "error"
                span.set_attribute("error.type", str(e.code))
                span.set_attribute("error.message", re.sub(r"org_\w+", "org_[hidden]", e.read().decode())[:500])
                failures += e.code != 429
                if failures > 2 or 400 <= e.code < 500 and e.code not in (413, 429):
                    raise
                too_long = e.code == 413  # prompt over Groq's free per-minute size
                wait = 999 if too_long else float(e.headers.get("retry-after") or 5)
            else:
                m, u = r["choices"][0]["message"], r["usage"]
                m["reasoning"] = m.get("reasoning") or ""
                # Bedrock puts gpt-oss reasoning inside the content; Groq has a field for it.
                found = re.match(r"(?s)\s*<reasoning>(.*?)</reasoning>\s*", m.get("content") or "")
                if found:
                    m["reasoning"], m["content"] = found[1], m["content"][found.end():]
                span.set_attribute("gen_ai.response.model", r["model"])
                if r["id"]:
                    span.set_attribute("gen_ai.response.id", r["id"])
                span.set_attribute("gen_ai.response.finish_reasons", json.dumps([r["choices"][0]["finish_reason"]]))
                if CONFIG["inline_notices"] and r["choices"][0]["finish_reason"] == "length":  # cut off mid-reply: not an answer
                    span.status = "error"
                    span.set_attribute("error.type", "length")
                    m["content"] = ""
                span.set_attribute("gen_ai.output.messages", json.dumps([parts(m)]))
                span.set_attribute("gen_ai.usage.input_tokens", u["prompt_tokens"])
                span.set_attribute("gen_ai.usage.output_tokens", u["completion_tokens"])
                span.set_attribute("gen_ai.usage.total_tokens", u["total_tokens"])
                for key, box, field in (("cache_read.input_tokens", "prompt_tokens_details", "cached_tokens"), ("reasoning.output_tokens", "completion_tokens_details", "reasoning_tokens")):
                    if (u.get(box) or {}).get(field) is not None:
                        span.set_attribute("gen_ai.usage." + key, u[box][field])
                return {k: m[k] for k in ("role", "reasoning", "content", "tool_calls") if m.get(k)}
        if wait > 60 and len(HOSTS) > 1:
            HOSTS.pop(0)  # daily cap: use the next host for the rest of this process
        elif wait > 60:
            raise SystemExit(f"This paper is too long for one request to {host['provider']}. Use the other host (see README)." if too_long else
                             f"{host['provider']} has reached its usage limit and takes the next request in {wait / 60:.0f} minutes. A paper needs several, so wait longer or use the other host (see README).")
        else:
            time.sleep(wait + 1)


def run_tool(call):
    name, raw = call["function"]["name"], call["function"]["arguments"]
    with sentry_sdk.start_span(name=f"execute_tool {name}", attributes={
        "sentry.op": "gen_ai.execute_tool", "gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": name, "gen_ai.tool.type": "function",
        "gen_ai.tool.call.id": call["id"], "gen_ai.agent.name": NAME, "gen_ai.tool.call.arguments": raw,
    }) as span:
        try:
            result = FUNCS[name](**json.loads(raw))
        except Exception as e:  # the model sees the error and can recover
            span.status = "error"
            span.set_attribute("error.type", type(e).__name__)
            result = {"error": f"{type(e).__name__}: {e}"}
        out = json.dumps(result, ensure_ascii=False)
        span.set_attribute("gen_ai.tool.call.result", out)
        return {"role": "tool", "tool_call_id": call["id"], "content": out}


def never_looked_up(history):
    """(references without a DOI that were never searched for, all references), read from the tool calls, not from the model."""
    calls = {c["id"]: c["function"] for m in history for c in m.get("tool_calls") or []}
    done = [(calls[m["tool_call_id"]], m["content"]) for m in history if m["role"] == "tool"]
    words = lambda t: set(re.findall(r"[^\W_]{3,}", t.lower()))
    searched = [words(f["arguments"]) for f, _ in done if f["name"] == "find_doi"]
    # shortcut: a search counts for a reference when they share half its words; pass reference numbers to find_doi if that misjudges
    refs = next((r for f, out in done if f["name"] == "list_references" and isinstance(r := json.loads(out), list)), [])
    missed = [r for r in refs if not r["doi"] and not any(len(words(r["text"]) & s) >= max(1, len(words(r["text"])) / 2) for s in searched)]
    return len(missed), len(refs)


def ask(history, question, conversation, grade=None):
    """One user turn. Appends to history and returns the answer. grade(answer) -> dict of extra span attributes."""
    sentry_sdk.ai.set_conversation_id(conversation)
    history.append({"role": "user", "content": question})
    with sentry_sdk.start_span(name=f"invoke_agent {NAME}", attributes={
        "sentry.op": "gen_ai.invoke_agent", "gen_ai.operation.name": "invoke_agent", "gen_ai.agent.name": NAME,
        "gen_ai.request.model": HOSTS[0]["model"], "gen_ai.input.messages": json.dumps([parts(history[-1])]), **{f"agent.{k}": v for k, v in CONFIG.items()},
    }) as span:
        answer = ""
        for step in range(1, CONFIG["max_steps"] + 1):
            m = chat(history)
            history.append(m)
            if not m.get("tool_calls"):
                answer = m.get("content") or ""
                break
            for call in m["tool_calls"]:
                history.append(run_tool(call))
        span.set_attribute("agent.steps", step)
        if CONFIG["code_counts"] and answer:
            missed, total = never_looked_up(history)
            answer = re.sub(r"(?im)^[\s*]*NOT CHECKED.*$", "", answer).rstrip() + f"\nNOT LOOKED UP: {missed} of {total} references have no DOI and were not searched for"
            span.set_attribute("agent.never_looked_up", missed)
        if CONFIG["inline_notices"] and not answer:
            span.status = "error"
            span.set_attribute("error.type", "no_answer")
        span.set_attribute("gen_ai.output.messages", json.dumps([{"role": "assistant", "parts": [{"type": "text", "content": answer}]}]))
        for k, v in (grade(answer) if grade else {}).items():
            span.set_attribute(k, v)
        return answer
