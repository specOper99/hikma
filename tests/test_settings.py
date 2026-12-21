"""Which model Chat mode loads."""

import json

import pytest

from hikma import settings


@pytest.mark.parametrize(
    "chosen,known,expected",
    [
        ("b", ["a", "b"], "b"),  # the chosen model
        ("", ["a", "b"], "a"),  # fresh install: the first preset
        ("gone", ["a"], "a"),  # the chosen model was removed
        ("", [], ""),  # no models yet
    ],
)
def test_default_model(tmp_data, monkeypatch, chosen, known, expected):
    settings.SETTINGS_FILE.write_text(json.dumps({"default_model": chosen}))
    monkeypatch.setattr(settings.llm, "model_meta", lambda: {k: {} for k in known})
    assert settings.default_model() == expected
