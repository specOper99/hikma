"""The root helper validates everything itself; these tests run its checks against a temporary folder."""

import importlib.machinery
import importlib.util
import os
from pathlib import Path

import pytest

HELPER = Path(__file__).resolve().parents[1] / "root/hikma-root"


@pytest.fixture
def helper(tmp_path, monkeypatch):
    loader = importlib.machinery.SourceFileLoader("hikma_root", str(HELPER))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("hikma_root", loader))
    loader.exec_module(mod)
    models, staging = tmp_path / "models", tmp_path / "staging"
    (models / "sub").mkdir(parents=True)
    staging.mkdir()
    ini = tmp_path / "llama.ini"
    ini.write_text("[*]\nflash-attn = on\n\n[used]\nmodel = %s\n" % (models / "sub/used.gguf"))
    (models / "sub/used.gguf").write_text("x")
    (models / "sub/orphan.gguf").write_text("y")
    for k, v in {"MODELS": models, "INI": ini, "STAGING": staging, "SPEECH_UNIT": tmp_path / "none"}.items():
        monkeypatch.setattr(mod, k, v)
    return mod


def refused(fn, *args):
    with pytest.raises(SystemExit):
        fn(*args)
    return True


def test_preset_add_and_remove_leave_the_file_as_it_was(helper):
    before = helper.INI.read_text()
    helper.preset_add("new-model", [f"model={helper.MODELS / 'sub/orphan.gguf'}", "ctx-size=32768"])
    assert "[new-model]" in helper.INI.read_text()
    helper.preset_remove("new-model")
    assert helper.INI.read_text().strip() == before.strip()


@pytest.mark.parametrize(
    "pid,pairs",
    [
        ("Bad Name", ["model=x"]),  # name rules
        ("ok", ["model=/etc/passwd"]),  # outside the model folder
        ("ok", ["chat-template=evil"]),  # setting not allowed
        ("ok", ["ctx-size=99999999"]),  # out of range
    ],
)
def test_preset_add_refuses(helper, pid, pairs):
    pairs = [p.replace("model=x", f"model={helper.MODELS / 'sub/used.gguf'}") for p in pairs]
    assert refused(helper.preset_add, pid, pairs)


def test_files_in_use_or_outside_are_never_deleted(helper):
    assert refused(helper.remove_files, [str(helper.MODELS / "sub/used.gguf")])
    assert refused(helper.remove_files, ["/etc/passwd"])
    assert refused(helper.remove_files, [str(helper.MODELS / "sub/../../llama.ini")])
    helper.remove_files([str(helper.MODELS / "sub/orphan.gguf")])
    assert not (helper.MODELS / "sub/orphan.gguf").exists()


def test_install_refuses_symlinks_and_files_outside_staging(helper, tmp_path):
    os.symlink("/etc/passwd", helper.STAGING / "evil.gguf")
    assert refused(helper.install_model, str(helper.STAGING / "evil.gguf"), "dir")
    assert refused(helper.install_model, str(tmp_path / "elsewhere.gguf"), "dir")
