#!/usr/bin/env bash
# Run with: bash slurm/experiments/run_kandinsky_1024p.sh
set -Eeuo pipefail

PROJECT_ROOT="$HOME/Sozo-Training"
cd "$PROJECT_ROOT"

MODEL="kandinsky"
MANIFEST="slurm/experiments/inputs/manifest_1024p.json"
SBATCH_FILE="slurm/experiments/job_kandinsky.sbatch"
OUTPUT_DIR="outputs/images/kandinsky_1024p"

[[ -f "$MANIFEST" ]]    || { echo "Manifest not found: $MANIFEST" >&2; exit 1; }
[[ -f "$SBATCH_FILE" ]] || { echo "Sbatch file not found: $SBATCH_FILE" >&2; exit 1; }

mkdir -p "$OUTPUT_DIR" outputs/logs

# One tab-separated line per entry: id, level, image, mask, prompt
ENTRIES="$(python3 - "$MANIFEST" <<'PY'
import json, sys
with open(sys.argv[1]) as f:
    for job in json.load(f):
        print("\t".join([
            str(job["id"]), job["level"], job["image"], job["mask"], job["prompt"]
        ]))
PY
)"

while IFS=$'\t' read -r ID LEVEL IMAGE MASK PROMPT; do
    OUTPUT_IMAGE="$OUTPUT_DIR/${ID}_${LEVEL}.png"
    echo "Submitting $MODEL job $ID ($LEVEL) -> $OUTPUT_IMAGE"

    INPUT_IMAGE="$IMAGE" MASK_IMAGE="$MASK" OUTPUT_IMAGE="$OUTPUT_IMAGE" PROMPT="$PROMPT" \
        bash ansible/hooks/run_with_notify.sh "$SBATCH_FILE" \
            --chdir="$HOME" --job-name="${MODEL}-$ID" --export=ALL
done <<< "$ENTRIES"