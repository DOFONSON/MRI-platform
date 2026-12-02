#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
root="$(pwd -P)"
fs_home="${FREESURFER_HOME:-/usr/local/freesurfer/7.4.1}"
license="${FS_LICENSE:-$root/private/license.txt}"
python_bin="${MRI_BOOTSTRAP_PYTHON:-python3}"
profile="${MRI_BATCH_PROFILE:-full}"
if [[ "$profile" != full && "$profile" != flair ]]; then
  echo "Unknown MRI_BATCH_PROFILE: $profile" >&2
  exit 1
fi
if [[ "$(uname -s)-$(uname -m)" != Linux-x86_64 ]]; then
  echo "Linux x86-64 required" >&2
  exit 1
fi
if [[ "$profile" == full && ! -s "$license" ]]; then
  echo "Put your FreeSurfer license in $license or set FS_LICENSE" >&2
  exit 1
fi

as_root=()
if [[ "$EUID" -ne 0 ]]; then as_root=(sudo); fi
"${as_root[@]}" apt-get update
"${as_root[@]}" apt-get install -y ca-certificates curl bzip2 python3-venv libgomp1 git util-linux
mkdir -p .runtime/downloads .runtime/bin .runtime/env
if [[ "$profile" == full && ! -x "$fs_home/bin/recon-all" ]]; then
  deb="$root/.runtime/downloads/freesurfer_ubuntu22-7.4.1_amd64.deb"
  if [[ ! -s "$deb" ]]; then
    curl --fail --location --retry 3 --continue-at - --output "$deb.partial" \
      https://surfer.nmr.mgh.harvard.edu/pub/dist/freesurfer/7.4.1/freesurfer_ubuntu22-7.4.1_amd64.deb
    mv "$deb.partial" "$deb"
  fi
  "${as_root[@]}" apt-get install -y "$deb"
fi
if [[ "$profile" == full ]]; then
  [[ -x "$fs_home/bin/recon-all" && -x "$fs_home/bin/mri_vol2vol" ]]
fi

export MAMBA_ROOT_PREFIX="$root/.runtime/mamba"
mamba="$root/.runtime/bin/micromamba"
if [[ ! -x "$mamba" ]]; then
  curl --fail --location --retry 3 -o .runtime/downloads/micromamba.tar.bz2 \
    https://micro.mamba.pm/api/micromamba/linux-64/2.3.3
  tar -xjf .runtime/downloads/micromamba.tar.bz2 -C .runtime/bin --strip-components=1 bin/micromamba
fi
create() {
  local name="$1"; shift
  local prefix="$root/.runtime/env/$name"
  if [[ ! -d "$prefix/conda-meta" ]]; then
    "$mamba" create --yes --prefix "$prefix" "$@"
  fi
}

"$python_bin" -m venv .runtime/service
.runtime/service/bin/python -m pip install -r requirements.txt
if [[ "$profile" == full ]]; then
  create fsl --override-channels -c https://fsl.fmrib.ox.ac.uk/fsldownloads/fslconda/public/ -c conda-forge fsl-bet2 fsl-fast4
fi
create synthseg --override-channels -c conda-forge python=3.8 pip
sed 's/^tensorflow-gpu==2.2.0$/tensorflow==2.2.0/' vendor/synthseg/requirements_python3.8.txt > .runtime/synthseg-requirements.txt
.runtime/env/synthseg/bin/python -m pip install 'pip<25.1'
.runtime/env/synthseg/bin/python -m pip install -r .runtime/synthseg-requirements.txt
if [[ "$profile" == full ]]; then
  create neurofm --override-channels -c conda-forge python=3.10 pip
  .runtime/env/neurofm/bin/python -m pip install tensorflow==2.13.1 numpy==1.24.3 scipy==1.11.4 \
    nibabel==5.3.2 pandas==2.1.4 loguru==0.7.3 pydantic==1.10.11 huggingface-hub==0.25.2
fi
create torch --override-channels -c conda-forge python=3.11 pip
.runtime/env/torch/bin/python -m pip install torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
.runtime/env/torch/bin/python -m pip install nibabel==5.3.2 numpy==1.26.4 \
  'surfa @ https://github.com/freesurfer/surfa/archive/ca4e26317d3556776268ede7de20752743bf49a2.zip'
if [[ "$profile" == full ]]; then
  .runtime/env/torch/bin/python -m pip install monai==1.5.1
fi
if [[ ! -s private/worker.token ]]; then
  (umask 077; "$python_bin" -c 'import secrets; print(secrets.token_urlsafe(48))' > private/worker.token)
fi
chmod 600 private/worker.token
bash scripts/serve.sh --check

