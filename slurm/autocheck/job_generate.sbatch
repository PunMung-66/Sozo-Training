#!/usr/bin/env bash
#SBATCH --job-name=autocheck-generate
#SBATCH --partition=gpu4090
#SBATCH --nodes=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=58G
#SBATCH --gres=gpu:1
#SBATCH --time=03:00:00
#SBATCH --output=outputs/logs/%x_%j.out
#SBATCH --error=outputs/logs/%x_%j.err

# autocheck step 1 on a GPU: SDXL + the run's adapter -> images + images.json
# Submitted by ansible/slurm6_autocheck_run.yml (sozo_ctl -> autocheck), from the Sozo-Training folder.
# By hand, from ~/Sozo-Training:
#   mkdir -p outputs/logs && AUTOCHECK_RUN=japandi_run01 sbatch slurm/autocheck/job_generate.sbatch
# Settings (environment variables):
#   AUTOCHECK_RUN      run name = file in autocheck/configs/runs/ (required)
#   AUTOCHECK_QUICK    1 = first seed only
#   AUTOCHECK_HOLDOUT  1 = holdout prompts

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

ARGS=()
[[ "${AUTOCHECK_QUICK:-0}" == "1" ]] && ARGS+=(--quick)
[[ "${AUTOCHECK_HOLDOUT:-0}" == "1" ]] && ARGS+=(--holdout)

echo "autocheck generate ${AUTOCHECK_RUN} ${ARGS[*]+${ARGS[*]}} on $(hostname), job ${SLURM_JOB_ID:-local}"
command -v nvidia-smi >/dev/null && nvidia-smi --query-gpu=name,memory.total --format=csv,noheader || true

python -m autocheck generate "$AUTOCHECK_RUN" ${ARGS[@]+"${ARGS[@]}"}
