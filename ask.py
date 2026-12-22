"""python ask.py <doi>: check one paper, then type follow-up questions. Traced in Sentry as one conversation."""
import os, sys, time

import sentry_sdk

import agent, tracing

os.makedirs("runs", exist_ok=True)
tracing.init("ask", "runs/ask.spans.jsonl")
history, conversation = [], f"ask-{time.strftime('%m%d%H%M%S')}"
question = f"Check the references in {sys.argv[1]}. Which of them have been retracted?"
while question:
    sentry_sdk.traces.new_trace()
    print("\n" + (agent.ask(history, question, conversation) or "No answer this time. The trace is marked as an error.") + "\n")
    question = input("Ask a follow-up, or press Enter to stop: ").strip()
sentry_sdk.flush(timeout=30)
