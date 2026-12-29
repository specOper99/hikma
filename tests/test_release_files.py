"""What a release is made of: the parts list names everything others made, and the notes fit the tag."""

import hashlib
import importlib.util
import io
import os
import re
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / "src/hikma/static"


def script(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), ROOT / f"scripts/{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build, notes = script("build-release"), script("release-notes")


def test_the_parts_list_names_every_file_that_others_made():
    parts = build.sbom(ROOT, "1.2.3", 1798452000)
    listed = {f["name"]: f["hashes"][0]["content"] for p in parts["components"] for f in p["components"] if f["type"] == "file"}
    theirs = [f for f in (STATIC / "vendor").iterdir() if not f.name.startswith("LICENSE")]
    theirs += [*(STATIC / "fonts").iterdir(), STATIC / "icons.svg"]
    assert {f.relative_to(ROOT / "src").as_posix() for f in theirs} == set(listed)
    for name, digest in listed.items():
        assert hashlib.sha256((ROOT / "src" / name).read_bytes()).hexdigest() == digest
    licences = {re.match(r"LICENSE-(.+)-[\d.]+$", f.name).group(1) for f in (STATIC / "vendor").glob("LICENSE-*")}
    assert licences == {p["name"] for p in parts["components"]}, "a licence without a part, or the other way round"


def test_the_parts_list_is_the_same_each_time_and_says_what_a_reader_needs():
    parts = build.sbom(ROOT, "1.2.3", 1798452000)
    assert parts == build.sbom(ROOT, "1.2.3", 1798452000)
    assert parts["metadata"]["component"]["version"] == "1.2.3" and parts["metadata"]["timestamp"] == "2026-12-28T10:00:00Z"
    for p in parts["components"]:
        assert p["version"] and p["licenses"] and p["purl"].startswith("pkg:npm/")
    assert len(set(parts["dependencies"][0]["dependsOn"])) == len(parts["components"])


def test_a_part_whose_licence_went_missing_stops_the_build(tmp_path):
    with pytest.raises(SystemExit, match="htm"):
        build.sbom(tmp_path, "1", 0)


def test_a_source_package_is_packed_the_same_wherever_it_was_made(tmp_path):
    sums = []
    for i, order in enumerate((["a", "b"], ["b", "a"])):
        path = tmp_path / f"{i}.tar.gz"
        with tarfile.open(path, "w:gz") as t:
            for name in order:
                info = tarfile.TarInfo(name)
                info.size, info.mtime, info.uid, info.uname, info.mode = 1, 1000 + i, i, f"user{i}", 0o600 + i * 0o44
                t.addfile(info, io.BytesIO(name.encode()))
        build.same_tar(path, 500)
        os.rename(path, path := tmp_path / "x.tar.gz")
        sums.append(path.read_bytes())
    assert sums[0] == sums[1]
    with tarfile.open(tmp_path / "x.tar.gz") as t:
        assert [(m.name, m.mtime, m.uid, m.uname, m.mode) for m in t] == [("a", 500, 0, "", 0o644), ("b", 500, 0, "", 0o644)]


CHANGELOG = "# Changelog\n\n## [Unreleased]\n\n## [2.0.0] - 2027-01-02\n\n### Added\n- One.\n\n## [1.0.0] - 2026-01-02\n\n- Old.\n"


def test_the_notes_of_a_tag():
    assert notes.notes("v2.0.0", "2.0.0", CHANGELOG) == "### Added\n- One."
    assert notes.notes("v1.0.0", "1.0.0", CHANGELOG) == "- Old."
    with pytest.raises(SystemExit, match=r"the code says version 2\.0\.0"):
        notes.notes("v2.0.1", "2.0.0", CHANGELOG)
    with pytest.raises(SystemExit, match="no dated notes"):
        notes.notes("v3.0.0", "3.0.0", CHANGELOG)


def test_a_link_in_the_notes_leads_somewhere_from_the_page_of_a_release():
    said = notes.notes("v2.0.0", "2.0.0", "## [2.0.0] - 2027-01-02\n- [`a`](docs/a.md#b), [map](MAP.md), [c](https://example.com/c)\n")
    at = "https://github.com/specOper99/hikma/blob/v2.0.0"
    assert said == f"- [`a`]({at}/docs/a.md#b), [map]({at}/MAP.md), [c](https://example.com/c)"
    named = re.findall(r"\]\((?![a-z]+:|#)([^)#]+)", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"))
    assert named and not [n for n in named if not (ROOT / n).is_file()], "the changelog links to a file that is not there"


def test_every_action_and_every_tool_in_the_workflows_is_pinned():
    for f in (ROOT / ".github/workflows").glob("*.yml"):
        text = f.read_text()
        for used in re.findall(r"uses: (\S+)", text):
            assert re.search(r"@[0-9a-f]{40}$", used), f"{f.name}: {used}"
        for line in re.findall(r"pip install (.+)", text):
            assert "--require-hashes" in line or line.startswith("dist/"), f"{f.name}: {line}"
    for f in (ROOT / ".github/requirements").glob("*.txt"):
        for name, more in re.findall(r"^(\S+==\S+)(.*(?:\n {4}.*)*)", f.read_text(), re.M):
            assert "--hash=sha256:" in more, name
