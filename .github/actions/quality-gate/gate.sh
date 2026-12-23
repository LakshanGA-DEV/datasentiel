#!/usr/bin/env bash
# Runs `datasentinel gate` and hands the decision to GitHub.
# The exit code is the one of the command line; see sdk/README.md.
set -uo pipefail

cli="${DATASENTINEL_CLI:-$RUNNER_TEMP/datasentinel/bin/datasentinel}"
work="$(mktemp -d "$RUNNER_TEMP/quality-gate.XXXXXX")"
report="$work/report.md"
decision="$work/decision.json"

args=(gate "$DATASET" --json --report "$report" --timeout "$TIMEOUT" --source "github:${GITHUB_REPOSITORY:-local}@${GITHUB_SHA:-}")
[ -n "$FILE" ] && args+=(--file "$FILE")
[ -n "$CONTRACT" ] && args+=(--contract "$CONTRACT")
[ -n "$POLICY" ] && args+=(--policy "$POLICY")
[ -n "$REFERENCE" ] && args+=(--reference "$REFERENCE")
[ "$FAIL_ON_WARNING" = "true" ] && args+=(--fail-on-warning)

"$cli" "${args[@]}" > "$decision"
code=$?

if [ -s "$decision" ]; then
  python3 - "$decision" >> "$GITHUB_OUTPUT" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as file:
    result = json.load(file)
print(f"status={result['decision']['status']}")
print(f"score={result['decision']['quality_score']}")
print(f"analysis-id={result['analysis_id']}")
PY
fi
if [ -s "$report" ]; then
  echo "report=$report" >> "$GITHUB_OUTPUT"
  # Job summaries are limited to 1 MiB.
  head -c 900000 "$report" >> "$GITHUB_STEP_SUMMARY"
  cat "$report"
fi

case "$code" in
  0) ;;
  1) echo "::error title=Quality gate::This dataset is blocked. See the job summary." ;;
  3) echo "::error title=Quality gate::This dataset has warnings, and fail-on-warning is set." ;;
  *) echo "::error title=Quality gate::No decision was reached (exit code $code)." ;;
esac
exit "$code"
