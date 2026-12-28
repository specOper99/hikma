# Security: what is checked, and what shows it

[SECURITY.md](../SECURITY.md) says whom Hikma trusts, what it protects against and how to report a problem. This page
goes through the [OWASP Application Security Verification Standard 5.0.0](https://github.com/OWASP/ASVS/tree/v5.0.0)
(CC BY-SA 4.0), levels 1 and 2, line by line. It is the project's own review, done with the code open; nobody from
outside has audited it. `tests/test_security_page.py` holds this page to its word: every requirement stands here once,
and every file and test it names exists.

Of what applies, Hikma meets at level 1: 40 of 41 (97%) and at level 2: 87 of 96 (90%). 116 of the 253 requirements do not apply.

## What there is to protect

| Data | Where | Who may see it |
|---|---|---|
| **Secret**: hashes of API tokens and chat keys, webhook addresses, the phone-alert topic, the Hugging Face token | `~/.local/share/hikma` (folder 0700, files 0600), `~/.cache/huggingface` | admin; the tokens and keys themselves nobody, after the one time they are shown |
| **Private**: pictures and videos, prompts of jobs, logs, command lines, who was here | the outputs folder, the journal, the data folder | pictures: viewer. Logs, processes and visitors: operator |
| **Ordinary**: measurements, model names, settings of the pages | the data folder | viewer |

No secret is in the code or in a release. Conversations of the Chat page stay in the browser they were written in.
Which role may see what is decided on the server (`src/hikma/access.py`), and [api.md](api.md) lists it for each route.

## Whom Hikma talks to

| To | For | How |
|---|---|---|
| `huggingface.co` and its file servers (`*.hf.co`) | search, downloads, newer models | https, the list in `src/hikma/outside.py`; the token goes only to the first host |
| `api.github.com` | the number of the newest release | https, once a day; `update_check = false` turns it off |
| webhook addresses | alerts | where an admin says; never link-local, no redirects, plain http only at home |
| llama.cpp, ComfyUI, Open WebUI, ntfy, the speech server | their work | on this machine, plain http over loopback, no redirects |
| `sudo hikma-root` | the few steps that need root | a fixed list of commands, no shell |

## Limits

| What | Limit |
|---|---|
| A request | 10 KB; 100 KB to 2 MB for the actions that carry lists or a backup; 16 MB for a chat with pictures; 36 MB for a picture; uploads for tools 4 GiB, and never the last 2 GiB of the disk |
| Kinds of files | pictures: PNG, JPEG, WebP, checked by their first bytes. For tools: any kind except programs, and what is inside must fit the ending |
| Wrong tokens or keys | 10 a minute from one address, then a wait of up to a minute; a right one still opens |
| Requests | 120 changes and 3,000 reads a minute from one person, token or device |
| The GPU | one holder at a time (`src/hikma/booking.py`); a model or a job that would not fit in memory is refused |
| Chat keys | tokens per day, set for each key |
| Lists | at most 3,000 lines of the activity log, 10 versions of the presets file |

### What must fit together

| Together | Rule |
|---|---|
| A model, its context length and the free memory | the need is worked out from the model file; what would leave too little is refused, unless an admin insists |
| A model in several files | all of them, of one set, or none |
| A picture model or a draft model with a chat model | each must be a model file that is there, inside the model folder |
| A Create job and its past peak memory | refused when it would not fit now, unless an admin insists |
| A tool's steps | the next step takes a file only in a field that takes files, and starts only after the one before has worked |
| A file and its ending | the same kind |
| A scheduled action and what it takes | the choices of the action (a mode, a service) are checked when it is saved |

## Known gaps

- **API tokens and chat keys do not expire.** They are for programs. System, Access shows when each was last used.
- **Two steps at sign-in** are the business of the account behind your Tailscale login; Hikma cannot see whether it asks for them.
- **The services beside Hikma have no login of their own** on this machine (ports 1234 and 8188).
- **https only** (`hsts`) is off unless you switch it on, because a browser applies it to every port of the machine's name.
- **No virus scanner** looks at uploads or downloads.
- **Logs stay on the machine** they are about.

## The parts Hikma uses

Python's standard library, and in the browser Preact, htm, uPlot, Lucide's icons and four fonts, kept in `src/hikma/static/vendor` with
their licences. A security fix in one of them is taken over within 30 days, within 7 when it can be used against
Hikma; other updates come with the next release. GitHub's Dependabot watches the build actions, CodeQL the code.

## The checklist

*Met*, *Not met*, or *Partly* (counted as not met). What does not apply is listed below the tables with the reason.

### V1 Encoding and sanitization

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 1.2.1 | 1 | Met | Text reaches the page as text nodes; `scripts/check-js.mjs` refuses what turns text into markup |
| 1.2.2 | 1 | Met | Parts of addresses are encoded; `src/hikma/outside.py` allows https only; `test_only_the_hosts_on_the_list` |
| 1.2.3 | 1 | Met | JSON is written by the standard library, and no script is put together from data |
| 1.2.5 | 1 | Met | Commands are lists of arguments, never a shell line; `tests/test_root_helper.py` |
| 1.3.2 | 1 | Met | No `eval`, no `Function`; the page policy would stop them |
| 1.1.1 | 2 | Met | An address is decoded once, in `src/hikma/server.py`; `test_no_path_traversal` |
| 1.1.2 | 2 | Met | Encoding is the last step, by the library that writes the page or the JSON |
| 1.2.9 | 2 | Met | The log search escapes what is not meant as a pattern; `tests/test_properties.py` tries odd text |
| 1.3.3 | 2 | Met | Names are cut and cleaned before they become file names; `tests/test_tools.py` |
| 1.3.4 | 2 | Met | An SVG from the outputs folder is shown as a picture, under a policy that runs nothing; `test_a_page_runs_and_styles_only_what_hikma_serves` |
| 1.3.5 | 2 | Met | Markdown becomes elements that the code names, never markup of its own; `tests/js/text.test.mjs` |
| 1.3.6 | 2 | Met | A list of hosts, also after a redirect; `test_an_address_that_is_not_on_the_list_is_not_asked`, `tests/test_webhooks.py` |
| 1.3.7 | 2 | Met | A chat template is checked and copied by the root helper; it runs in the chat server's own sandbox, not in Hikma; `test_templates_are_text_from_the_staging_folder` |
| 1.3.10 | 2 | Met | No text from outside is used as a format |
| 1.4.1 | 2 | Met | Python and JavaScript only |
| 1.4.2 | 2 | Met | Numbers have limits, and too large, endless or not-a-number ones are refused; `test_what_is_said_about_a_wrong_value` |
| 1.4.3 | 2 | Met | Memory is freed by the language |
| 1.5.2 | 2 | Met | JSON only, checked against the shape of the action; `test_no_value_at_all_breaks_the_check` |

### V2 Validation and business logic

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 2.1.1 | 1 | Met | [openapi.json](openapi.json) and [api.md](api.md), written from the table that does the checking |
| 2.2.1 | 1 | Met | `src/hikma/accepts.py`; `tests/test_accepts.py` sends every action right and wrong requests |
| 2.2.2 | 1 | Met | The checks are on the server; the page only helps |
| 2.3.1 | 1 | Met | A download is checked before it is installed, a tool's step waits for the one before; `tests/test_downloads.py`, `tests/test_tools.py` |
| 2.1.2 | 2 | Met | *What must fit together*, below the limits |
| 2.1.3 | 2 | Met | *Limits*, above |
| 2.2.3 | 2 | Met | A model's files, context length and memory are looked at together; `tests/test_downloads.py`, `tests/test_memory_plan.py` |
| 2.3.2 | 2 | Met | `test_what_takes_the_gpu_is_refused_for_others_and_passes_for_the_holder_or_anyway` |
| 2.3.3 | 2 | Met | A file is replaced whole or not at all; `test_a_thousand_kills_leave_no_damaged_file` |
| 2.3.4 | 2 | Met | `test_only_one_holder_at_a_time_and_the_same_holder_moves_the_end` |
| 2.4.1 | 2 | Met | `test_a_program_that_asks_without_end_has_to_wait_and_the_others_do_not` |

### V3 Web frontend security

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 3.2.1 | 1 | Met | Every answer has `nosniff` and a policy for its kind; `test_a_page_runs_and_styles_only_what_hikma_serves` |
| 3.2.2 | 1 | Met | `scripts/check-js.mjs` allows no `innerHTML` |
| 3.4.1 | 1 | Partly | Sent when `hsts = true`; see *Known gaps*; `test_https_only_is_said_when_the_owner_wants_it` |
| 3.4.2 | 1 | Met | No CORS header is ever sent; `tests/test_permissions.py` asks as another website |
| 3.5.1 | 1 | Met | `Origin` and `Sec-Fetch-Site` are checked; `test_cross_site_posts_are_refused` |
| 3.5.2 | 1 | Met | An action needs the header `X-Hikma`, which forces a preflight; `test_post_needs_the_custom_header` |
| 3.5.3 | 1 | Met | A GET changes nothing; actions are POST |
| 3.4.3 | 2 | Met | `test_a_page_runs_and_styles_only_what_hikma_serves` |
| 3.4.4 | 2 | Met | `test_a_page_runs_and_styles_only_what_hikma_serves` |
| 3.4.5 | 2 | Met | `Referrer-Policy: no-referrer` on every answer (`src/hikma/server.py`) |
| 3.4.6 | 2 | Met | `frame-ancestors 'none'` on every answer |
| 3.5.4 | 2 | Partly | Other services of the machine share its name on other ports; Hikma sets no cookie that they could read |
| 3.7.1 | 2 | Met | What browsers have, and nothing that needs a plug-in |
| 3.7.2 | 2 | Met | No answer redirects |

### V4 API and web service

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 4.1.1 | 1 | Met | Set for each kind of answer in `src/hikma/server.py`; `tests/test_server.py` |
| 4.1.2 | 2 | Met | Hikma itself never redirects; `tailscale serve` offers https only |
| 4.1.3 | 2 | Met | `tailscale serve` sets the headers with the login itself, and Hikma listens on 127.0.0.1 only; `test_strangers_are_refused` |
| 4.2.1 | 2 | Met | One request for each connection; `test_a_request_hidden_in_an_unread_body_is_never_run` |

### V5 File handling

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 5.2.1 | 1 | Met | *Limits*, above; `tests/test_tools.py` |
| 5.2.2 | 1 | Met | `src/hikma/filetype.py`; `test_a_file_is_what_its_bytes_say` |
| 5.3.1 | 1 | Met | Nothing that is served is ever run |
| 5.3.2 | 1 | Met | `test_no_path_traversal`, `test_the_staging_folder_is_not_left_by_two_dots` |
| 5.1.1 | 2 | Met | *Limits*, above |
| 5.4.1 | 2 | Met | An upload gets a folder and a cleaned name of its own; `tests/test_tools.py` |
| 5.4.2 | 2 | Met | `test_a_file_name_cannot_break_its_header` |
| 5.4.3 | 2 | Not met | No virus scanner |

### V6 Authentication

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 6.1.1 | 1 | Met | *Limits*, above |
| 6.3.1 | 1 | Met | `test_who_sends_wrong_tokens_has_to_wait_and_a_right_one_still_opens` |
| 6.3.2 | 1 | Met | There is no account, token or key until the owner makes one |
| 6.1.3 | 2 | Met | This machine itself, a Tailscale login, an API token, a chat key: `src/hikma/access.py`, [SECURITY.md](../SECURITY.md) |
| 6.3.3 | 2 | Not met | See *Known gaps* |
| 6.3.4 | 2 | Met | The same four ways for every route; `tests/test_permissions.py` |
| 6.8.4 | 2 | Met | Tailscale does not tell how somebody signed in, so Hikma assumes the least: a login alone gives no role |

### V7 Session management

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 7.2.1 | 1 | Met | Every request is judged by itself, on the server |
| 7.2.3 | 1 | Met | 256 random bits; `test_tokens_are_long_random_and_kept_only_as_a_hash` |
| 7.4.1 | 1 | Met | A removed token is refused from the next request on; `test_token_lifecycle` |
| 7.4.2 | 1 | Met | A login that is taken out of `[access] users` has no role after the restart that reads the settings; `tests/test_access.py` |
| 7.4.5 | 2 | Met | An admin removes any token or key on the Access page |

### V8 Authorization

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 8.1.1 | 1 | Met | [api.md](api.md) names the role of every route, from the code |
| 8.2.1 | 1 | Met | `tests/test_permissions.py` asks every route as everybody |
| 8.2.2 | 1 | Met | Whatever a route can reach is for everyone with its role; `test_no_path_traversal` for files |
| 8.3.1 | 1 | Met | Decided in `src/hikma/server.py` before an action is looked up |
| 8.1.2 | 2 | Met | *What there is to protect*, above |
| 8.2.3 | 2 | Met | `test_the_phone_alert_address_is_only_for_admins`, `test_an_operator_cannot_force_past_the_memory_check_or_run_an_admins_schedule` |

### V11 Cryptography

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 11.4.1 | 1 | Met | SHA-256. SHA-1 only makes short names for files, and the handshake of a WebSocket (RFC 6455) |
| 11.1.2 | 2 | Met | *What there is to protect*, above: tokens and keys, SHA-256; https by Python and Tailscale |
| 11.2.1 | 2 | Met | `hashlib`, `hmac`, `secrets` and `ssl` of the standard library |
| 11.2.2 | 2 | Met | Each hash says how it was made; `test_a_token_says_how_its_hash_was_made_and_older_ones_still_open` |
| 11.2.3 | 2 | Met | SHA-256, 256 random bits |
| 11.4.3 | 2 | Met | SHA-256 |
| 11.5.1 | 2 | Met | `secrets` for whatever must not be guessed: tokens, keys, the way back of an Undo, the phone-alert topic |

### V12 Secure communication

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 12.1.1 | 1 | Met | From outside only through `tailscale serve`, which offers TLS 1.2 and 1.3 |
| 12.2.1 | 1 | Met | The same; Hikma listens on 127.0.0.1 only |
| 12.2.2 | 1 | Met | Certificates of Let's Encrypt, which Tailscale fetches |
| 12.1.2 | 2 | Met | Tailscale's choice; there is nothing to set wrong |
| 12.3.1 | 2 | Partly | https to the internet; plain http to the services of this machine, and to a webhook at home |
| 12.3.2 | 2 | Met | Python checks every certificate, and no code turns that off |
| 12.3.3 | 2 | Not met | Plain http over loopback: it does not leave the machine |

### V13 Configuration

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 13.4.1 | 1 | Met | Only the interface's own folder is served; `test_no_path_traversal` |
| 13.1.1 | 2 | Met | *Whom Hikma talks to*, above |
| 13.2.1 | 2 | Not met | See *Known gaps* |
| 13.2.2 | 2 | Met | Hikma runs as an ordinary user; root's steps go through the helper |
| 13.2.3 | 2 | Met | There are none by default |
| 13.2.4 | 2 | Met | `test_no_other_part_of_hikma_opens_an_address_on_the_internet` |
| 13.2.5 | 2 | Met | `test_only_the_hosts_on_the_list` |
| 13.3.1 | 2 | Partly | None in the code or a release; on the machine they are files that only the owner can read, not a vault |
| 13.3.2 | 2 | Met | `test_the_data_folder_is_closed_to_other_accounts` |
| 13.4.2 | 2 | Met | There is no debug mode |
| 13.4.3 | 2 | Met | No folder is ever listed |
| 13.4.4 | 2 | Met | `test_methods_that_are_not_offered` |
| 13.4.5 | 2 | Met | `/livez` and `/readyz` say one word to anyone on purpose; `/metrics` and the guides need a role |

### V14 Data protection

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 14.2.1 | 1 | Met | Tokens and keys travel in a header; an address holds names of files and models, and is not logged with them |
| 14.1.1 | 2 | Met | *What there is to protect*, above |
| 14.1.2 | 2 | Met | The same |
| 14.2.2 | 2 | Met | Answers are `no-store`; `test_a_page_runs_and_styles_only_what_hikma_serves` |
| 14.2.3 | 2 | Met | No tracker, no statistics to anyone; the page policy allows no other host |
| 14.2.4 | 2 | Met | `tests/test_access.py`, `test_address_is_private` |
| 14.3.2 | 2 | Met | `Cache-Control: no-store` on all but the interface's own files |
| 14.3.3 | 2 | Not met | The Chat page keeps your conversations in the browser, so that they are not on the server; it can delete them |

### V15 Secure coding and architecture

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 15.1.1 | 1 | Met | *The parts Hikma uses*, above |
| 15.2.1 | 1 | Met | The same; `.github/dependabot.yml` |
| 15.3.1 | 1 | Met | `test_the_phone_alert_address_is_only_for_admins`; tokens are listed without their hashes |
| 15.1.2 | 2 | Met | The parts list of each release (`hikma-<version>.cdx.json`, CycloneDX), made by `scripts/build-release.py`; `tests/test_release_files.py` |
| 15.1.3 | 2 | Met | *Limits*, above |
| 15.2.2 | 2 | Met | `tests/test_booking.py`; the memory check before a model or a job |
| 15.2.3 | 2 | Met | The package has the program and the invented data of `hikma demo`, no tests |
| 15.3.2 | 2 | Met | `test_a_service_of_this_machine_cannot_send_hikma_elsewhere`, `test_a_login_is_not_passed_on_with_a_download` |
| 15.3.3 | 2 | Met | A field that an action does not take is refused; `test_a_request_that_fits_is_let_through_and_one_that_does_not_is_named` |
| 15.3.4 | 2 | Met | `X-Forwarded-For` is what `tailscale serve` says; nobody else can reach the port |
| 15.3.5 | 2 | Met | `src/hikma/accepts.py`; `scripts/check-types.py` finds no error |
| 15.3.6 | 2 | Met | Data is copied into new objects field by field; no name from outside sets a field of a shared one |
| 15.3.7 | 2 | Met | `test_a_parameter_that_is_there_twice_is_refused`; an action reads its body and never the address |

### V16 Security logging and error handling

| No. | Level | State | How, and what shows it |
|---|---|---|---|
| 16.1.1 | 2 | Met | The journal of `hikma.service` (kept as long as the system keeps it) and `events.jsonl`, the last 3,000 lines of who changed what |
| 16.2.1 | 2 | Met | `test_every_change_is_in_the_log_with_who_asked_and_what_came_of_it` |
| 16.2.2 | 2 | Met | The journal's clock; `events.jsonl` counts seconds since 1970 (UTC) |
| 16.2.3 | 2 | Met | These two only |
| 16.2.4 | 2 | Met | Pairs of `key=value`; `test_a_line_reads_back_as_pairs` |
| 16.2.5 | 2 | Met | `test_who_sends_wrong_tokens_has_to_wait_and_a_right_one_still_opens` looks for the token in what is written |
| 16.3.1 | 2 | Met | Wrong tokens are logged; every change names its login, token or key |
| 16.3.2 | 2 | Met | `test_who_is_turned_away_is_in_the_log_too` |
| 16.3.3 | 2 | Met | A refused request is logged with its code |
| 16.3.4 | 2 | Met | `test_an_error_in_hikma_itself_is_answered_and_can_be_found_in_the_log` |
| 16.4.1 | 2 | Met | `test_a_line_reads_back_as_pairs`: a line break in a value stays inside its quotes |
| 16.4.2 | 2 | Met | The journal belongs to root; reading it through Hikma needs the operator role |
| 16.4.3 | 2 | Not met | See *Known gaps*; an admin can send alerts to a webhook |
| 16.5.1 | 2 | Met | `test_an_error_in_hikma_itself_is_answered_and_can_be_found_in_the_log` |
| 16.5.2 | 2 | Met | A service that does not answer is shown as down; `tests/test_minimal_setup.py` runs with none |
| 16.5.3 | 2 | Met | Whoever is not known is refused, and so is a request that does not fit; `test_strangers_are_refused` |

## What does not apply

| No. | Why |
|---|---|
| 1.2.4, 1.2.6, 1.2.7, 1.2.8, 1.3.1, 1.3.8, 1.3.9, 1.3.11, 1.5.1 | no database, LDAP, XML, LaTeX, editor for HTML, JNDI, memcache or mail |
| 3.3.1, 3.3.2, 3.3.3, 3.3.4 | Hikma sets no cookie |
| 3.5.5 | no page sends or takes messages from another window |
| 4.3.1, 4.3.2, 4.4.1, 4.4.2, 4.4.3, 4.4.4 | no GraphQL, and no WebSocket is offered |
| 5.2.3 | Hikma opens no archives |
| 6.1.2, 6.2.1, 6.2.2, 6.2.3, 6.2.4, 6.2.5, 6.2.6, 6.2.7, 6.2.8, 6.2.9, 6.2.10, 6.2.11, 6.2.12, 6.4.1, 6.4.2, 6.4.3, 6.4.4 | Hikma has no passwords |
| 6.5.1, 6.5.2, 6.5.3, 6.5.4, 6.5.5, 6.6.1, 6.6.2, 6.6.3 | no codes to look up or to send |
| 6.8.1, 6.8.2, 6.8.3 | one source of logins, which passes no signed statements on |
| 7.1.1, 7.1.2, 7.1.3, 7.2.2, 7.2.4, 7.3.1, 7.3.2, 7.4.3, 7.4.4, 7.5.1, 7.5.2, 7.6.1, 7.6.2, 14.3.1 | nobody signs in to Hikma, so there is no session to start, end or time out |
| 8.4.1 | one machine, one owner |
| 9.1.1, 9.1.2, 9.1.3, 9.2.1, 9.2.2, 9.2.3, 9.2.4 | tokens carry nothing in themselves |
| 10.1.1, 10.1.2, 10.2.1, 10.2.2, 10.3.1, 10.3.2, 10.3.3, 10.3.4, 10.4.1, 10.4.2, 10.4.3, 10.4.4, 10.4.5, 10.4.6, 10.4.7, 10.4.8, 10.4.9, 10.4.10, 10.4.11, 10.5.1, 10.5.2, 10.5.3, 10.5.4, 10.5.5, 10.6.1, 10.6.2, 10.7.1, 10.7.2, 10.7.3 | no OAuth and no OpenID Connect |
| 11.1.1, 11.3.1, 11.3.2, 11.3.3, 11.4.2, 11.4.4, 11.6.1 | Hikma encrypts and signs nothing itself, and keeps no password |
| 12.1.3, 12.3.4 | no certificates between services |
| 17.1.1, 17.2.1, 17.2.2, 17.2.3, 17.2.4, 17.3.1, 17.3.2 | no WebRTC |

## The root helper

`root/hikma-root` is the only code of Hikma that runs as root. Reviewed for 0.9:

- One line in sudoers allows this one program by its full path, as root only, and the caller's environment stays
  outside (`test_the_helper_is_installed_for_root_alone_and_allowed_by_one_exact_line`).
- Python starts it with `-I`, so nothing from the caller's folders is loaded; `PATH` is set to the system's folders.
- It knows twelve commands. Anything else, a command with too many or too few arguments, an argument over 1,000
  characters or with a control character, is refused before anything is read or written.
- Names must match a pattern as a whole and start with a letter or a digit, so none can be taken for an option; no
  argument reaches another program at all.
- It takes files only from the staging folder, through the folder it has opened, and looks at the open file, not at its name.
- Every line and every branch is run by a test (`scripts/coverage-report.py` fails otherwise), and
  `tests/test_properties.py` tries it on random input.
- The Health page and `hikma doctor` say so when anybody but root could change it.

Found and closed in this review: `staging/../file` passed the check of the staging folder (the file still had to
belong to the dashboard's own user), and a Hugging Face token went along when a download was passed on to
Hugging Face's file servers.
