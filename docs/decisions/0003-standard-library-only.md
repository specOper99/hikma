# 3. Python's standard library and nothing else

Date: 2026-12-29 (written down for 1.0; in force since 0.1). Status: accepted.

## The question

A web framework, a validation library and a client for each service would save code. Should Hikma use them?

## What was decided

No packages at run time. The server is `http.server` with threads, checking of requests is `accepts.py`, settings are read
with `tomllib`. pytest, ruff and pyright are used to work on Hikma, not to run it.

## Why

- **It keeps working.** A distribution's upgrade changes Python packages; a home server that nobody looks after for a year
  must still start. Installing needs no compiler and no network beyond the one download.
- **It is the part that must work when others do not.** Hikma repairs a machine whose Python environments are the usual thing to break.
- **Less to trust.** The dashboard can stop services and delete files. Every package would share that power.

## What it costs, and what covers it

- `http.server` is not made for the open internet. Hikma listens on 127.0.0.1 only, answers one request on each connection,
  limits size, time and rate, and leaves encryption to Tailscale ([Security](../security.md)).
- More code of our own, such as the checking of requests. It is tested, and types are checked strictly.

## What would change this

A need that is dangerous to write oneself: cryptography beyond hashes, or a public address without Tailscale in front.
