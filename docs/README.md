# The guides

Four kinds, for four different moments ([why four](https://diataxis.fr/)).

**Learn: you are new here**

- [First steps](first-steps.md): ten minutes with made-up data, nothing to install but Hikma itself

**Do: you have something to get done**

- [Set up a server](setup.md), from a bare machine to a working one
- [Run it](operations.md): backups, updates, going back, moving to another computer, what each alert means
- [Something is wrong](troubleshooting.md): what you see, why, and what to do
- [Put your own programs on the Tools page](tools.md)
- [Let an AI assistant use it (MCP)](mcp.md)
- [Improve a translation](translations.md)
- [Make a release](releasing.md) (for maintainers)

**Look up: you know what you want**

- [What each page is for](user-guide.md)
- [Commands](commands.md), [settings](../hikma.example.toml) and [API routes](api.md), written from the code; the API also as [OpenAPI](openapi.json)
- [What stays the same between versions](compatibility.md)
- [Strix Halo settings](strix-halo.md), each with its source
- [Accessibility](accessibility.md): what was tested, and what is known not to work

**Understand: you want to know why**

- [How Hikma is built](architecture.md) and [how it looks](design.md)
- [Security](security.md): what it defends against, what not, and the evidence
- Decisions: [plain files](decisions/0001-files-or-sqlite.md), [no build step](decisions/0002-no-build-step.md),
  [the standard library only](decisions/0003-standard-library-only.md), [a small helper for root](decisions/0004-root-helper.md)
- [Where it is going](../ROADMAP.md) and [the OpenSSF checklist](best-practices.md)
