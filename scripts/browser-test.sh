#!/bin/sh
# The browser test in its fourteen parts at once, each with a demo and a browser of its own: about a minute.
# What each part printed is shown when all have ended.
cd "$(dirname "$0")/.." || exit 1
out=$(mktemp -d) && trap 'rm -rf "$out"' EXIT
parts="pages languages buttons tools answers chains lists access theme large rules shell narrow longer"
for p in $parts; do
  (node scripts/browser-test.mjs --only "$p" >"$out/$p" 2>&1 || touch "$out/failed") &
done
wait
for p in $parts; do cat "$out/$p"; done
[ ! -e "$out/failed" ]
