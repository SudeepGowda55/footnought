#!/bin/sh
# Runs every batch and sends it to Sentry. Needs GROQ_API_KEY and/or AWS_BEARER_TOKEN_BEDROCK, and SENTRY_DSN.
# HOST=groq or HOST=aws.bedrock pins one host; unset, Groq goes first and Bedrock takes over at its daily cap.
. ./env.sh
.venv/bin/python run.py before 16
.venv/bin/python run.py wrong-fix 5
.venv/bin/python run.py reasoning-kept 16
.venv/bin/python run.py final 16
.venv/bin/python report.py before wrong-fix reasoning-kept final
