#!/usr/bin/env python3
"""List the phrases of the interface, for translators.

    python3 scripts/i18n-keys.py            phrases found in the code, by file (JSON)
    python3 scripts/i18n-keys.py ar         only those the Arabic file (static/js/i18n/ar.js) does not have yet

The interface is written in English and translated in the browser (see static/js/i18n.js). This script reads the
JavaScript and lists what can reach the page: text in templates, a few attributes, and strings that look like
phrases. It is a helper, not a parser: `{?}` marks a changing part whose kind it cannot know. In a language file,
write a number as {0}, {1}… and a name as {a}, {b}… To see what a page really showed without a translation, run
`hikmaUntranslated()` in the browser console.
"""

import json
import re
import sys
from pathlib import Path

JS = Path(__file__).resolve().parents[1] / "src/hikma/static/js"
EXPR = "\x00"
NOT_TEXT = re.compile(
    r"^(class|id|n|href|type|role|key|name|viewBox|d|points|fill|stroke|target|rel|cls|icon|value|for|src|style|width|height|"
    r"span|rows|min|max|step|pattern|autocomplete|inputmode|method|datetime|lang|dir|translate|slot|as|crossorigin|k|"
    r"preserveAspectRatio|vector-effect|stroke-width|transform|x|y|cx|cy|r|rx|unit|aria-(?!label$)[\w-]+|data-[\w-]+)$"
)
NUM = re.compile(r"\d+(?:[.,:]\d+)*")


def scan(src: str):  # noqa: C901 - a small reader of JavaScript, clearer in one piece
    """Yield ("html", chunks) for html`…` templates and ("str", text) for other string literals."""
    i, n = 0, len(src)

    def template(start: int):
        """Read a template literal that starts after its backtick. Returns (chunks, end)."""
        chunks, buf, j = [], [], start
        while j < n:
            c = src[j]
            if c == "\\":
                buf.append(src[j : j + 2])
                j += 2
            elif c == "`":
                chunks.append("".join(buf))
                return chunks, j + 1
            elif src.startswith("${", j):
                chunks.append("".join(buf))
                buf = []
                j = code(j + 2, "}")
            else:
                buf.append(c)
                j += 1
        return chunks, n

    def code(j: int, until: str | None) -> int:
        depth = 0
        while j < n:
            c = src[j]
            if until and c == until and depth == 0:
                return j + 1
            if c in "{(":
                depth += 1
            elif c in "})":
                depth -= 1
            if src.startswith("//", j):
                j = src.find("\n", j)
                j = n if j < 0 else j
            elif src.startswith("/*", j):
                j = src.find("*/", j) + 2
            elif c in "\"'":
                k = j + 1
                while k < n and src[k] != c:
                    k += 2 if src[k] == "\\" else 1
                found.append(("str", src[j + 1 : k]))
                j = k + 1
            elif c == "`":
                tagged = src[max(0, j - 4) : j] == "html"
                chunks, j = template(j + 1)
                found.append(("html", chunks) if tagged else ("str", "{?}".join(chunks)))
            else:
                j += 1
        return n

    found: list = []
    code(i, None)
    return found


def phrase(s: str) -> str | None:
    s = re.sub(r"\s+", " ", s.replace("\\n", " ")).strip()
    return s if re.search(r"[A-Za-z]{2}", s) else None


def from_html(chunks: list[str]) -> set[str]:
    out: set[str] = set()
    text = re.sub(r"<[^<>]*>", lambda m: tags(m.group(0), out) or EXPR, EXPR.join(chunks))
    out.update(p for p in (phrase(x) for x in text.split(EXPR)) if p)
    return out


def tags(tag: str, out: set[str]) -> None:
    for name, value in re.findall(r'([\w-]+)="([^"]*)"', tag):
        if not NOT_TEXT.match(name) and EXPR not in value and phrase(value):
            out.add(phrase(value))


def looks_like_text(s: str) -> bool:
    if not phrase(s) or len(s) > 400 or re.search(r"[<>{}=]|^[./#\[]|/api|\.js$|^\w+://", s.replace("{?}", "")):
        return False
    return bool(re.match(r"[A-Z][a-z]", s) or re.fullmatch(r"[A-Za-z’'.,:!?()%·–-]+( [A-Za-z0-9’'.,:!?()%·–{}?-]+)+", s))


def numbered(key: str) -> str:
    """Write the numbers of a phrase the way the browser looks them up: {0}, {1}… in order."""
    count = iter(range(99))
    return NUM.sub(lambda _: f"{{{next(count)}}}", key)


def keys() -> dict[str, list[str]]:
    by_file = {}
    for f in sorted(JS.rglob("*.js")):
        if f.parent.name in ("i18n",) or f.name in ("preact.js", "i18n.js"):
            continue
        found = set()
        for kind, v in scan(f.read_text()):
            if kind == "html":
                found |= from_html(v)
            elif looks_like_text(v):
                found.add(phrase(v))
        by_file[str(f.relative_to(JS))] = sorted(k if "{?}" in k else numbered(k) for k in found)
    return by_file


if __name__ == "__main__":
    found = keys()
    if len(sys.argv) > 1:
        text = (JS / "i18n" / f"{sys.argv[1]}.js").read_text()
        have = set(json.loads("[" + ",".join(re.findall(r'^\s*("(?:[^"\\]|\\.)*"):', text, re.M)) + "]"))
        found = {f: [k for k in ks if k not in have and "{?}" not in k] for f, ks in found.items()}
        found = {f: ks for f, ks in found.items() if ks}
    print(json.dumps(found, ensure_ascii=False, indent=1))
