# What stays the same between versions

Other programs talk to Hikma: scripts, Home Assistant, the MCP server, a phone app somebody wrote. This page says what
they can count on. [openapi.json](openapi.json) is the promise in a form that programs read, and
`tests/test_accepts.py` holds Hikma to it: a route, a field or a parameter that goes, or that changes its kind, fails the build.

## The API only grows

Within the versions that start with the same number:

- a route keeps its address, its role and what it does;
- a field of an answer keeps its name and its kind. New fields may appear at any time: ignore what you do not know;
- a field of a request that may be left out today may be left out tomorrow. New ones are never required;
- `code` in a refusal stays as it is. `error` and `hint` are sentences for people, and their wording may change;
- the names of settings in `config.toml` and the commands of `hikma` follow the same rules.

Before 1.0 the same holds from one version to the next, except for what the [changelog](../CHANGELOG.md) names under *Changed*.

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

What the pages of the dashboard hold, the files under `~/.local/share/hikma` (they are converted when a new version
starts; [the user guide](user-guide.md) says how to go back), and the wording of any text.

## For people who change Hikma

1. Say what the route takes in `src/hikma/accepts.py`, and give it an answer in `demo.py`.
2. `python3 scripts/make-api-docs.py && python3 scripts/openapi.py` writes both documents. New fields are added to
   openapi.json by themselves; a field that is gone stops the script and names it.
