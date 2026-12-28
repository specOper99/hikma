"""Rules that must hold for any input, tried on input that nobody would think of.

Everything here is made from a seed, so a failure repeats: the message names it. HIKMA_SEED=<number> tries other input,
HIKMA_ROUNDS=<number> more of it. No library is needed, so these run wherever the other tests do."""

import html
import json
import os
import random
import re
import socket
import urllib.parse

import pytest

from hikma import actions, beside, chatkeys, config, newer, prefs, release, store, studio, tools, ups, webhooks
from hikma.util import HikmaError
from test_root_helper import helper  # noqa: F401 - the fixture: the root helper on a temporary folder

SEED, ROUNDS = int(os.environ.get("HIKMA_SEED", "1")), int(os.environ.get("HIKMA_ROUNDS", "300"))
ODD = [
    *("", " ", "0", "-1", "..", "../../etc/passwd", "/etc/passwd", "~", "%2e%2e/", "--help", "-rf", "nan", "null", "true"),
    *("[*]", "a=b", "a,b", "\x00", "\n", "\r\n[x]", "\x85", "\u2028", "\u202e", "\ufeff", "\U0001f600", "٣", "½", "حكمة"),
    *("'\"<script>", "${x}", "{0}", "%s", "\\", "`id`", "é", "e\u0301", "İ", "A" * 300, "9" * 30, "1e999", "#", "?", "&", ";"),
]
NUMBERS = [0, 1, -1, 2**31, 2**63, 10**30, -0.0, 0.5, 1e308, float("inf"), float("-inf"), float("nan")]


def word(r: random.Random) -> str:
    parts = [r.choice(ODD) if r.random() < 0.4 else "".join(r.choices("abcXYZ019._- /", k=r.randint(0, 8))) for _ in range(r.randint(1, 3))]
    return "".join(parts)


def thing(r: random.Random, deep: int = 3):
    """Anything that JSON can hold."""
    kind = r.randrange(8 if deep else 6)
    if kind == 6:
        return [thing(r, deep - 1) for _ in range(r.randint(0, 4))]
    if kind == 7:
        return {word(r): thing(r, deep - 1) for _ in range(r.randint(0, 4))}
    return [None, r.random() < 0.5, r.choice(NUMBERS), r.randint(-10, 10**6), word(r), word(r)][kind]


def each(name: str):
    """A source of input for every round, and the seed in the message when one fails."""
    for i in range(ROUNDS):
        seed = f"{name}-{SEED}-{i}"
        try:
            yield random.Random(seed)
        except GeneratorExit:  # the test stopped in the middle: it failed on this one
            print("input made from the seed", seed)
            raise


def refuses_or(fn, *args):
    """What fn returns, or None when it said clearly that the input is wrong. Any other error is a fault."""
    try:
        return fn(*args)
    except (HikmaError, ValueError):
        return None


# ---------- what is saved comes back ----------


def test_whatever_is_saved_can_be_read_again(tmp_path):
    for i, r in enumerate(each("store")):
        value = json.loads(json.dumps(thing(r)))
        store.write_json(tmp_path / "x.json", value)
        assert json.dumps(store.read_json(tmp_path / "x.json", "lost")) == json.dumps(value), i


# ---------- what people and settings files send in ----------


def test_a_theme_is_either_refused_or_one_that_exists():
    for r in each("theme"):
        good = {k: r.choice(v) for k, v in prefs.THEME.items() if r.random() < 0.5} | {"accent": r.choice([None, "#38D0E8", "#ffffff"])}
        assert prefs.clean(good).keys() == good.keys()
        bad = good | {r.choice([*prefs.THEME, "accent", word(r)]): thing(r)}
        got = refuses_or(prefs.clean, bad)
        if got is not None:
            assert prefs.clean(got) == got and all(k == "accent" or got[k] in prefs.THEME[k] for k in got)


def test_nothing_in_a_theme_can_leave_its_attribute():
    for r in each("page"):
        mine = {"theme": {word(r): word(r)}, "at": 1}
        page = prefs.into_page(b'<html lang="en"><body>', mine).decode()
        inside = re.fullmatch(r'<html data-prefs="([^"<>]*)" lang="en"><body>', page)
        assert inside and json.loads(html.unescape(inside[1])) == mine


def test_settings_with_anything_in_them_are_read_or_explained():
    for r in each("settings"):
        kind = r.choice(["text", "number", "choice", "tags", "file", "check", word(r)])
        field = {
            "name": r.choice(["a", word(r)]),
            "kind": kind,
            "label": thing(r, 0),
            "flag": r.choice(["--a", "-a", word(r)]),
            word(r): thing(r),
        }
        field["flag"] = r.choice(["--a", "-a", word(r)])
        field |= {k: thing(r) for k in ("options", "min", "max", "default", "accept", "most", "step") if r.random() < 0.3}
        listed = [{"name": "tool", "command": r.choice([["true"], thing(r)]), "fields": [field, thing(r)][: r.randint(1, 2)]}, thing(r)]
        got, problems = tools.parse(listed)
        assert len(got) + len(problems) == 2 and all(isinstance(p, str) for p in problems)
        services, problems = config.extra_services([{"name": "x", "unit": word(r), "health": word(r)}, thing(r)], set())
        assert len(services) + len(problems) == 2
        assert all(re.fullmatch(r"[A-Za-z0-9@._:-]+\.(service|timer)", s["unit"]) for s in services.values())


def test_a_typed_value_never_becomes_an_option_of_the_program():
    fields = [
        {"name": "text", "kind": "text", "label": "Text"},
        {"name": "long", "kind": "text", "label": "Long", "flag": "--long", "long": True},
        {"name": "short", "kind": "text", "label": "Short", "flag": "-s"},
        {"name": "tone", "kind": "tags", "label": "Tone", "flag": "--tone", "options": ["sad", "slow"], "other": True},
        {"name": "size", "kind": "number", "label": "Size", "flag": "--size", "min": 1, "max": 9},
    ]
    got, problems = tools.parse([{"name": "t", "label": "T", "command": ["/bin/true"], "fields": fields}])
    assert not problems
    for r in each("tool"):
        built = refuses_or(tools.build, got["t"], {f["name"]: thing(r, 1) for f in fields if r.random() < 0.6})
        if built is None:
            continue
        argv, at = built[0], 1
        while at < len(argv):  # only the tool's own flags start with a hyphen
            own = argv[at] == "-s" or argv[at].startswith(("--long=", "--tone=", "--size="))
            assert own or not argv[at].startswith("-"), argv
            at += 2 if argv[at] == "-s" else 1
            assert at <= len(argv)
        assert all("\x00" not in a for a in argv), argv


def test_a_file_for_a_tool_is_never_outside_its_folders(tmp_path, monkeypatch):
    out = tmp_path / "out"
    (out / "sub").mkdir(parents=True)
    (out / "sub/a.png").write_text("x")
    (tmp_path / "secret.png").write_text("x")
    (out / "link.png").symlink_to(tmp_path / "secret.png")
    monkeypatch.setattr(tools, "OUTPUTS", out)
    f, found = {"label": "Picture", "accept": []}, 0
    for r in each("file"):
        name = "/".join(r.choices(["..", ".", "sub", "a.png", "link.png", "secret.png", "out", "", word(r)], k=r.randint(1, 5)))
        got = refuses_or(tools.file_path, {"output": name}, f)
        found += got is not None
        assert got is None or got == out / "sub/a.png"
    assert found  # the real one was among them


def test_small_checks_answer_or_refuse():
    for r in each("small"):
        v = thing(r)
        limit = refuses_or(chatkeys._limit, v)
        assert limit is None or 0 <= limit <= 10**12
        prompts = refuses_or(beside.clean_prompts, v)
        assert prompts is None or all(p.strip() for p in prompts)
        at = refuses_or(studio.due_time, word(r), 1_790_000_000)
        assert at is None or 1_790_000_000 < at <= 1_790_000_000 + 25 * 3600 + 30
        url = refuses_or(webhooks.check_url, r.choice(["http://", "https://", ""]) + word(r))
        assert url is None or urllib.parse.urlsplit(url).scheme == "https" or "http://" in url
        content = refuses_or(studio.message_content, {"role": r.choice(["user", "assistant"]), "content": thing(r)})
        assert content is None or isinstance(content, (str, list))


def test_no_text_from_outside_stops_a_reader():
    for r in each("text"):
        text = "\n".join(word(r) + r.choice([": ", "=", " : ", ""]) + word(r) for _ in range(r.randint(0, 8)))
        for reader in (ups.parse_upsc, ups.parse_apcaccess, newer.parse, release.parse):
            refuses_or(reader, text)


def test_a_model_name_is_read_the_same_whatever_its_spelling():
    for r in each("name"):
        maker, size, quant = (
            r.choice(["Qwen4", "Gemma-4", "Llama-5.1"]),
            r.choice(["7B", "35B-A3B", "120b"]),
            r.choice(["Q4_K_M", "Q8_0", "UD-Q6_K_XL"]),
        )
        name = f"{maker}-{size}-Instruct-{quant}"
        assert newer.parse(name) == newer.parse(name + ".gguf") or newer.parse(name)["family"] == newer.parse(name + ".gguf")["family"]


# ---------- the one program that runs as root ----------


def test_the_presets_file_says_what_was_asked_and_no_more(helper):  # noqa: F811
    sub, start = helper.MODELS / "sub", helper.INI.read_text()
    kept = 0
    for r in each("presets"):
        helper.INI.write_text(start)
        name = re.sub(r"[/\x00]", "", word(r))[:80] + ".gguf"
        (sub / name).write_text("x")
        pairs = [f"model={sub / name}", f"{r.choice(['ctx-size', word(r)])}={r.choice(['8192', word(r)])}"]
        try:
            helper.preset_add("new", pairs[: r.randint(1, 2)])
        except SystemExit:
            assert helper.INI.read_text() == start  # refused: not a letter changed
            continue
        finally:
            (sub / name).unlink()
        kept += 1
        now = dict(helper.ini_sections(helper.INI.read_text()))
        assert list(now) == ["*", "used", "new"] and now["new"].keys() <= {"model", "ctx-size"}
        assert now["new"]["model"] == str(sub / name)
        helper.preset_remove("new")
        assert helper.INI.read_text().strip() == start.strip()
    assert kept > ROUNDS / 10


# ---------- every address that only reads ----------


@pytest.mark.parametrize("path", sorted(actions.GET_ROUTES))
def test_an_odd_question_gets_an_answer_or_a_reason(path, machine, monkeypatch):
    def unplugged(*a, **k):
        raise OSError("no network in the tests")

    monkeypatch.setattr(socket, "create_connection", unplugged)
    known = [
        "q",
        "id",
        "name",
        "n",
        "range",
        "days",
        "f",
        "limit",
        "offset",
        "sort",
        "order",
        "type",
        "when",
        "model",
        "unit",
        "level",
        "since",
        "list",
    ]
    for i in range(12):
        r = random.Random(f"{path}-{SEED}-{i}")
        params = {k: word(r) for k in r.sample(known, r.randint(0, 6) if i else 0)}
        try:
            refuses_or(actions.GET_ROUTES[path], params)
        except Exception as e:
            pytest.fail(f"{path} with {params!r}: {type(e).__name__}: {e}")
