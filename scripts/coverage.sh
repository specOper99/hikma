#!/bin/sh
# Run the tests, measure what they reach, and fail under the floor (scripts/coverage-report.py). Needs Python 3.14.
cd "$(dirname "$0")/.." || exit 1
HIKMA_COVERAGE=$(mktemp -d) || exit 1
export HIKMA_COVERAGE
trap 'rm -rf "$HIKMA_COVERAGE"' EXIT
scripts/test.sh && python3 scripts/coverage-report.py "$HIKMA_COVERAGE" "$@"
