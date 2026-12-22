#!/bin/sh
# Runs every batch and sends it to Sentry. Needs GROQ_API_KEY and/or AWS_BEARER_TOKEN_BEDROCK, and SENTRY_DSN.
# Pinned to Bedrock: the batches are about how Bedrock treats returned reasoning, and Groq's free tier is too small for them.
. ./env.sh
export HOST=aws.bedrock
.venv/bin/python run.py 1-before 16
.venv/bin/python run.py 2-wrong-fix 5
.venv/bin/python run.py 3b-control 16
.venv/bin/python run.py 3-reasoning-kept 16
.venv/bin/python run.py 4-final 16
.venv/bin/python run.py 5-code-counts 16
.venv/bin/python report.py 1-before 2-wrong-fix 3b-control 3-reasoning-kept 4-final 5-code-counts
