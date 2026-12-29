# What stays the same between versions

Other programs talk to Hikma: scripts, Home Assistant, the MCP server, a phone app somebody wrote. This page says what
they and you can count on **from 1.0 on, through every version that starts with 1**.

| What | Where every name is listed | Held by |
|---|---|---|
| API routes, their fields and answers | [openapi.json](openapi.json) | `tests/test_accepts.py` |
| Commands, their options and exit codes | [promises.json](promises.json), [commands.md](commands.md) | `tests/test_promises.py` |
| Settings in `config.toml` | [promises.json](promises.json), [the example](../hikma.example.toml) | `tests/test_promises.py` |
| What a tool's program can print, and what a webhook gets | [promises.json](promises.json), [tools.md](tools.md) | `tests/test_promises.py` |
| The assistant's tools (MCP) | [promises.json](promises.json), [mcp.md](mcp.md) | `tests/test_promises.py` |
| Your data, up to a newer version and back | [operations.md](operations.md) | `scripts/upgrade-test.py`, with each release since 0.6 |

A name that goes, or that changes its kind, fails the build. New names may come at any time.

## The API only grows

- a route keeps its address, its role and what it does;
- a field of an answer keeps its name and its kind. New fields may appear at any time: ignore what you do not know;
- a field of a request that may be left out today may be left out tomorrow. New ones are never required;
- `code` in a refusal stays as it is. `error` and `hint` are sentences for people, and their wording may change.

## Commands

A command, an option and the meaning of an exit code stay. What a command prints is for people and may change: for a script use
`--json` where there is one, or the API. A misspelt option is refused; it is not left out.

## Settings

- A setting keeps its name and its meaning. A default may change when the changelog says so.
- A line that Hikma does not know, or cannot use, never stops the start. It is left out, and `hikma doctor`, the Setup check
  and the log name it, with the nearest name that exists. Only a file that is not TOML at all stops Hikma, before anything is changed.
- A setting that gets a new name works under both for at least two minor versions or six months, whichever is longer. In that
  time `hikma doctor` says what to write, and until when the old name works. When both are there, the new one counts.

## What Hikma refuses

A field or a parameter that a route does not take is refused with `"code": "bad_request"` and a list of the ones it does
take, so a misspelt name is found at once instead of doing something else than was meant. So is a value of the wrong
kind or size. A number may also come as text (`"30"`); true and false may not.

## How something goes

A route that is to go keeps answering for at least two minor versions. In that time each answer carries the header
`Deprecation: @<when it was announced, in seconds since 1970>`
([RFC 9745](https://www.rfc-editor.org/rfc/rfc9745)) and `Link: <the route to use>; rel="successor-version"`, it is
marked `deprecated` in openapi.json, and the changelog names it. Nothing is marked today.

## What is not promised

What the pages of the dashboard hold and how they look, the wording of any text, the format of single files in the data folder
(Hikma reads those of older versions, but other programs should ask the API), and Hikma's Python modules: it is a program, not a library.

## For people who change Hikma

1. Say what the route takes in `src/hikma/accepts.py`, and give it an answer in `demo.py`.
2. `python3 scripts/make-api-docs.py && python3 scripts/openapi.py` writes both documents. New fields are added to
   openapi.json by themselves; a field that is gone stops the script and names it.
3. After adding a command, an option or a setting: `python3 scripts/promises.py`. It stops the same way.
4. To rename a setting, put it in `RENAMED` in `src/hikma/confcheck.py` with the versions, and it works under both names.
