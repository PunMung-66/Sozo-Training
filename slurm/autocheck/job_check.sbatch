#!/usr/bin/env bash
#SBATCH --job-name=autocheck-check
#SBATCH --partition=gpu4090
#SBATCH --nodes=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=32G
#SBATCH --gres=gpu:1
#SBATCH --time=03:00:00
#SBATCH --output=outputs/logs/%x_%j.out
#SBATCH --error=outputs/logs/%x_%j.err

# autocheck steps 2 + 3 on a GPU: start a private Ollama server, check the run with Qwen,
# write scores.json and review.html, stop Ollama.
# Submitted by ansible/slurm6_autocheck_run.yml (sozo_ctl -> autocheck), from the Sozo-Training folder.
# By hand, from ~/Sozo-Training:
#   mkdir -p outputs/logs && AUTOCHECK_RUN=japandi_run01 sbatch slurm/autocheck/job_check.sbatch
# Settings (environment variables):
#   AUTOCHECK_RUN      run name (required)
#   AUTOCHECK_HOLDOUT  1 = the run's holdout folder
#   AUTOCHECK_LIMIT    only the first N images (quick try)
#   AUTOCHECK_BACKEND  fake = no Qwen (tests the job itself)
#   OLLAMA_BIN         default ~/.local/bin/ollama   (installed by slurm5_autocheck_setup.yml)
#   OLLAMA_MODELS      default ~/.ollama/models

set -Eeuo pipefail

PROJECT_ROOT="${PROJECT_ROOT:-$HOME/Sozo-Training}"
cd "$PROJECT_ROOT"
: "${AUTOCHECK_RUN:?Set AUTOCHECK_RUN to a run name in autocheck/configs/runs/}"

if [[ -f venv/bin/activate ]]; then
    source venv/bin/activate
else
    echo "Virtual environment not found at $PROJECT_ROOT/venv; run setup first." >&2
    exit 1
fi

CHECK_ARGS=()
REPORT_ARGS=()
if [[ "${AUTOCHECK_HOLDOUT:-0}" == "1" ]]; then
    CHECK_ARGS+=(--holdout)
    REPORT_ARGS+=(--holdout)
fi
[[ -n "${AUTOCHECK_LIMIT:-}" ]] && CHECK_ARGS+=(--limit "$AUTOCHECK_LIMIT")
mkdir -p outputs/logs

if [[ "${AUTOCHECK_BACKEND:-ollama}" == "fake" ]]; then
    CHECK_ARGS+=(--backend fake)
else
    OLLAMA_BIN="${OLLAMA_BIN:-$HOME/.local/bin/ollama}"
    export OLLAMA_MODELS="${OLLAMA_MODELS:-$HOME/.ollama/models}"
    if [[ ! -x "$OLLAMA_BIN" ]]; then
        echo "Ollama not found at $OLLAMA_BIN. Run 'autocheck-setup' in sozo_ctl first." >&2
        exit 1
    fi
    # one port per job, so two jobs on the same node do not share a server
    PORT=$(( 20000 + ${SLURM_JOB_ID:-$$} % 20000 ))
    export OLLAMA_HOST="127.0.0.1:${PORT}"
    OLLAMA_LOG="outputs/logs/ollama_${SLURM_JOB_ID:-$$}.log"
    "$OLLAMA_BIN" serve > "$OLLAMA_LOG" 2>&1 &
    OLLAMA_PID=$!
    trap 'kill "$OLLAMA_PID" 2>/dev/null || true; wait "$OLLAMA_PID" 2>/dev/null || true' EXIT

    for _ in $(seq 1 60); do
        curl -sf "http://${OLLAMA_HOST}/api/version" >/dev/null 2>&1 && break
        kill -0 "$OLLAMA_PID" 2>/dev/null || break
        sleep 2
    done
    if ! curl -sf "http://${OLLAMA_HOST}/api/version" >/dev/null 2>&1; then
        echo "Ollama did not start. Last lines of $OLLAMA_LOG:" >&2
        tail -n 20 "$OLLAMA_LOG" >&2 || true
        exit 1
    fi
    echo "Ollama $("$OLLAMA_BIN" --version 2>/dev/null | tail -n 1) on ${OLLAMA_HOST}, models in ${OLLAMA_MODELS}"
    CHECK_ARGS+=(--ollama-host "http://${OLLAMA_HOST}")
fi

echo "autocheck check ${AUTOCHECK_RUN} on $(hostname), job ${SLURM_JOB_ID:-local}"
command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=name,memory.total --format=csv,noheader || true

python -m autocheck check "$AUTOCHECK_RUN" ${CHECK_ARGS[@]+"${CHECK_ARGS[@]}"}
python -m autocheck report "$AUTOCHECK_RUN" ${REPORT_ARGS[@]+"${REPORT_ARGS[@]}"}
