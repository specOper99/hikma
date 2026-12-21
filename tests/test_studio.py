import json
import struct
import zlib
from pathlib import Path

import pytest

from hikma import studio
from hikma.util import HikmaError

GRAPH = json.loads((Path(__file__).parent / "fixtures/workflow_t2v.json").read_text())


def test_fields_lists_editable_inputs():
    f = studio.fields(GRAPH)
    assert [t["key"] for t in f["texts"]] == ["3.text", "4.text"]
    assert f["texts"][1]["negative"] and not f["texts"][0]["negative"]
    labels = {n["label"]: n for n in f["numbers"]}
    assert labels["Steps"]["value"] == 8 and labels["Width"]["targets"] == [["6.width", True]]
    assert [s["key"] for s in f["seeds"]] == ["5.seed"]
    assert [i["key"] for i in f["images"]] == ["12.image"]


@pytest.fixture
def queued(monkeypatch):
    """Capture what would be sent to ComfyUI."""
    sent = []
    monkeypatch.setattr(studio, "templates", lambda: [{"id": "t1", "name": "Fox", "kind": "video", "graph": GRAPH}])
    monkeypatch.setattr(studio.comfy, "comfy", lambda: {"up": True})
    monkeypatch.setattr(studio.events, "log_event", lambda *a, **k: None)

    def fake_http(url, data=None, timeout=3):
        sent.append(json.loads(json.dumps(data)))
        return {"prompt_id": f"job{len(sent)}", "number": len(sent)}

    monkeypatch.setattr(studio, "http", fake_http)
    return sent


def test_create_applies_edits_without_touching_the_template(queued):
    studio.create({"template": "t1", "texts": {"3.text": "a cat on a roof"}, "numbers": {"Steps": 4, "Frames per second": 30}})
    g = queued[0]["prompt"]
    assert g["3"]["inputs"]["text"] == "a cat on a roof"
    assert g["5"]["inputs"]["steps"] == 4
    assert g["7"]["inputs"]["fps"] == 30.0
    assert GRAPH["3"]["inputs"]["text"].startswith("A red fox")


def test_each_job_gets_its_own_random_seed_unless_fixed(queued):
    studio.create({"template": "t1", "count": 3})
    seeds = [c["prompt"]["5"]["inputs"]["seed"] for c in queued]
    assert len(set(seeds)) == 3
    queued.clear()
    studio.create({"template": "t1", "seeds": {"5.seed": 42}})
    assert queued[0]["prompt"]["5"]["inputs"]["seed"] == 42


@pytest.mark.parametrize(
    "body",
    [
        {"texts": {"999.text": "x"}},  # a node that isn't there
        {"numbers": {"Width": -5}},  # out of range
        {"images": {"12.image": "../../etc/passwd"}},  # path tricks
        {"texts": {"1.unet_name": "other.safetensors"}},  # not an editable field
    ],
)
def test_create_refuses_bad_edits(queued, body):
    with pytest.raises(HikmaError):
        studio.create({"template": "t1", **body})
    assert not queued


def _png_with_prompt(prompt: dict) -> bytes:
    def chunk(t, data):
        return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data))

    ihdr = struct.pack(">IIBBBBB", 2, 3, 8, 2, 0, 0, 0)
    raw = b"".join(b"\0" + b"\0\0\0" * 2 for _ in range(3))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"tEXt", b"prompt\0" + json.dumps(prompt).encode())
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def test_png_workflow_and_size_are_read(tmp_path):
    f = tmp_path / "out.png"
    f.write_bytes(_png_with_prompt(GRAPH))
    prompt, dims = studio._png_prompt(f)
    assert dims == (2, 3)
    assert json.loads(prompt)["3"]["inputs"]["text"].startswith("A red fox")
