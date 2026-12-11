#!/usr/bin/env bash
#SBATCH --job-name=inpaint
#SBATCH --partition=gpu4090 
#SBATCH --nodes=1
#SBATCH --cpus-per-task=4
#SBATCH --mem=58G
#SBATCH --gres=gpu:1
#SBATCH --time=02:00:00
#SBATCH --output=Sozo-Training/outputs/logs/%x_%j.out
#SBATCH --error=Sozo-Training/outputs/logs/%x_%j.err

set -Eeuo pipefail

PROJECT_ROOT="$HOME/Sozo-Training"
cd "$PROJECT_ROOT"

INPUT_IMAGE="${INPUT_IMAGE:-slurm/experiments/inputs/image.png}"
MASK_IMAGE="${MASK_IMAGE:-slurm/experiments/inputs/mask.png}"
OUTPUT_IMAGE="${OUTPUT_IMAGE:-outputs/images/inpainted_sdxl_${SLURM_JOB_ID:-$(date +%Y%m%d_%H%M%S)}.png}"
PROMPT="${PROMPT:-create a big sofa with red color on top of the mountain, highly detailed}"
NEGATIVE_PROMPT="${NEGATIVE_PROMPT:-bad anatomy, deformed, ugly, blurry}"
DEVICE="${DEVICE:-auto}"
STEPS="${STEPS:-50}"
SEED="${SEED:-}"
STRENGTH="${STRENGTH:-0.99}"

if [[ -f venv/bin/activate ]]; then
    source venv/bin/activate
else
    echo "Virtual environment not found at $PROJECT_ROOT/venv; run setup first." >&2
    exit 1
fi

mkdir -p "$(dirname "$OUTPUT_IMAGE")"

python experiments/inpaint.py \
    --model sdxl \
    --image "$INPUT_IMAGE" \
    --mask "$MASK_IMAGE" \
    --prompt "$PROMPT" \
    --negative "$NEGATIVE_PROMPT" \
    --output "$OUTPUT_IMAGE" \
    --device "$DEVICE" \
    --steps "$STEPS" \
    ${SEED:+--seed "$SEED"} \
    --strength "$STRENGTH"
