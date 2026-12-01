#!/bin/sh
# Run on the Docker host, before stopping any service. stdout is a Compose env file.
set -eu
: "${1:?usage: prepare_feedback_release.sh DOWNLOAD_DIRECTORY}"
scripts=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
HF_MODEL_REPO=anstjdghdyd/storyfork-comment-feedback-onnx
HF_MODEL_COMMIT=19b9ec11e63c818d352670c2c89cab88bb6fe187
volumes=$("${PYTHON:-python3}" "$scripts/stage_feedback_models.py" "$HF_MODEL_REPO" "$HF_MODEL_COMMIT" "$1")
printf '%s\n' "$volumes" 'FEEDBACK_THRESHOLD=0.50'
