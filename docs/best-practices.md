# The OpenSSF Best Practices checklist

The [OpenSSF](https://openssf.org/) asks 67 questions of a project for its [passing badge](https://www.bestpractices.dev/en/criteria/0).
These are Hikma's answers, with where to look. The badge is given on their site, where only the owner can sign in and send them.
**It has not been applied for yet**, so nothing here is confirmed by OpenSSF.

## Basics

| Question | Answer | Where |
|---|---|---|
| `description_good`, `interact` | yes | [README](../README.md): what it is, how to get it, how to report and how to contribute |
| `contribution`, `contribution_requirements` | yes | [CONTRIBUTING.md](../CONTRIBUTING.md), with the checks a change must pass |
| `floss_license`, `floss_license_osi`, `license_location` | yes | MIT, in [LICENSE](../LICENSE) |
| `documentation_basics`, `documentation_interface` | yes | [The guides](README.md); [commands](commands.md), [API](api.md) and [OpenAPI](openapi.json) |
| `sites_https` | yes | GitHub and GitHub Pages |
| `discussion`, `english` | yes | GitHub issues: public, searchable, each with an address; in English |
| `maintained` | yes | releases and changes in the last weeks |

## Changes

| Question | Answer | Where |
|---|---|---|
| `repo_public`, `repo_track`, `repo_interim`, `repo_distributed` | yes | git on GitHub, with every step between releases |
| `version_unique`, `version_semver`, `version_tags` | yes | semantic versions, each with a tag |
| `release_notes` | yes | [CHANGELOG.md](../CHANGELOG.md), also in each release |
| `release_notes_vulns` | does not apply | no publicly known vulnerability so far; the changelog will name each one |

## Reports

| Question | Answer | Where |
|---|---|---|
| `report_process`, `report_tracker`, `report_archive` | yes | GitHub issues, with forms for a fault and a wish |
| `report_responses`, `enhancement_responses` | **the owner** | no reports yet; the owner answers for how they are handled |
| `vulnerability_report_process` | yes | [SECURITY.md](../SECURITY.md) |
| `vulnerability_report_private` | **the owner** | needs *Private vulnerability reporting* switched on in the repository's settings |
| `vulnerability_report_response` | does not apply | none received; SECURITY.md promises a first answer within 7 days |

## Quality

| Question | Answer | Where |
|---|---|---|
| `build`, `build_common_tools`, `build_floss_tools` | yes | `python3 -m build` with setuptools; the front end is not built |
| `test`, `test_invocation`, `test_continuous_integration` | yes | pytest, Node's test runner and Chrome; how to run them stands in CONTRIBUTING; GitHub Actions on every change |
| `test_most` | yes | 92% of lines and 78% of branches at least, or CI fails (`scripts/coverage-report.py`) |
| `test_policy`, `tests_are_added`, `tests_documented_added` | yes | "Tests for logic you add or change" in CONTRIBUTING; the last releases follow it |
| `warnings`, `warnings_fixed`, `warnings_strict` | yes | ruff, pyright and shellcheck; one warning fails CI |

## Security

| Question | Answer | Where |
|---|---|---|
| `know_secure_design`, `know_common_errors` | **the owner** | a statement about the person who leads the project; [security.md](security.md) shows what was thought about |
| `crypto_published`, `crypto_call`, `crypto_floss`, `crypto_keylength`, `crypto_working`, `crypto_weaknesses` | yes | SHA-256, HMAC comparison and TLS from Python's standard library; nothing home-made |
| `crypto_pfs` | does not apply | Hikma does not agree on keys itself; TLS does |
| `crypto_password_storage` | does not apply | there are no passwords. Tokens are 256 random bits, kept as SHA-256 |
| `crypto_random` | yes | Python's `secrets` |
| `delivery_mitm`, `delivery_unsigned` | yes | https only, and signed statements for each release ([how to check](releasing.md)) |
| `vulnerabilities_fixed_60_days`, `vulnerabilities_critical_fixed` | yes | none known |
| `no_leaked_credentials` | yes | none in the repository; each commit is searched before it is made |

## Analysis

| Question | Answer | Where |
|---|---|---|
| `static_analysis`, `static_analysis_common_vulnerabilities`, `static_analysis_often` | yes | CodeQL and ruff on every change, CodeQL also every week |
| `static_analysis_fixed` | **the owner** | CodeQL lists eleven findings, looked at on 2026-12-29: seven in the browser test, which builds its own code from fixed values; three because the root helper lets everyone read model files and the list of models, which the chat server needs; one comparison in a test. None is a weakness. They are to be closed on GitHub with these reasons |
| `dynamic_analysis`, `dynamic_analysis_enable_assertions` | yes | random input from a seed for every reading route and parser (`tests/test_properties.py`), with assertions on |
| `dynamic_analysis_unsafe` | does not apply | no code in a language without memory safety |
| `dynamic_analysis_fixed` | yes | faults it found are fixed, with a test each |

## Scorecard

OpenSSF's [Scorecard](https://scorecard.dev/) looks at the repository every week by itself (`.github/workflows/scorecard.yml`). On
2026-12-29 it gave 6.1 of 10. What holds it down, and who can change it:

| Check | Why it is low | What helps |
|---|---|---|
| Branch-Protection | `main` has no rule | a rule that asks for the CI checks (owner, in the settings) |
| CII-Best-Practices | no badge yet | this page, sent in by the owner |
| Maintained | the repository is younger than 90 days | time: from 2027-03-21 it counts |
| Security-Policy | it had no links | links added for 1.0 |
| Code-Review | one person | a second reviewer; not planned |
| Fuzzing | it knows only certain services | not planned: `tests/test_properties.py` does the work without one |
