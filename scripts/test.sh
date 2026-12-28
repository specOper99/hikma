#!/bin/sh
# The Python tests in four processes at once. Each has its own settings and data folder (tests/conftest.py).
cd "$(dirname "$0")/.." || exit 1
logs=$(mktemp -d) || exit 1
trap 'rm -rf "$logs"' EXIT
i=0
for f in tests/test_*.py; do
  i=$((i + 1))
  echo "$f" >>"$logs/part$((i % 4))"
done
pids=""
for n in 0 1 2 3; do
  # shellcheck disable=SC2046 # the names of the test files, one word each
  python3 -m pytest -q "$@" $(cat "$logs/part$n") >"$logs/out$n" 2>&1 &
  pids="$pids $!"
done
bad=0
for p in $pids; do wait "$p" || bad=1; done
for n in 0 1 2 3; do
  if [ $bad = 1 ]; then grep -v '^\.*  *\[' "$logs/out$n"; else tail -n 1 "$logs/out$n"; fi
done
exit $bad
