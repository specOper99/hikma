import json
from pathlib import Path

from hikma import comfy

GRAPH = json.loads((Path(__file__).parent / "fixtures/workflow_t2v.json").read_text())


def test_describe_graph_finds_models_prompt_and_settings():
    d = comfy.describe_graph(GRAPH)
    assert d["models"] == ["video_model_int8"]
    assert d["loras"] == ["turbo_lora"]
    assert d["prompt"].startswith("A red fox")  # the positive prompt, not the negative one
    assert (d["seed"], d["steps"], d["size"], d["frames"]) == (1234, 8, "640×352", 73)
    assert d["kind"] == "video"
    assert d["output"] == "video/Fox_Test"


def test_negative_prompt_is_detected_through_links():
    assert comfy._negative_nodes(GRAPH) == {"4"}


def test_zeroed_positive_is_not_called_negative():
    g = {
        "1": {"class_type": "CLIPTextEncode", "inputs": {"text": "a cat"}},
        "2": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["1", 0]}},
        "3": {"class_type": "KSampler", "inputs": {"positive": ["1", 0], "negative": ["2", 0]}},
    }
    assert "1" not in comfy._negative_nodes(g)


def test_describe_graph_handles_empty_input():
    assert comfy.describe_graph({})["prompt"] is None
    assert comfy.describe_graph(None)["models"] == []
