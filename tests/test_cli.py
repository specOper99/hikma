"""Command-line arguments that are turned into dashboard actions."""

import pytest

from hikma import cli
from hikma.util import HikmaError


def test_model_set_arguments_become_the_action_body(tmp_path):
    template = tmp_path / "t.jinja"
    template.write_text("{{ x }}")
    body = cli.model_set_body(["fanar", "--ctx", "32768", "--thinking", "off", "--lora", "none", "--template", str(template)])
    assert body == {"id": "fanar", "ctx": "32768", "thinking": "off", "lora": "", "template": "{{ x }}"}
    assert cli.model_set_body(["fanar", "--ctx", "auto", "--template", "none"]) == {"id": "fanar", "ctx": None, "template": ""}
    assert cli.model_set_body(["m", "--lora", "/models/a/a-lora.gguf"])["lora"] == "/models/a/a-lora.gguf"


@pytest.mark.parametrize(
    "args", [[], ["fanar"], ["fanar", "--ctx"], ["--ctx", "1"], ["fanar", "--speed", "9"], ["fanar", "--template", "/no/such/file"]]
)
def test_model_set_refuses_arguments_it_does_not_know(args):
    with pytest.raises(HikmaError):
        cli.model_set_body(args)
