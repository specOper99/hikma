# Where Hikma is going

What we mean to do in 2027, and what not. These are intentions of a hobby project, not promises; what is promised stands in
[compatibility.md](docs/compatibility.md). If something here matters to you, say so in
[an issue](https://github.com/specOper99/hikma/issues): it changes the order.

## First

- **Readers for the five translations.** Each language read through once by somebody who reads it ([how](docs/translations.md)).
- **A person with a screen reader** going through the main pages, and the gaps in the [accessibility statement](docs/accessibility.md) closed.
- **Other machines.** Hikma has been used on one kind of computer. Reports from others with the same chip come before new features.

## Then

- The values behind each chart as a table.
- The browser test in Firefox too.
- Shutting down on battery tried with a real UPS.
- `pipx install hikma` from PyPI.

## Always

- 1.x keeps what it promises, and an update never loses data: tested from each release since 0.6.
- Security reports are answered in the times that [SECURITY.md](SECURITY.md) names.
- What Python, Chrome and the managed programs change is followed within the next release.

## Not planned

- **A database, a build step or Python packages** ([why](docs/decisions/)).
- **Many machines on one dashboard.** Each server has its own; the API is there for anyone who wants to put them together.
- **Running on the open internet.** Hikma stays behind Tailscale or on the machine itself.
- **Other chips** as something we test. What works there works; changes that help are welcome.
