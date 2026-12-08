#!/bin/bash
# orvix local: Mac check (Apple Silicon).
#
# Builds the engine's Python environment the way the app will (uv sync), downloads a
# small MLX model, runs every test (unit tests + live edge cases against the real engine
# and model) and writes a report to send back. It installs nothing system-wide, except
# uv if it is missing and you say yes.
#
#   ./scripts/mac-check.sh                    (from the repo folder; takes ~10 min the first time)
#
# Options (environment variables):
#   ORVIX_MODEL=mlx-community/Qwen3-4B-4bit   MLX model from Hugging Face to test with
#   ORVIX_CHECK_DIR=~/.cache/orvix-mac-check  where the model, runs and reports are kept
#
# Re-runs reuse the downloaded model. Delete ORVIX_CHECK_DIR to remove everything.

set -u -o pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
ENGINE="$REPO/engine"
PY="$ENGINE/.venv/bin/python"
MODEL="${ORVIX_MODEL:-mlx-community/Qwen3-4B-4bit}"
CHECK_DIR="${ORVIX_CHECK_DIR:-$HOME/.cache/orvix-mac-check}"
MODELS="$CHECK_DIR/models"
MODEL_DIR="$MODELS/$(echo "$MODEL" | sed 's#/#__#')"
RUN="$CHECK_DIR/run-$(date +%Y%m%d-%H%M%S)"
REPORT="$RUN/report.txt"
STEPS="$RUN/steps.txt"
FAIL_LOG=""
START=$(date +%s)

mkdir -p "$RUN" "$MODELS" && : > "$STEPS"
exec > >(tee "$RUN/console.log") 2>&1

say() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
step() { # STATUS NAME DETAIL
  printf '%-5s %-10s %s\n' "$1" "$2" "$3" >> "$STEPS"
  printf '    [%s] %s: %s\n' "$1" "$2" "$3"
}
fatal() { step FAIL "$1" "$2"; exit 1; } # the EXIT trap still writes the report

build_report() {
  trap - EXIT
  {
    echo "===== ORVIX MAC CHECK REPORT ====="
    echo "date: $(date '+%Y-%m-%d %H:%M %Z')   took: $(($(date +%s) - START)) s"
    echo
    echo "--- machine"
    cat "$RUN/machine.txt" 2>/dev/null
    if [ -s "$RUN/mlx.txt" ]; then
      echo
      echo "--- python / mlx"
      cat "$RUN/mlx.txt"
    fi
    echo
    echo "--- setup"
    cat "$STEPS"
    if [ -n "$FAIL_LOG" ] && [ -f "$FAIL_LOG" ]; then
      echo
      echo "--- output of the failed step (last 30 lines)"
      tail -30 "$FAIL_LOG"
    fi
    if [ -f "$RUN/junit.xml" ] && [ -x "$PY" ]; then
      echo
      "$PY" - "$RUN/junit.xml" <<'PY'
import sys
import xml.etree.ElementTree as ET

root = ET.parse(sys.argv[1]).getroot()
suite = root if root.tag == "testsuite" else root.find("testsuite")
counts: dict[str, int] = {}
lines: list[str] = []
details: list[str] = []
for tc in suite.iter("testcase"):
    name = tc.get("classname", "").split(".")[-1] + "::" + tc.get("name", "")
    status, el = "PASS", None
    for tag, label in (("failure", "FAIL"), ("error", "ERROR"), ("skipped", "SKIP")):
        if (found := tc.find(tag)) is not None:
            status, el = label, found
            break
    counts[status] = counts.get(status, 0) + 1
    lines.append(f"{status:<5} {name:<60} {float(tc.get('time') or 0):6.1f}s")
    props = [f"{p.get('name')}={(p.get('value') or '')[:90]}" for p in tc.iter("property")]
    if props:
        lines.append("      " + " | ".join(props).replace("\n", " "))
    if el is not None and status != "PASS":
        message = (el.get("message") or "").strip().splitlines()
        lines.append("      cause: " + (message[0][:300] if message else "?"))
        if status != "SKIP":
            trace = (el.text or "").strip().splitlines()[-30:]
            details.append(f"\n[{name}]\n" + "\n".join(trace))
summary = ", ".join(f"{n} {s.lower()}" for s, n in sorted(counts.items()))
print(f"--- tests: {summary} (pytest took {float(suite.get('time') or 0):.0f} s)")
print("\n".join(lines))
if details:
    print("\n--- failure details (last lines of each traceback)")
    print("\n".join(details))
PY
    fi
    for f in "$RUN"/data/engine-*.stderr.log; do
      if [ -f "$f" ] && grep -q Traceback "$f"; then
        echo
        echo "--- engine errors in $(basename "$f") (last 40 lines)"
        tail -40 "$f"
      fi
    done
    echo
    echo "===== END OF REPORT ====="
  } 2>&1 | sed "s#$HOME#~#g" > "$REPORT"

  echo
  cat "$REPORT"
  local copied=""
  pbcopy < "$REPORT" 2>/dev/null && copied=" and copied to the clipboard"
  printf '\nReport saved to %s%s.\nPaste it back to whoever sent you this script.\n' "$REPORT" "$copied"
}
trap build_report EXIT

# --------------------------------------------------------------------------- 1. this Mac
say "1/5 Checking this Mac"
{
  echo "macOS:     $(sw_vers -productVersion 2>/dev/null) ($(sw_vers -buildVersion 2>/dev/null))"
  echo "chip:      $(sysctl -n machdep.cpu.brand_string 2>/dev/null)"
  echo "memory:    $(($(sysctl -n hw.memsize 2>/dev/null || echo 0) / 1073741824)) GB"
  echo "cores:     $(sysctl -n hw.perflevel0.physicalcpu 2>/dev/null || echo ?) performance + $(sysctl -n hw.perflevel1.physicalcpu 2>/dev/null || echo ?) efficiency"
  echo "arch:      $(uname -m) (rosetta: $(sysctl -n sysctl.proc_translated 2>/dev/null || echo 0))"
  echo "free disk: $(df -g "$CHECK_DIR" 2>/dev/null | awk 'NR==2 {print $4}') GB"
  echo "power:     $(pmset -g batt 2>/dev/null | head -1 | sed "s/.*'\(.*\)'.*/\1/")"
  echo "low power: $(pmset -g 2>/dev/null | awk '/lowpowermode/ {print $2}')"
  echo "thermal:   $(pmset -g therm 2>/dev/null | grep -iE 'warning|limit' | tr -s ' \n' ' ')"
  echo "repo:      $(git -C "$REPO" rev-parse --short HEAD 2>/dev/null)$(git -C "$REPO" status --porcelain 2>/dev/null | grep -q . && echo ' (with local changes)')"
  echo "model:     $MODEL"
} > "$RUN/machine.txt"
cat "$RUN/machine.txt"

[ "$(uname -s)" = Darwin ] || fatal platform "this is not macOS ($(uname -s))"
[ "$(sysctl -n sysctl.proc_translated 2>/dev/null || echo 0)" = 0 ] ||
  fatal platform "Terminal runs under Rosetta: Get Info on Terminal, untick 'Open using Rosetta', reopen it"
[ "$(uname -m)" = arm64 ] || fatal platform "not an Apple Silicon Mac (uname -m = $(uname -m))"
step PASS platform "$(sysctl -n machdep.cpu.brand_string), $(($(sysctl -n hw.memsize) / 1073741824)) GB"

if pmset -g batt 2>/dev/null | grep -q "AC Power"; then
  step PASS power "on AC power"
else
  step WARN power "on battery: speeds will be lower than on AC"
fi

free_gb=$(df -g "$CHECK_DIR" | awk 'NR==2 {print $4}')
[ "${free_gb:-0}" -ge 6 ] || fatal disk "only ${free_gb} GB free; needs 6 GB (model ~2.3 GB + Python env)"
step PASS disk "$free_gb GB free"

[ -x "$HOME/.local/bin/uv" ] && export PATH="$HOME/.local/bin:$PATH"
if ! command -v uv > /dev/null 2>&1; then
  answer=n
  if [ -t 0 ]; then
    printf 'uv (the Python package manager from astral.sh) is not installed. Install it now? [y/N] '
    read -r answer
  fi
  case "$answer" in
    y | Y | yes) curl -LsSf https://astral.sh/uv/install.sh | sh && export PATH="$HOME/.local/bin:$PATH" ;;
  esac
fi
command -v uv > /dev/null 2>&1 ||
  fatal uv "uv is not installed: see https://docs.astral.sh/uv/getting-started/installation/"
step PASS uv "$(uv --version)"

# --------------------------------------------------------------------------- 2. python env
say "2/5 Building the engine's Python environment (uv sync --frozen)"
t=$(date +%s)
if (cd "$ENGINE" && uv sync --frozen) 2>&1 | tee "$RUN/uv-sync.log"; then
  step PASS uv-sync "$(($(date +%s) - t)) s"
else
  FAIL_LOG="$RUN/uv-sync.log"
  fatal uv-sync "uv sync failed"
fi

# --------------------------------------------------------------------------- 3. mlx / metal
say "3/5 Checking Python, MLX and the GPU"
if "$PY" - > "$RUN/mlx.txt" 2>&1 <<'PY'; then
import importlib.metadata as md
import platform
import sqlite3

print(f"python:    {platform.python_version()} ({platform.machine()})")
print(f"sqlite:    {sqlite3.sqlite_version}")
print("packages:  " + ", ".join(f"{p} {md.version(p)}" for p in ("mlx", "mlx-lm", "fastapi", "uvicorn")))
import mlx.core as mx

info = mx.device_info()
gb = 2**30
print(f"device:    {mx.default_device()} {info.get('device_name', '?')} ({info.get('architecture', '?')})")
print(
    f"gpu mem:   {info.get('memory_size', 0) / gb:.1f} GB total, "
    f"{info.get('max_recommended_working_set_size', 0) / gb:.1f} GB recommended max for MLX"
)
x = mx.ones((512, 512)) @ mx.ones((512, 512))
mx.eval(x)
assert float(x[0, 0]) == 512.0, "wrong matmul result"
print("gpu test:  matmul ok")
PY
  cat "$RUN/mlx.txt"
  step PASS mlx "$(grep '^device:' "$RUN/mlx.txt" | cut -c12-)"
else
  cat "$RUN/mlx.txt"
  FAIL_LOG="$RUN/mlx.txt"
  fatal mlx "MLX or Metal does not work (see output)"
fi

# --------------------------------------------------------------------------- 4. model
say "4/5 Getting the model $MODEL (about 2.3 GB, downloaded once)"
if [ -f "$MODEL_DIR/.complete" ]; then
  step PASS model "already downloaded ($(du -sh "$MODEL_DIR" | cut -f1))"
else
  t=$(date +%s)
  if "$PY" - "$MODEL" "$MODEL_DIR" <<'PY'; then
import sys

from huggingface_hub import snapshot_download

patterns = ["*.safetensors", "*.json", "tokenizer*", "*.jinja", "*.txt"]
snapshot_download(sys.argv[1], local_dir=sys.argv[2], allow_patterns=patterns)
PY
    touch "$MODEL_DIR/.complete"
    step PASS model "downloaded $(du -sh "$MODEL_DIR" | cut -f1) in $(($(date +%s) - t)) s"
  else
    fatal model "download failed (network down? wrong model name?)"
  fi
fi
"$PY" - "$MODEL_DIR" > "$RUN/fit.txt" 2>&1 <<'PY'
import sys
from pathlib import Path

import mlx.core as mx

weights = sum(f.stat().st_size for f in Path(sys.argv[1]).glob("*.safetensors")) / 2**30
usable = mx.device_info().get("max_recommended_working_set_size", 0) / 2**30
need = weights + 1.5  # + KV cache and runtime overhead, as the model manager will check
verdict = "fits" if need < usable else "TOO BIG"
print(f"{verdict}: weights {weights:.1f} GB + 1.5 GB overhead vs {usable:.1f} GB usable")
PY
fit=$(tail -1 "$RUN/fit.txt")
case "$fit" in fits*) step PASS ram-fit "$fit" ;; *) step WARN ram-fit "$fit" ;; esac

# --------------------------------------------------------------------------- 5. tests
say "5/5 Running the tests: unit tests, then live checks on the real engine (~5-10 min)"
(
  cd "$ENGINE" &&
    ORVIX_CHECK_MODEL="$MODEL" ORVIX_CHECK_MODELS_DIR="$MODELS" ORVIX_CHECK_DATA="$RUN/data" \
      "$PY" -m pytest -v --tb=short -p no:cacheprovider \
      -o junit_family=xunit1 --junitxml="$RUN/junit.xml"
) 2>&1 | tee "$RUN/pytest.log"
status=$?
case $status in
  0) step PASS tests "all passed" ;;
  1) step FAIL tests "some tests failed (see below)" ;;
  *)
    FAIL_LOG="$RUN/pytest.log"
    step FAIL tests "pytest could not run (exit $status)"
    ;;
esac
