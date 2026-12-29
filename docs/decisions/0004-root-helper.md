# 4. A small helper for what only root may do

Date: 2026-12-29 (written down for 1.0; in force since 0.1). Status: accepted.

## The question

Installing a model for the chat server, installing updates and restarting need root. Who does them?

## What was decided

The dashboard runs as the user. One script, `hikma-root`, owned by root, may be called through `sudo` without a password. It
knows twelve commands, checks every argument itself, and calls no shell. Installing it is optional.

## What else was looked at

- **The dashboard as root.** One fault in it would be the whole machine.
- **`sudo` rules for `apt`, `mv`, `rm` and the like.** Each takes options that lead to a root shell.
- **polkit alone.** It answers "may this person do this", not "is this path all right". It is used where that is enough:
  starting and stopping the chat server.
- **A service as root behind a socket.** The same checks, plus a program that always runs.

## Why

What has root can be read in one sitting. It trusts nothing that the dashboard says: a file must lie in the staging folder and
belong to the user, a name must fit a pattern, and settings come only from a file that only root can change.

## What it costs

Two versions to keep together: the dashboard says when the helper is older than it needs, and the old one goes on with what it
knows. The staging folder must be named the same in both settings; `hikma doctor` finds it when it is not.

## What would change this

A command that cannot be described as "this one thing with these checked arguments". Then the answer is to leave it out.
