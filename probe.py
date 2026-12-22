"""python probe.py: does this host read the reasoning you send back? Same short history with and without it; compare input tokens."""
import json

import sentry_sdk

import agent, tracing

if len(agent.HOSTS) < 2:
    raise SystemExit("The probe compares both hosts: set GROQ_API_KEY and AWS_BEARER_TOKEN_BEDROCK, and leave HOST unset.")
live, lost = tracing.init("0-probe", "runs/0-probe.spans.jsonl")
THOUGHT = "Plan: look up reference 1, then 2, then 3. Reference 1 is done and had no match, so do not look it up again. " * 6
for host, api in ((agent.HOSTS[0], "openai-style"), (agent.HOSTS[-1], "openai-style"), (agent.HOSTS[-1], "converse")):
    agent.HOSTS[:], keep = [host], agent.HOSTS[:]
    for reasoning in ("dropped", "returned"):
        agent.CONFIG.update(agent.BATCHES["1-before"], bedrock_api=api, reasoning=reasoning)
        sentry_sdk.traces.new_trace()
        call = {"id": "c1", "type": "function", "function": {"name": "find_doi", "arguments": '{"text": "Statista 2023"}'}}
        history = [{"role": "user", "content": "Check the references in 10.1007/s12553-024-00885-0. Which of them have been retracted?"},
                   {"role": "assistant", "reasoning": THOUGHT, "tool_calls": [call]}, {"role": "tool", "tool_call_id": "c1", "content": "[]"}]
        with sentry_sdk.start_span(name=f"probe {host['provider']} {api}, reasoning {reasoning}") as span:
            agent.chat(history)
        sentry_sdk.flush(timeout=10)
        tokens = [s["attributes"]["gen_ai.usage.input_tokens"]["value"] for s in map(json.loads, open("runs/0-probe.spans.jsonl")) if s["trace_id"] == span.trace_id and "gen_ai.usage.input_tokens" in s["attributes"]]
        print(f"{host['provider']:12} {api:13} reasoning {reasoning:9} input tokens {tokens[-1]}  trace {span.trace_id}")
    agent.HOSTS[:] = keep
print("sent to Sentry" if live else "saved locally only", "| lost events:", lost or "none")
