# footnought

Give it the DOI of a published paper. It reads the reference list and tells you which of the cited works have been retracted, then answers follow-ups such as "which of those were already retracted when this paper was published?"

Built for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02). Every run is traced in Sentry: the agent, each model call, each tool call, token usage and a grade.

- Model: `gpt-oss-20b` (open weights), on Groq's free tier or Amazon Bedrock
- Harness: `agent.py`, one plain Python loop. The only dependency is `sentry-sdk`.
- Data: the public Crossref API, which carries the Retraction Watch records. No key needed.

## Run it

```sh
python3 -m venv .venv && .venv/bin/pip install sentry-sdk==3.1.0
export SENTRY_DSN=...                      # leave unset to only save spans to runs/
export GROQ_API_KEY=...                    # and/or AWS_BEARER_TOKEN_BEDROCK
.venv/bin/python run.py 4-final 1          # one paper, two questions
./all.sh                                   # every batch, then the table below (about 2 hours)
```

`all.sh` loads the author's keys through `env.sh`; change that file to match your own. `HOST=groq` or `HOST=aws.bedrock` pins one host. With neither, Groq goes first and Bedrock takes over when Groq's daily cap is reached.

Every span is also written to `runs/<batch>.spans.jsonl`. `spans.py` prints a trace from that file and `report.py` builds the table.

## How the answers are graded

`seed.py` picked 32 real papers and worked out the right answers from Crossref with no model involved. The batches use the first 16. A turn is **right** only if it names exactly the retracted works among the references that have a DOI. References without a DOI are not graded, so a match the agent finds for one of those would count as wrong.

## The batches

| Batch | What changed |
|---|---|
| `1-before` | The agent as first written: the model's reasoning is not sent back between tool calls. |
| `2-wrong-fix` | Reasoning sent back in the `reasoning` field. Groq reads it. Bedrock's OpenAI-style endpoint answers 200 and ignores it. |
| `3-reasoning-kept` | Reasoning sent back through Bedrock's Converse API, which does read it. |
| `4-final` | Lookups return retraction notices themselves, so the model never copies a DOI list. The step cap goes from 14 to 40. A turn with no answer is marked as an error. |

## Results

@@TABLE@@

## Known limits

@@LIMITS@@
