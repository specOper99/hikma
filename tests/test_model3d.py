"""3D models in the Gallery: which files count, their card pictures, and the demo's two sample models."""

import base64
import gzip
import json
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

from hikma import access, actions, config, demo, studio
from hikma.util import HikmaError

ROOT = Path(__file__).resolve().parents[1]
needs_ffmpeg = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg makes the previews")


class Asked:
    """Stands in for the request handler: keeps what was sent back."""

    def __init__(self):
        self.code, self.headers, self.body = None, {}, b""
        self.wfile = self

    def send(self, code, body):
        self.code, self.answer = code, body

    def send_response(self, code):
        self.code = code

    def send_header(self, k, v):
        self.headers[k] = v

    def headers_common(self):
        pass

    def has_copy(self, etag):
        return False

    def end_headers(self):
        pass

    def write(self, data):
        self.body += data


def jpeg(path, colour="red", size="64x48"):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color={colour}:s={size}", "-frames:v", "1", str(path)], check=True
    )
    return path


@pytest.fixture
def out(monkeypatch, tmp_path):
    monkeypatch.setattr(studio, "OUTPUTS", tmp_path / "out")
    monkeypatch.setattr(studio, "DATA", tmp_path / "data")
    (tmp_path / "out/3d").mkdir(parents=True)
    (tmp_path / "data").mkdir()
    (tmp_path / "out/3d/kettle.glb").write_bytes(demo.model_file("x.glb"))
    return tmp_path / "out"


def test_glb_and_stl_files_are_3d_models():
    assert config.OUTPUT_TYPES[".glb"] == config.OUTPUT_TYPES[".stl"] == config.OUTPUT_TYPES[".spz"] == "3d"


def test_the_gallery_lists_3d_models_with_the_rest(out):
    (out / "part.stl").write_bytes(demo.model_file("part.stl"))
    g = studio.gallery({"type": "3d"})
    assert {i["rel"] for i in g["items"]} == {"3d/kettle.glb", "part.stl"} and g["counts"]["3d"] == 2
    assert all(i["type"] == "3d" and i["w"] is None for i in g["items"])


def test_a_3d_model_has_no_picture_until_its_viewer_keeps_one(out):
    h = Asked()
    studio.thumb(h, "3d/kettle.glb")
    assert h.code == 404


@needs_ffmpeg
def test_the_viewers_picture_becomes_the_cards_picture(out, tmp_path):
    raw = jpeg(tmp_path / "drawn.jpg", size="960x720").read_bytes()
    picture = "data:image/jpeg;base64," + base64.b64encode(raw).decode()
    assert studio.model_picture({"file": "3d/kettle.glb", "picture": picture}) == "Kept"
    h = Asked()
    studio.thumb(h, "3d/kettle.glb")
    assert h.code == 200 and h.headers["Content-Type"] == "image/jpeg" and h.body.startswith(b"\xff\xd8\xff")
    kept = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "stream=width,height",
            "-of",
            "csv=p=0",
            str(next((tmp_path / "data/thumbs").glob("*.jpg"))),
        ],
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert kept == "480,360"  # drawn again at the usual size
    assert studio.model_picture({"file": "3d/kettle.glb", "picture": picture}) == "This model already has its picture"
    assert not list((tmp_path / "data/thumbs").glob("*.new"))
    # a model that was turned over in the viewer: its new picture takes the place of the old one, and only when asked so
    first = next((tmp_path / "data/thumbs").glob("*.jpg")).read_bytes()
    other = "data:image/jpeg;base64," + base64.b64encode(jpeg(tmp_path / "turned.jpg", size="640x640").read_bytes()).decode()
    assert studio.model_picture({"file": "3d/kettle.glb", "picture": other, "again": "yes"}) == "This model already has its picture"
    assert next((tmp_path / "data/thumbs").glob("*.jpg")).read_bytes() == first
    assert studio.model_picture({"file": "3d/kettle.glb", "picture": other, "again": True}) == "Kept"
    assert len(list((tmp_path / "data/thumbs").glob("*.jpg"))) == 1 and next((tmp_path / "data/thumbs").glob("*.jpg")).read_bytes() != first


@needs_ffmpeg
def test_a_picture_left_beside_a_model_under_its_name_is_its_preview(out):
    (out / "part.stl").write_bytes(demo.model_file("part.stl"))
    jpeg(out / "part.png", "blue")
    jpeg(out / "other.png", "green")
    h = Asked()
    studio.thumb(h, "part.stl")
    assert h.code == 200 and h.body.startswith(b"\xff\xd8\xff")


def test_only_a_small_jpeg_of_a_3d_model_in_the_gallery_is_kept(out, tmp_path):
    ok = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff" + b"0" * 64).decode()
    (out / "photo.png").write_bytes(b"png")
    (tmp_path / "elsewhere.glb").write_bytes(b"glTF")
    for file in ("photo.png", "missing.glb", "../elsewhere.glb", ""):
        with pytest.raises(HikmaError, match="not a 3D model"):
            studio.model_picture({"file": file, "picture": ok})
    png = "data:image/png;base64," + base64.b64encode(b"\x89PNG....").decode()
    page = "data:image/jpeg;base64," + base64.b64encode(b"<svg onload=alert(1)>").decode()
    huge = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff" + b"0" * 300_000).decode()
    for bad in (png, page, huge, "data:image/jpeg;base64,@@@", "", None):
        with pytest.raises(HikmaError, match="small JPEG"):
            studio.model_picture({"file": "3d/kettle.glb", "picture": bad})
    assert not (tmp_path / "data/thumbs").exists() or not list((tmp_path / "data/thumbs").iterdir())


@needs_ffmpeg
def test_bytes_that_only_start_like_a_jpeg_are_not_kept(out, tmp_path):
    fake = "data:image/jpeg;base64," + base64.b64encode(b"\xff\xd8\xff" + b"not a picture at all" * 20).decode()
    with pytest.raises(HikmaError, match="could not be read"):
        studio.model_picture({"file": "3d/kettle.glb", "picture": fake})
    assert not list((tmp_path / "data/thumbs").iterdir())


def test_keeping_a_models_picture_is_an_operators_action():
    assert "model-picture" in actions.ACTIONS and "model-picture" in access.OPERATOR_ACTIONS
    assert access.allows("operator", access.action_role("model-picture")) and not access.allows(
        "viewer", access.action_role("model-picture")
    )


def test_the_demo_has_three_models_the_viewer_can_read():
    glb, stl = demo.model_file("3d/vase_00001_.glb"), demo.model_file("parts/bracket/bracket.stl")
    magic, version, length = struct.unpack("<4sII", glb[:12])
    assert (magic, version, length) == (b"glTF", 2, len(glb))
    text_len, kind = struct.unpack("<I4s", glb[12:20])
    doc = json.loads(glb[20 : 20 + text_len])
    assert kind == b"JSON" and doc["asset"]["version"] == "2.0" and not doc.get("extensionsRequired")
    views = doc["bufferViews"]
    assert views[-1]["byteOffset"] + views[-1]["byteLength"] == doc["buffers"][0]["byteLength"]
    (count,) = struct.unpack("<I", stl[80:84])
    assert len(stl) == 84 + 50 * count and count == 20
    spz = gzip.decompress(demo.model_file("3d/pomegranate_00002_.spz"))
    magic, version, points, colour_detail, fraction_bits = struct.unpack("<IIIBB", spz[:14])
    assert (magic, version, colour_detail, fraction_bits) == (0x5053474E, 2, 0, 12)
    assert len(spz) == 16 + points * (9 + 1 + 3 + 3 + 3) and points == 7900
    world = demo.World()
    g = world.gallery()
    assert g["counts"] == {"image": 7, "video": 3, "3d": 3, "audio": 0} and g["count"] == 13
    assert [i["rel"] for i in g["items"] if i["type"] == "3d"] == list(demo.MODELS_3D)
    assert [i["mtime"] for i in g["items"]] == sorted((i["mtime"] for i in g["items"]), reverse=True)
    assert world.post("model-picture", {"file": demo.MODELS_3D[0], "picture": ""}) == "Kept"


@pytest.mark.skipif(not shutil.which("node"), reason="the file reader is checked with Node")
def test_the_3d_file_reader_passes_its_own_checks():
    done = subprocess.run(["node", "scripts/check-model3d.mjs"], cwd=ROOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr
