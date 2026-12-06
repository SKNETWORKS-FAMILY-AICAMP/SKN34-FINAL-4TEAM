#!/bin/sh
# Run on the Docker host, before stopping any service. stdout is a Compose env file.
set -eu
: "${1:?usage: prepare_feedback_multi_release.sh DOWNLOAD_DIRECTORY}"
scripts=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
HF_MODEL_REPO=anstjdghdyd/storyfork-comment-feedback-onnx
HF_MODEL_COMMIT=795bb53d984db50eb2f0575bedf102711b147653
volumes=$("${PYTHON:-python3}" "$scripts/stage_feedback_models.py" "$HF_MODEL_REPO" "$HF_MODEL_COMMIT" "$1" --multi --helper-image "${FEEDBACK_HELPER_IMAGE:-busybox:1.37}")
printf '%s\n' "$volumes" 'FEEDBACK_THRESHOLD=0.50'
