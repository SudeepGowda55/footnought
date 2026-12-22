---
title: "My agent wrote \"we need to break out\" of its loop. Then it made the same call again."
published: false
tags: devchallenge, sentrychallenge
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

## What I Built

**footnought** reads the reference list of a published paper and tells you which of the cited works have been retracted. Give it a DOI, then ask a follow-up such as "which of those were already retracted when this paper was published?"

It is for authors checking a manuscript, reviewers and editors. The facts are public, because Crossref now carries the Retraction Watch data, but you have to look them up one DOI at a time, and many references have no DOI at all.

- **Model:** `gpt-oss-20b`, open weights, served by Amazon Bedrock for every batch below. The agent can also use Groq's free tier.
- **Harness:** one plain Python loop, no framework.
- **Tools:** `get_paper`, `list_references`, `find_doi`, `check_status`, all on the public Crossref API.

I ran it on 16 real papers with two questions each, so 32 turns per batch. A script with no model in it worked out the right answers first, and every trace carries its grade.

## Demo

[DEMO VIDEO OR LINK]

## Code

[REPOSITORY LINK]

## How I Traced My Agent with Sentry

I used the Python SDK (3.1.0) with manual spans, following Sentry's `gen_ai` conventions:

- `invoke_agent footnought` wraps one question. It also holds the batch settings, the number of steps and the grade.
- `chat openai.gpt-oss-20b-1:0` is one model call: messages in and out, reasoning, finish reason, input and output tokens.
- `execute_tool find_doi` and friends are one tool call each, with arguments and result.
- Both questions about a paper share one conversation ID, so they read as one chat in Conversations.
- Each batch is its own Sentry environment, so I can switch between before and after with the environment filter.

[SCREENSHOT 1: Agents dashboard, environment 1-before]

## What the Traces Showed

### How it performed at first

| First version, 32 turns | |
|---|---|
| Right answers | 13 |
| No answer at all | 18 |
| Crashed (Bedrock returned 500 three times) | 1 |
| Median time per turn | 57.7 s |
| Tokens in / out | 1,110,981 / 137,222 |
| Cost at Bedrock's list price | $0.119 |

The 18 silent turns were the worry. The agent returned an empty string and every one of those runs had status `ok`. Nothing looked broken.

### What went wrong

**1. It forgot its own plan after every tool call.**

Take trace `9857e097eb894148ade36926b14b5172`. One reference had no DOI, so the agent searched for it and found nothing useful. Then it ran the same search again. It ran it 12 times in 14 steps.

The reasoning on the chat spans is the interesting part. At step 8 it says:

> The assistant is stuck in a loop calling find_doi repeatedly. We need to break out.

It wrote that, and called `find_doi` with the same text. At step 9 it did check the other DOIs, and found the retracted paper. Then it went back to the same search, five more times, until it ran out of steps. It never told me about the retraction.

[SCREENSHOT 2: trace 9857e097, AI Spans, the column of identical find_doi calls]

[SCREENSHOT 3: the same trace, the chat span whose reasoning says "We need to break out"]

The bug was mine. My loop kept the model's tool calls in the history but threw its reasoning away. So each step saw the search and its result, but not the thought "that did not work, move on". The next step began again from "We need to check each reference". Across the batch, 118 of 255 tool calls repeated a lookup already made in that turn.

**2. The obvious fix returned 200 and did nothing.**

Send the reasoning back, then. On Groq you add a `reasoning` field to the message. Bedrock's OpenAI-style endpoint accepts the same field and answers 200, but it never shows it to the model.

I found this with a small probe before I ran the batches, and then traced it properly. The input token count gives it away:

| Same short history | Reasoning left out | Reasoning sent back |
|---|---|---|
| Groq, `reasoning` field | 405 input tokens | 616 |
| Bedrock, OpenAI-style endpoint | 411 | **411** |
| Bedrock, Converse API | 410 | 629 |

[SCREENSHOT 4: trace 2eecc12061384bd991970a598579a3f9, where the input messages contain the reasoning but the call is still 411 tokens]

I ran this useless fix on five papers to see it in full traces. One right answer out of ten, the same as the first version got on those papers.

**3. It copied DOIs by hand until it broke.** In an early local trial, before these batches, on a paper with 44 references, the agent remembered everything but had to retype the DOIs into `check_status`. It started repeating the list, hit the 2,000 token limit and returned the half-finished list as its answer. The finish reason on the chat span was `length`; the status was still `ok`.

**4. My own fix made it overclaim.** More on that below.

### How I fixed it

**Return the reasoning in a way the host reads.** On Bedrock that meant switching to the Converse API. To be sure the new API was not the real cause, I ran a control: Converse, with the reasoning still left out. It scored 12 of 32 with 104 repeated lookups, no better than the first version. With the reasoning sent back: 27 of 32, and 3 repeats.

**Stop using the model as a wire between two tools.** `list_references` and `find_doi` now return each paper's retraction status themselves. I raised the step limit from 14 to 40, and a turn that ends with no answer is now marked as an error in Sentry.

**Let code do the counting.** After that change the grades looked great: 30 of 32. But I had only graded the retracted DOIs. The tool spans showed that in 3 of the 14 first answers, the agent said "NOT CHECKED: 0" when 14, 20 and 10 references had never been looked up. A shorter run had quietly become a less honest one. Now code reads the tool calls and writes that line itself.

The same paper, before and after: batch 4 said "NOT CHECKED: 0". Batch 5 says "NOT LOOKED UP: 14 of 45 references have no DOI and were not searched for".

The code count also catches a subtler case. In trace `07986ea364d14261a09c611fe53e55a4` the model said two references were unchecked. It had searched twice, but for text that is not in the reference list. All three references without a DOI had been skipped, and the last line says so.

[SCREENSHOT 5: conversations 4-final-paper10-12230026 and 5-code-counts-paper10-12230203, last lines of the first answer]

### Before and after

32 turns per batch, the same 16 papers and questions each time:

| | 1 First version | Control: new API, no reasoning | 3 Reasoning kept | 4 Status in lookups | 5 Code counts |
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

A turn is right only if it names exactly the retracted DOIs. Repeats are tool calls with the same words as an earlier call in the same turn. Cost uses Bedrock's list price of $0.07 in and $0.30 out per million tokens. Time includes the pauses I add to stay within Crossref's limit of one request a second.

Going from 30 to 28 in the last batch is not an improvement, and I would not read much into it either way. The same question can go differently from run to run. The big change is the reasoning.

### What is still wrong

- **It can get a date backwards.** In trace `c047f98954394b2fac41525167fb58b1` it says a retraction on 2023-07-31 came after publication on 2023-10-16. Every tool result was right. Code should compare those dates.
- **It skips references without a DOI** on some long lists. It now says so, but it should search for them.
- **Its thinking sometimes leaks into the answer** ("Provide DOIs: none. NOT CHECKED: 0.None of the cited works had been formally retracted..."). Bedrock returned that text as the reply, not as reasoning.
- **Three of the last 32 turns had no gradable answer.** Two answered in plain text without the required `DOIS:` line. One ran out of tokens, and now shows up as an error (`82081c290a594b169b7f04c40adfb4f5`).

## Traces and Screenshots

Everything above comes from these traces in my Sentry project:

| What it shows | Trace or conversation |
|---|---|
| The same search 12 times, and "We need to break out" | trace `9857e097eb894148ade36926b14b5172` |
| The same paper with the reasoning kept: 6 model calls, right answer | trace `348c0c796fff4c9db4dbef39ad7d0f58` |
| Reasoning sent to Bedrock's OpenAI-style endpoint and ignored, 411 tokens | trace `2eecc12061384bd991970a598579a3f9` |
| The same history on Converse, 629 tokens | trace `69a5a1755ff845a2b278ac9837021088` |
| "NOT CHECKED: 0" with 14 references never searched for | conversation `4-final-paper10-12230026` |
| The same paper with the count written by code | conversation `5-code-counts-paper10-12230203` |
| A turn with no answer, now marked as an error | trace `82081c290a594b169b7f04c40adfb4f5` |

[SCREENSHOT 6: Agents dashboard, environment 5-code-counts, next to the 1-before one]

## Bonus

**Broken tool calls.** `gpt-oss-20b` on Bedrock sometimes leaks a control token into a tool name, such as `check_status<|channel|>commentary`. In the first version that call failed and cost a step. On the Converse API it is worse: Bedrock refuses its own output when you send it back. I now clean the name and record the original on the span.

**Wasted tokens.** In the first version, 592,689 of 1,248,203 tokens (47%) went to model calls whose only result was a lookup already made in that turn. In the last batch it was 4,715 of 509,839 (1%).

**Conversations.** Each paper is a two-question conversation. That showed a cost I would have missed in single traces: when turn 1 ended with no answer, turn 2 usually started searching again. In the first version that happened after 10 of the 12 failed first turns, with up to 14 more tool calls.

Everything here is public data about published papers. Citing a paper that was retracted is not misconduct, and many of these were cited before the retraction.
