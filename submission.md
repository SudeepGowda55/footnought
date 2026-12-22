---
title: "My agent forgot its plan between tool calls. The fix returned HTTP 200 and did nothing."
published: false
tags: devchallenge, sentrychallenge
---

*This is a submission for the [Sentry Agent Tracing Challenge](https://dev.to/challenges/sentry-2026-12-02)*

## What I Built

**footnought** reads the reference list of a published paper and tells you which of the cited works have been retracted. You give it a DOI, then you can ask a follow-up such as "which of those were already retracted when this paper was published?"

It is for authors checking a manuscript, reviewers and editors. Crossref now carries the Retraction Watch data, so the facts are public, but they sit one DOI at a time.

- Model: `gpt-oss-20b`, open weights. Groq's free tier or Amazon Bedrock.
- Harness: one small Python loop, no framework.
- Tools: `get_paper`, `list_references`, `find_doi`, `check_status`, all on the public Crossref API.

I ran it on 16 real papers, two questions each. A script with no model in it worked out the right answers first, so every trace carries a grade.

## Demo

[GAP: demo video or working link]

## Code

[GAP: repository link, if it is made public]

## How I Traced My Agent with Sentry

@@SETUP@@

## What the Traces Showed

@@SHOWED@@

## Traces and Screenshots

@@SHOTS@@

## Bonus

@@BONUS@@
