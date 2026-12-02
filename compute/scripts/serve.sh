#!/usr/bin/env bash
set -eo pipefail
cd "$(dirname "$0")/.."
root="$(pwd -P)"
profile="${MRI_BATCH_PROFILE:-full}"
case "$profile" in
  full) ;;
  flair)
    case "${1:-}" in --check|--batch) ;; *) echo "FLAIR profile is batch-only" >&2; exit 1 ;; esac
    ;;
  *) echo "Unknown MRI_BATCH_PROFILE: $profile" >&2; exit 1 ;;
esac
export FREESURFER_HOME="${FREESURFER_HOME:-/usr/local/freesurfer/7.4.1}"
export FS_LICENSE="${FS_LICENSE:-$root/private/license.txt}"
export MRI_MNI305_REFERENCE_DIR="$root/vendor/templates"
export MRI_VISUAL_SOURCE="$root/vendor/visual"
export MRI_VISUAL_WEIGHTS="$root/vendor/visual/weights"
export MRI_NEUROFM_WEIGHTS="$root/vendor/neurofm/neurofm-s.h5"
export PYTHONPATH="$root:$root/vendor/neurofm/package"
export MRI_WORK_DIR="${MRI_WORK_DIR:-$root/.runtime/data}"
export MRI_REMOTE_TOKEN_FILE="${MRI_REMOTE_TOKEN_FILE:-$root/private/worker.token}"
export MRI_FREESURFER_TIMEOUT="${MRI_FREESURFER_TIMEOUT:-21600}"
export MRI_FREESURFER_THREADS="${MRI_FREESURFER_THREADS:-4}"
export MRI_DEMO_MODE=0
export CUDA_VISIBLE_DEVICES=-1
export TF_CPP_MIN_LOG_LEVEL=2
export MPLBACKEND=Agg
export FSLDIR="$root/.runtime/env/fsl"
export OMP_NUM_THREADS="${OMP_NUM_THREADS:-4}"
if [[ "$profile" == full ]]; then
  source "$FREESURFER_HOME/SetUpFreeSurfer.sh"
fi
python="$root/.runtime/service/bin/python"
command_json() { "$python" -c 'import json, sys; print(json.dumps(sys.argv[1:]))' "$@"; }
export MRI_SYNTHSEG_COMMAND="$(command_json "$root/.runtime/env/synthseg/bin/python" "$root/vendor/synthseg/scripts/commands/SynthSeg_predict.py" --cpu --threads "$OMP_NUM_THREADS")"
export MRI_BET_COMMAND="$(command_json "$FSLDIR/share/fsl/bin/bet")"
export MRI_FAST_COMMAND="$(command_json "$FSLDIR/share/fsl/bin/fast")"
export MRI_SYNTHSTRIP_COMMAND="$(command_json "$root/.runtime/env/torch/bin/python" "$root/vendor/synthstrip/mri_synthstrip" --model "$root/vendor/synthstrip/synthstrip.1.man" -t "$OMP_NUM_THREADS")"
export MRI_NEUROFM_COMMAND="$(command_json "$root/.runtime/env/neurofm/bin/python" "$root/app/neurofm_cli.py")"
export MRI_FREESURFER_COMMAND="$(command_json "$python" "$root/app/freesurfer_cli.py")"
export MRI_VISUAL_COMMAND="$(command_json "$root/.runtime/env/torch/bin/python" "$root/app/visual_cli.py")"
if [[ "$profile" == flair ]]; then
  export MRI_ENABLED_METHODS="synthseg,synthstrip"
else
  export MRI_ENABLED_METHODS="synthseg,bet,synthstrip,fast,neurofm,freesurfer,visual"
fi

if [[ "${1:-}" == "--check" ]]; then
  "$root/.runtime/env/synthseg/bin/python" "$root/vendor/synthseg/scripts/commands/SynthSeg_predict.py" --help >/dev/null
  "$root/.runtime/env/torch/bin/python" -c 'import torch, surfa'
  if [[ "$profile" == full ]]; then
    "$root/.runtime/env/neurofm/bin/python" -c 'import tensorflow, neurofm'
    "$root/.runtime/env/torch/bin/python" -c 'import monai'
  fi
  "$python" -m app.check
  exit 0
fi

"$python" -m app.check
if [[ "${1:-}" == "--batch" ]]; then
  shift
  exec "$python" -m app.batch "$@"
fi
mkdir -p "$MRI_WORK_DIR"
# flock prevents two service processes from sharing the same spool.
exec flock -n "$MRI_WORK_DIR/service.lock" "$python" -m uvicorn app.service:app \
  --host 127.0.0.1 --port "${MRI_PORT:-8787}" --workers 1 --no-access-log --timeout-graceful-shutdown 10

