import os
from pathlib import Path

from .methods import command, enabled


def main():
    configured = enabled()
    for method in sorted(configured):
        invocation = command(method)
        if not invocation or not Path(invocation[0]).is_file() or not os.access(invocation[0], os.X_OK):
            raise SystemExit(f"Missing executable for {method}: {invocation}")
    paths = []
    if "neurofm" in configured:
        paths.append(Path(os.environ["MRI_NEUROFM_WEIGHTS"]))
    if "freesurfer" in configured:
        paths.append(Path(os.environ["FS_LICENSE"]))
        home = Path(os.environ["FREESURFER_HOME"])
        paths.extend(home / "bin" / name for name in ("recon-all", "mri_vol2vol"))
        paths.extend(Path(os.environ["MRI_MNI305_REFERENCE_DIR"]) / f"mni305.cor.subfov{mm}.mgz" for mm in (1, 2))
    if "visual" in configured:
        paths.extend(Path(os.environ["MRI_VISUAL_WEIGHTS"]) / f"{name}_model.pth" for name in ("gca", "mta", "erica"))
        paths.append(Path(os.environ["MRI_VISUAL_SOURCE"]) / "src/model.py")
    for path in paths:
        if not path.is_file() or path.stat().st_size == 0:
            raise SystemExit(f"Missing runtime file: {path}")
    print("Configured:", ", ".join(sorted(configured)))


if __name__ == "__main__":
    main()

