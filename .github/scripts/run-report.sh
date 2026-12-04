#!/usr/bin/env bash
# Run a company's report command until the report is built, one Claude run at a time, committing after each run.
# Usage: [BRANCH=analysis/issue-1] run-report.sh <company|daily|weekly> <company dir> "<label>" [<result json path>]
#   company: /company-report (monthly)  daily: /daily-report  weekly: /weekly-report
#
# A headless run often ends after the first step it finishes (a skill's completion report reads as the end of the
# turn), so this loop calls the command again until `{kind}_report.py check` says report_existing. Fresh steps are
# skipped by the command itself, so every round goes on from where the last one stopped. A round that leaves `next`
# unchanged (usage limit, a skill stopped to ask) ends the loop as a failure, except a round cut by MAX_TURNS
# (run-claude.sh exits 3): the same step gets one more round.
# A daily or weekly report needs a monthly report built once (check says next=company-report): the monthly loop
# runs first, as its own loop, because it takes many rounds whose `next` the daily/weekly check does not see.
# Needs CLAUDE_CODE_OAUTH_TOKEN and PUSH_TOKEN (each round is committed and pushed: BRANCH, default main).
set -uo pipefail

kind="$1"
dir="$2"
label="$3"
out="${4:-${RUNNER_TEMP:-/tmp}/report.json}"
here="$(cd "$(dirname "$0")" && pwd)"
max_rounds="${MAX_ROUNDS:-15}"
EXIT_MAX_TURNS=3  # run-claude.sh: the run was cut by MAX_TURNS

case "$kind" in
  company) script=company_report.py; name="企業分析レポート" ;;
  daily) script=daily_report.py; name="日次レポート" ;;
  weekly) script=weekly_report.py; name="週次レポート" ;;
  *) echo "::error::レポートの種類が不明: ${kind}（company / daily / weekly）"; exit 2 ;;
esac
command="/${kind}-report"

next_step() {
  .venv/bin/python -I "tools/report/${script}" check --company "$dir" 2>/dev/null \
    | python3 -I -c 'import json,sys; print(json.load(sys.stdin).get("next", ""))' 2>/dev/null
}

prev=""
cut=""
monthly=""
for round in $(seq 1 "$max_rounds"); do
  next="$(next_step)"
  echo "${script} check: next=${next:-（不明）}（${round} 回目）"
  if [ "$next" = "report_existing" ]; then
    echo "- ${label}: ${name}作成済み（${round} 回目の確認）" >> "${GITHUB_STEP_SUMMARY:-/dev/null}"
    exit 0
  fi
  if [ "$kind" != "company" ] && [ "$next" = "company-report" ]; then
    if [ -n "$monthly" ]; then
      echo "::error::${dir}: 月次の企業分析レポートを作った後も check が company-report を返す"
      exit 1
    fi
    monthly=1
    echo "${dir}: 月次の企業分析レポートがまだ無い。先に作る"
    bash "$here/run-report.sh" company "$dir" "${label}（先に月次）" "$out" || exit $?
    prev=""
    cut=""
    continue
  fi
  if [ -n "$prev" ] && [ "$next" = "$prev" ]; then
    echo "::error::${dir}: 前の実行で進まなかった（check の next: ${next}）。利用枠の上限か、スキルが確認待ちで止まった"
    exit 1
  fi
  status=0
  bash "$here/run-claude.sh" "${command} ${dir}" "${label}（${round} 回目・next: ${next}）" "$out" || status=$?
  bash "$here/commit-outputs.sh" "chore: ${dir} の${name}（${next}・自動実行 $(date +%F)）" \
    || echo "::warning::${dir}: コミットに失敗した"
  if [ "$status" -eq "$EXIT_MAX_TURNS" ]; then
    # Cut by MAX_TURNS: the next round may go on with the same step, but only once.
    if [ -n "$cut" ] && [ "$next" = "$cut" ]; then
      echo "::error::${dir}: ${next} が2回続けてターン上限で止まった（拒否されたツールを確かめるか MAX_TURNS を上げる）"
      exit 1
    fi
    cut="$next"
    prev=""
    continue
  fi
  [ "$status" -eq 0 ] || exit "$status"
  cut=""
  prev="$next"
done
echo "::error::${dir}: ${max_rounds} 回実行しても${name}ができなかった"
exit 1
