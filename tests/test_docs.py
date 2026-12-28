"""Documentation that must match the code."""

import importlib.util
import re
from pathlib import Path

from hikma import actions, config

ROOT = Path(__file__).resolve().parents[1]


def test_every_action_is_documented():
    documented = {k.split(" ", 1)[1].split("?")[0].removeprefix("/api/") for k in actions.API_HELP if k.startswith("POST ")}
    assert set(actions.ACTIONS) - documented == set()


def test_api_reference_is_current():
    spec = importlib.util.spec_from_file_location("make_api_docs", ROOT / "scripts/make-api-docs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert (ROOT / "docs/api.md").read_text() == mod.render(), "run: python3 scripts/make-api-docs.py"


def test_example_config_names_every_setting():
    import tomllib

    text = (ROOT / "hikma.example.toml").read_text()
    example = tomllib.loads(text)
    for section, keys in config.DEFAULTS.items():
        assert section in example, f"[{section}] is missing from hikma.example.toml"
        # shown as a commented example: one table each, or tables by name ([tools.lists.voices])
        tables = {k for k in keys if f"[[{section}.{k}]]" in text or f"[{section}.{k}." in text}
        assert set(keys) - tables == set(example[section]), f"[{section}] differs between the code and the example"


def test_links_between_documents_work():
    for doc in [*ROOT.glob("*.md"), *(ROOT / "docs").glob("*.md")]:
        for target in re.findall(r"\]\((?!https?://|#)([^)#]+)", doc.read_text()):
            assert (doc.parent / target).exists(), f"{doc.name} links to {target}, which does not exist"


def test_workflows_run_only_code_that_was_looked_at():
    """A tag such as v7 can be moved to other code; a commit cannot. Dependabot proposes the newer ones."""
    for f in (ROOT / ".github/workflows").glob("*.yml"):
        text = f.read_text()
        for used in re.findall(r"uses:\s*(\S+)", text):
            assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", used), f"{f.name}: {used} is not pinned to a commit"
        assert re.search(r"^permissions:\n  contents: read\n(?!  )", text, re.M), f"{f.name}: the token can do more than read by default"
        assert "pull_request_target" not in text, f"{f.name}: a stranger's change would run with this repository's rights"
