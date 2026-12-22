# footnought

Give it the DOI of a published paper. It reads the reference list and tells you which of the cited works have been retracted, then answers follow-ups such as "which of those were already retracted when this paper was published?"

Its first version got stuck repeating one search and returned nothing, with status `ok`. Sentry traces showed why.

https://github.com/user-attachments/assets/05ca4a00-ce2f-41c1-b92b-8c7ba378e71b

**[footnought.vercel.app](https://footnought.vercel.app)** replays two recorded runs step by step, before and after the fix, with every answer from the last batch.

Built for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02). Every run is traced in Sentry: the agent, each model call, each tool call, token usage and a grade.

- Model: `gpt-oss-20b` (open weights), on Groq's free tier or Amazon Bedrock
- Harness: `agent.py`, one plain Python loop. The only dependency is `sentry-sdk`.
- Data: the public Crossref API, which carries the Retraction Watch records. No key needed.

## Run it

```sh
python3 -m venv .venv && .venv/bin/pip install sentry-sdk==3.1.0
export SENTRY_DSN=...                      # leave unset to only save spans to runs/
export GROQ_API_KEY=...                    # and/or AWS_BEARER_TOKEN_BEDROCK
.venv/bin/python ask.py 10.1177/14613484211032760   # any DOI, then follow-up questions
.venv/bin/python run.py 5-code-counts 1    # one graded paper, two questions
./all.sh                                   # every batch, then the table below (about 3 hours)
```

`all.sh` loads the author's keys through `env.sh`; change that file to match your own. The batches always use Bedrock. For `ask.py` and `run.py`, `HOST=groq` or `HOST=aws.bedrock` pins one host. With neither, Groq goes first and Bedrock takes over when Groq's daily cap is reached. With only one key, the run stops there and says so.

Every span is also written to `runs/<batch>.spans.jsonl`. `spans.py` prints a trace from that file and `report.py` builds the table.

## How the answers are graded

`seed.py` picked 32 real papers and worked out the right answers from Crossref with no model involved. The batches use the first 16. Nine of those cite at least one retracted work; for the other seven the right answer is "none". A turn is **right** only if it names exactly the retracted works among the references that have a DOI. References without a DOI are not graded, so a match the agent finds for one of those would count as wrong.

## The batches

| Batch (Sentry environment) | What changed |
|---|---|
| `0-probe` | Six single calls that show which host reads the reasoning you send back. |
| `1-before` | The agent as first written: the model's reasoning is not sent back between tool calls. |
| `2-wrong-fix` | Reasoning sent back in the `reasoning` field. Groq reads it. Bedrock's OpenAI-style endpoint answers 200 and ignores it. Five papers only. |
| `3b-control` | Bedrock's Converse API, reasoning still left out. Separates the API switch from the fix. |
| `3-reasoning-kept` | Converse API with the reasoning sent back. |
| `4-final` | Lookups return retraction notices themselves, so the model never copies a DOI list. The step cap goes from 14 to 40. A turn with no answer is marked as an error. |
| `5-code-counts` | Code counts the references that were never searched for, because batch 4 answers sometimes claimed 0. This is what the agent does by default. |

Two transport fixes went into every batch after an early local trial: retries for Crossref's 429 replies and for 5xx replies from the model host. All batches ran on Bedrock, because Groq's free tier allows 100 requests a day.

## Results

32 turns per batch: 16 papers, two questions each. 22 to 23 December 2026.

| | `1-before` | `3b-control` | `3-reasoning-kept` | `4-final` | `5-code-counts` |
|---|---:|---:|---:|---:|---:|
| Right | 13 | 12 | 27 | 30 | 28 |
| Wrong | 0 | 0 | 0 | 0 | 1 |
| No answer | 18 | 19 | 5 | 2 | 3 |
| Crashed | 1 | 1 | 0 | 0 | 0 |
| Model calls per turn | 8.6 | 7.6 | 5.2 | 4.7 | 3.8 |
| Tool calls | 255 | 221 | 136 | 121 | 89 |
| Repeated lookups | 118 | 104 | 3 | 4 | 2 |
| Input tokens | 1,110,981 | 916,894 | 616,697 | 676,973 | 479,843 |
| Output tokens | 137,222 | 124,492 | 37,734 | 28,547 | 29,996 |
| Median seconds | 57.7 | 38.3 | 16.9 | 16.9 | 8.4 |
| Slowest turn, seconds | 119.9 | 98.0 | 94.5 | 151.5 | 107.7 |
| Cost, USD | 0.1189 | 0.1015 | 0.0545 | 0.056 | 0.0426 |

`2-wrong-fix` ran on five papers: 1 right of 10, the same as `1-before` on those five. `runs/*.results.jsonl` has every answer with its trace ID. Author names in those answers are replaced with [author], and covered in the screenshots.

"No answer" means no gradable `DOIS:` line. Repeats are tool calls with the same words as an earlier call in the same turn. Cost uses Bedrock's list price for this model ($0.07 in, $0.30 out per million tokens). Bedrock reported 793,504 input tokens of `1-before` as cached. They are priced in full here; Sentry counts them as free and estimates $0.0634 for that batch. Seconds include the pauses that keep the agent inside Crossref's limit of one request a second.

## Known limits

- The model compares dates itself and got one backwards in the last batch.
- On some long lists it does not search for the references that have no DOI. The answer says how many. That count matches searches to references by shared words, so it can be off for very short references such as "2016".
- The corrected count is added to the answer, not to the history, so a follow-up question does not see it.
- `find_doi` returns Crossref's closest matches, which can be a different paper. The model judges the match.
- Some answers start with the model's own thinking, because Bedrock returned it as reply text.
- With no `HOST` set, a daily cap on Groq moves the run to Bedrock. That path has not been exercised in a batch.
- Groq's free tier allows 100 requests a day and limits tokens per minute, so a Groq-only run can stop partway through a paper.
