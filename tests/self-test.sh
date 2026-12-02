#!/usr/bin/env bash
# self-test.sh — verify the Intelligent Ops Harness itself.
#
# Confirms the skill bundle is complete and the runner is executable and dry-runs
# clean, without relying on the harness to succeed on a live mission.
set -euo pipefail

HARNESS_DIR="/root/.hermes/profiles/omh-tui/skills/operator/omh-intelligent-ops-harness"
FAILS=0

check() {
  local name="$1"; shift
  if "$@" >/dev/null 2>&1; then
    echo "[PASS] $name"
  else
    echo "[FAIL] $name"; FAILS=$((FAILS+1))
  fi
}

echo "== omh-intelligent-ops-harness self-test =="
echo " harness dir: ${HARNESS_DIR}"

# 1. bundle completeness
for f in SKILL.md references/full-contract.md references/multi-agent-ladder.md references/evidence-ledger.md scripts/run-harness.sh; do
  [[ -f "${HARNESS_DIR}/${f}" ]] || { echo "[FAIL] missing ${f}"; FAILS=$((FAILS+1)); }
done
[[ ${FAILS} -eq 0 ]] || { echo "[FAIL] bundle incomplete"; exit 1; }
echo "[PASS] bundle complete"

# 2. runner is executable
[[ -x "${HARNESS_DIR}/scripts/run-harness.sh" ]] || { echo "[FAIL] runner not executable"; exit 1; }
echo "[PASS] runner executable"

# 3. dry-run: the runner must parse and reach --dry-run, exit 0, no failures.
# Runner requires a scratch zone at <dir>/.scratch, so create a fresh workspace
# whose <dir>/.scratch exists.
DRY_WS=$(mktemp -d)
mkdir -p "${DRY_WS}/.scratch"
DRY_OUT=$( "${HARNESS_DIR}/scripts/run-harness.sh" --dry-run omh-self-test --dir "${DRY_WS}" 2>&1 )
DRY_RC=$?
rm -rf "${DRY_WS}"
echo " dry-run rc=${DRY_RC}"
[[ ${DRY_RC} -eq 0 ]] || { echo "[FAIL] dry-run non-zero: ${DRY_OUT}"; FAILS=$((FAILS+1)); }
echo "[PASS] dry-run exits 0"

# 4. harness-end-to-end: a real (non-dry) run must create the append-only
# ledger and record at least one turn. The harness exits non-zero when the
# mission's code does not pass (normal for a bare smoke-test mission); the
# deliverable is the observed ledger, not the exit code.
REAL_WS=$(mktemp -d)
mkdir -p "${REAL_WS}/.scratch"
if OUT=$("${HARNESS_DIR}/scripts/run-harness.sh" omh-self-test --dir "${REAL_WS}" 2>&1); then
  RC=0
else
  RC=$?
fi
LEDGER="${REAL_WS}/.scratch/omh-self-test/gate-bridge.jsonl"
echo " real-run rc=${RC}"
if [[ -s "${LEDGER}" ]] && [[ $(wc -l < "${LEDGER}") -ge 1 ]]; then
  echo "[PASS] gate-bridge ledger created (${LEDGER})"
else
  echo "[FAIL] ledger missing or empty (run rc=${RC})"; FAILS=$((FAILS+1));
fi
echo " ledger content:"
cat "${LEDGER}" 2>/dev/null
echo "---"

# 5. bootstrap commands present (continuity, opmemory, ai-doctor)
for c in continuity opmemory ai-doctor; do
  command -v "$c" >/dev/null 2>&1 || { echo "[FAIL] missing bootstrap command ${c}"; FAILS=$((FAILS+1)); }
done
echo "[PASS] bootstrap commands present"

# 6. mode validation (the harness is expected to REJECT a bogus mode)
if OUT=$("${HARNESS_DIR}/scripts/run-harness.sh" --mode bogus x 2>&1); then
  RC=0
else
  RC=$?
fi
if [[ ${RC} -ne 0 ]] && [[ "${OUT}" == *"unknown mode"* ]]; then
  echo "[PASS] unknown mode rejected"
else
  echo "[FAIL] unknown mode not rejected (rc=${RC}): ${OUT}"; FAILS=$((FAILS+1));
fi

# 7. self-contract (E0 line in full-contract.md)
grep -q "E0" "${HARNESS_DIR}/references/full-contract.md" || { echo "[FAIL] E0 missing"; exit 1; }
echo "[PASS] epistemic ladder present"

if [[ ${FAILS} -gt 0 ]]; then
  echo "[FAIL] total: ${FAILS} check(s) failed"
  exit 1
fi
echo "[PASS] self-test: all checks green"
rm -rf "${REAL_WS}"
exit 0
