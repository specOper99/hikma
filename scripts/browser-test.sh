#!/bin/sh
# The browser test in its five parts at once, each with a demo and a browser of its own: about a minute.
# What each part printed is shown when all have ended.
cd "$(dirname "$0")/.." || exit 1
out=$(mktemp -d) && trap 'rm -rf "$out"' EXIT
for p in pages languages buttons tools lists; do
  (node scripts/browser-test.mjs --only "$p" >"$out/$p" 2>&1 || touch "$out/failed") &
done
wait
cat "$out/pages" "$out/languages" "$out/buttons" "$out/tools" "$out/lists"
[ ! -e "$out/failed" ]
