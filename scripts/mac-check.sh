#!/bin/bash
# orvix local: Mac check (Apple Silicon).
#
# Builds the engine's Python environment the way the app will (uv sync), finds an MLX
# chat model already on this Mac (nothing is downloaded), runs every test (unit tests +
# live edge cases against the real engine and model) and writes a report to send back.
# It installs nothing system-wide, except uv if it is missing and you say yes.
#
#   ./scripts/mac-check.sh                    (from the repo folder; takes ~5-10 min)
#
# Where it looks for models: the Hugging Face cache (~/.cache/huggingface/hub, or
# $HF_HUB_CACHE / $HF_HOME), LM Studio (~/.lmstudio/models, ~/.cache/lm-studio/models) and
# any other folder Spotlight indexes. Ollama and GGUF models are listed but cannot be used:
# MLX needs a folder with config.json + model*.safetensors.
#
# Options (environment variables):
#   ORVIX_MODEL_PATH=/path/to/model-or-folder  look only here instead
#   ORVIX_CHECK_DIR=~/.cache/orvix-mac-check   where runs and reports are kept
#
# Delete ORVIX_CHECK_DIR to remove everything this script made (models are only linked).

set -u -o pipefail

REPO="$(cd "$(dirname "$0")/.." && pwd)"
ENGINE="$REPO/engine"
PY="$ENGINE/.venv/bin/python"
CHECK_DIR="${ORVIX_CHECK_DIR:-$HOME/.cache/orvix-mac-check}"
RUN="$CHECK_DIR/run-$(date +%Y%m%d-%H%M%S)"
REPORT="$RUN/report.txt"
STEPS="$RUN/steps.txt"
FAIL_LOG=""
START=$(date +%s)

mkdir -p "$RUN/models" && : > "$STEPS"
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
    if [ -s "$RUN/model.txt" ]; then
      echo
      echo "--- model search"
      cat "$RUN/model.txt"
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
[ "${free_gb:-0}" -ge 2 ] || fatal disk "only ${free_gb} GB free; needs 2 GB for the Python environment"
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
say "4/5 Looking for an MLX chat model already on this Mac (nothing is downloaded)"
if "$PY" - "$RUN/model-choice.txt" > "$RUN/model.txt" 2>&1 <<'PY'; then
import importlib.util
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import mlx.core as mx
from mlx_lm.utils import MODEL_REMAPPING

home = Path.home()
hf_home = Path(os.environ.get("HF_HOME") or home / ".cache" / "huggingface")
explicit = os.environ.get("ORVIX_MODEL_PATH")
roots = (
    [Path(explicit).expanduser()]
    if explicit
    else [
        Path(os.environ.get("HF_HUB_CACHE") or hf_home / "hub"),
        home / ".lmstudio" / "models",
        home / ".cache" / "lm-studio" / "models",
    ]
)
usable = mx.device_info().get("max_recommended_working_set_size", 0) / 2**30
OVERHEAD = 1.5  # GB for KV cache and runtime, the same margin the model manager will use


def spotlight(ext: str) -> list[Path]:
    """Files with this extension anywhere Spotlight indexes (it skips hidden folders)."""
    query = f"kMDItemFSName == '*.{ext}'"
    out = subprocess.run(["mdfind", query], capture_output=True, text=True).stdout
    return [Path(line) for line in out.splitlines()]


def other_formats() -> list[str]:
    """Models on this Mac that MLX cannot load, so the report says why they were not used."""
    ollama = Path(os.environ.get("OLLAMA_MODELS") or home / ".ollama" / "models") / "manifests"
    tags = [m for m in ollama.glob("*/*/*/*") if m.is_file() and not m.name.startswith(".")]
    ggufs = {f for r in roots for f in r.rglob("*.gguf")} | set(spotlight("gguf"))
    return [f"Ollama  {m.parent.name}:{m.name}" for m in sorted(tags)] + [
        f"GGUF    {f}" for f in sorted(ggufs)
    ]


def model_dirs(root: Path):
    """Folders holding config.json + model*.safetensors, up to 6 levels down."""
    for dirpath, dirnames, filenames in os.walk(root):
        here = Path(dirpath)
        if len(here.relative_to(root).parts) >= 6:
            dirnames.clear()
        if "config.json" in filenames and any(
            f.startswith("model") and f.endswith(".safetensors") for f in filenames
        ):
            dirnames.clear()
            yield here


def model_id(d: Path) -> str:
    for part in d.parts:  # Hugging Face cache: .../models--<org>--<name>/snapshots/<rev>
        if part.startswith("models--"):
            name = part.removeprefix("models--").replace("--", "/", 1)
            break
    else:  # LM Studio and similar: .../<org>/<name>
        name = f"{d.parent.name}/{d.name}"
    org, _, rest = name.partition("/")
    clean = [re.sub(r"[^A-Za-z0-9._-]+", "-", x).replace("__", "_") for x in (org, rest)]
    return "/".join(clean)


def problem(d: Path, mid: str, size: float) -> str:
    config = json.loads((d / "config.json").read_text())
    mtype = str(config.get("model_type", ""))
    mapped = MODEL_REMAPPING.get(mtype, mtype)
    try:
        supported = bool(mapped) and importlib.util.find_spec(f"mlx_lm.models.{mapped}") is not None
    except (ImportError, ValueError):
        supported = False
    if not supported:
        return f"model type {mtype!r} is not supported by mlx-lm"
    index = d / "model.safetensors.index.json"
    if index.exists():
        shards = set(json.loads(index.read_text())["weight_map"].values())
        if not all((d / s).exists() for s in shards):
            return "incomplete download (weight files missing)"
    tok = d / "tokenizer_config.json"
    has_template = (d / "chat_template.jinja").exists() or (d / "chat_template.json").exists()
    if not has_template and tok.exists():
        has_template = "chat_template" in json.loads(tok.read_text())
    if not has_template:
        return "no chat template (not a chat model)"
    if re.search(r"embed|rerank|whisper", mid, re.IGNORECASE):
        return "embedding / reranker / speech model, not a chat model"
    if size + OVERHEAD >= usable:
        return f"too big: {size:.1f} GB + {OVERHEAD} GB > {usable:.1f} GB usable on this Mac"
    return ""


print("searched:  " + ", ".join(f"{r}{'' if r.exists() else ' (missing)'}" for r in roots))
if not explicit:
    extra = {f.parent for f in spotlight("safetensors") if f.name.startswith("model")}
    # os.path.isfile, not Path.is_file: it is False, not an error, where macOS denies access
    roots += sorted(d for d in extra if os.path.isfile(d / "config.json"))
    print("           + every folder Spotlight indexes")
found: dict[str, tuple[Path, float, str]] = {}
for root in roots:
    if not root.exists():
        continue
    for d in model_dirs(root):
        mid = model_id(d)
        size = sum(f.stat().st_size for f in d.glob("model*.safetensors") if f.exists()) / 2**30
        try:
            issue = problem(d, mid, size)
        except Exception as e:  # unreadable or odd config: report it, keep looking
            issue = f"could not read it ({type(e).__name__}: {e})"
        if mid not in found or (found[mid][2] and not issue):
            found[mid] = (d, size, issue)

# Smallest usable model first (fastest run), but models under 1 GB last: they are often too
# weak for the checks that need a sensible answer.
usable_models = sorted(
    (m for m, (_, _, issue) in found.items() if not issue),
    key=lambda m: (found[m][1] < 1.0, found[m][1]),
)
chosen = usable_models[0] if usable_models else None
print(f"found:     {len(found)} model folder(s), {len(usable_models)} usable")
for mid, (d, size, issue) in sorted(found.items()):
    mark = "->" if mid == chosen else "  "
    print(f"  {mark} {mid:<50} {size:5.1f} GB  {issue or ('CHOSEN' if mid == chosen else 'ok')}")
if chosen is None:
    others = other_formats()
    print(f"other:     {len(others)} model(s) in a format MLX cannot load (Ollama / GGUF)")
    for line in others:
        print(f"     {line}")
    sys.exit(1)
d, size, _ = found[chosen]
Path(sys.argv[1]).write_text(f"{chosen}\t{size:.1f} GB\t{d}")
PY
  cat "$RUN/model.txt"
  MODEL=$(cut -f1 "$RUN/model-choice.txt")
  MODEL_PATH=$(cut -f3- "$RUN/model-choice.txt")
  ln -s "$MODEL_PATH" "$RUN/models/$(echo "$MODEL" | sed 's#/#__#')"
  step PASS model "$MODEL ($(cut -f2 "$RUN/model-choice.txt"))"
else
  cat "$RUN/model.txt"
  echo "To get one (2.3 GB), run this and then start the check again:"
  echo "  '$ENGINE/.venv/bin/hf' download mlx-community/Qwen3-4B-4bit"
  fatal model "no usable MLX chat model found (Ollama and GGUF models do not work with MLX); download mlx-community/Qwen3-4B-4bit or set ORVIX_MODEL_PATH"
fi

# --------------------------------------------------------------------------- 5. tests
say "5/5 Running the tests: unit tests, then live checks on the real engine (~5-10 min)"
(
  cd "$ENGINE" &&
    ORVIX_CHECK_MODEL="$MODEL" ORVIX_CHECK_MODELS_DIR="$RUN/models" ORVIX_CHECK_DATA="$RUN/data" \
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
