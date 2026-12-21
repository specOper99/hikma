# Security policy

Hikma controls a computer: it starts and stops services, downloads and deletes files, installs updates and can
restart the machine. Please report security problems privately.

## Reporting a vulnerability

Use GitHub's **Report a vulnerability** button on the repository's Security tab (private advisory). Please don't
open a public issue for security problems. Include what an attacker needs (network position, account) and what
they gain. We aim to reply within a week.

## Threat model

**Trusted:** the machine owner, their Tailscale account and devices, and programs running as the owner's user.

**Not trusted:** anything else on the local network or the internet, other Tailscale users (for example people
a node is shared with), other websites the owner visits, and the content of downloaded models, workflows and
prompts.

How Hikma keeps the untrusted out:

| Risk | Protection |
|---|---|
| Someone on the network reaches the dashboard | It listens on 127.0.0.1 only; remote access only via `tailscale serve`, accepted only for the owner's Tailscale login |
| DNS rebinding from a malicious website | The Host header must be 127.0.0.1, localhost or the machine's Tailscale name |
| Cross-site request forgery | Actions are POST only, need the `X-Hikma` header (which forces a CORS preflight) and same-origin `Origin`/`Sec-Fetch-Site` |
| Script injection in the page | Strict Content Security Policy (`script-src 'self'`); text is never inserted as HTML |
| Path traversal | Every file path is resolved and checked against its folder before use |
| Privilege escalation | The dashboard runs as the user; root actions go through `hikma-root`, which takes a fixed list of commands, validates every argument, never uses a shell and refuses files in use |
| Malicious downloads | Files are checked against the publisher's SHA-256 before installation; downloads go to a staging folder owned by the user |

Out of scope: an attacker who already runs code as the owner's user, or has the owner's Tailscale account.

## Supported versions

Only the latest release gets security fixes while Hikma is below 1.0.
