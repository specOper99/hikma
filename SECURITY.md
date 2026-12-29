# Security policy

Hikma controls a computer: it starts and stops services, downloads and deletes files, installs updates and can
restart the machine. Please report security problems privately.

## Reporting a vulnerability

Use GitHub's **[Report a vulnerability](https://github.com/specOper99/hikma/security/advisories/new)** button on the repository's
Security tab (a private advisory; [how it works](https://docs.github.com/en/code-security/security-advisories/guidance-on-reporting-and-writing-information-about-vulnerabilities/privately-reporting-a-security-vulnerability)). Please don't
open a public issue for security problems. Include what an attacker needs (network position, account) and what
they gain.

| What you can expect | When |
|---|---|
| A first answer from a person | within 7 days |
| Whether we can reproduce it, and how serious we think it is | within 14 days |
| A fixed release, or a date for one | within 30 days for something serious, otherwise with the next release |
| The advisory made public, with your name if you like | with the fix, and at the latest 90 days after your report |

If we need longer than 90 days we ask you first; if we don't answer, publish. There is no bounty: this is a hobby
project. Testing on your own installation is welcome, and `hikma demo` runs the dashboard on made-up data. Please
don't test on machines that are not yours.

## Threat model

**Trusted:** the machine owner, their Tailscale account and devices, and programs running as the owner's user.

**Partly trusted:** people and tokens you give a role, within that role.

**Not trusted:** anything else on the local network or the internet, other Tailscale users (for example people
a node is shared with), other websites the owner visits, and the content of downloaded models, workflows and
prompts.

How Hikma keeps the untrusted out:

| Risk | Protection |
|---|---|
| Someone on the network reaches the dashboard | It listens on 127.0.0.1 only; remote access only via `tailscale serve`, accepted only for the owner's Tailscale login and people listed in `[access] users` |
| Someone with access does more than they should | Every request has a role, checked on the server; secrets are left out of what viewers receive; the activity log records who did what |
| A leaked API token | Tokens have a role and can be revoked at once; only SHA-256 hashes are stored; a wrong token is refused outright, and after ten in a minute its sender has to wait |
| Webhooks used to reach internal systems or leak data | Admin only; link-local addresses, credentials in the address, plain http to the internet, and redirects are refused; addresses are stored privately and shown masked |
| A fault that one person's page could show another | Every answer carries `nosniff`, no framing, no referrer and a content policy; what is not a page may run nothing |
| DNS rebinding from a malicious website | The Host header must be 127.0.0.1, localhost or the machine's Tailscale name |
| Cross-site request forgery | Actions are POST only, need the `X-Hikma` header (which forces a CORS preflight) and same-origin `Origin`/`Sec-Fetch-Site` |
| Script injection in the page | Strict Content Security Policy (only Hikma's own scripts and styles, no plug-ins); text is never inserted as HTML |
| Hikma being used to reach other systems | It asks only Hugging Face and GitHub, over https, also after a redirect; the Hugging Face token goes to no other host |
| Path traversal | Every file path is resolved and checked against its folder before use |
| Privilege escalation | The dashboard runs as the user; root actions go through `hikma-root`, which takes a fixed list of commands, validates every argument, never uses a shell and refuses files in use |
| Malicious downloads | Files are checked against the publisher's SHA-256 before installation; downloads go to a staging folder owned by the user |
| A request hidden inside another request's body (request smuggling) | Each connection carries one request and is then closed, so an unread body is never parsed as a request of its own |

Which role each route asks for is listed in [docs/api.md](docs/api.md). `tests/test_permissions.py` asks every route as
nobody, viewer, operator and admin, from other websites and under other host names, so a new route cannot be left out.

[docs/security.md](docs/security.md) goes through a published checklist (OWASP ASVS 5.0) line by line, with the evidence for
each, what the root helper may do, and the gaps that are known.

Out of scope:

- an attacker who already runs code as the owner's user, or has the owner's Tailscale account or an admin token
- port 1234 (the chat server) and 8188 (ComfyUI) on the machine itself: they are other projects and have no login of their own
- a denial of service by someone with a role, and settings that this page or the guides advise against
- reports from a scanner alone, with no way to use what it found

## Supported versions

| Version | Security fixes |
|---|---|
| the latest 1.x | yes |
| 0.x | no: updating keeps your settings and data ([how](docs/operations.md)) |

Update first, then see whether the problem is still there.
