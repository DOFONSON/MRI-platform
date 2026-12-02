"""Run the MNI305 preparation required by the published visual score models."""

import argparse
import os
import subprocess
from pathlib import Path

import nibabel as nib


def prepare(source: Path, output: Path):
    home = Path(os.environ["FREESURFER_HOME"])
    references = Path(os.environ.get("MRI_MNI305_REFERENCE_DIR", home / "average"))
    templates = {mm: references / f"mni305.cor.subfov{mm}.mgz" for mm in (1, 2)}
    for template in templates.values():
        if not template.is_file():
            raise FileNotFoundError(f"Required MNI305 template missing: {template}")

    subjects_dir = output / "subjects"
    subjects_dir.mkdir()
    subject = "mri"
    threads = int(os.getenv("MRI_FREESURFER_THREADS", "2"))
    if threads < 1:
        raise ValueError("MRI_FREESURFER_THREADS must be positive")
    subprocess.run(
        [home / "bin/recon-all", "-sd", subjects_dir, "-s", subject, "-i", source,
         "-autorecon1", "-gcareg", "-canorm", "-openmp", str(threads)],
        check=True,
    )
    mri = subjects_dir / subject / "mri"
    registered = {}
    for mm, template in templates.items():
        destination = output / f"norm_to_mni305_{mm}mm.nii.gz"
        subprocess.run(
            [home / "bin/mri_vol2vol", "--mov", mri / "norm.mgz", "--targ", template,
             "--lta", mri / "transforms/talairach.lta", "--o", destination],
            check=True,
        )
        registered[mm] = destination

    canonical = nib.as_closest_canonical(nib.load(registered[1]))
    if len(canonical.shape) != 3 or any(size < stop for size, stop in zip(canonical.shape, (151, 142, 89))):
        raise ValueError("MNI305 reference is incompatible with the visual model regions")
    # The visual score checkpoints use the original project's MNI305 ROI coordinates.
    for side, start, stop in (("left", 0, 80), ("right", 71, 151)):
        crop = canonical.slicer[start:stop, 46:142, 9:89]
        nib.save(crop, output / f"norm_to_mni305_1mm_{side}.nii.gz")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    prepare(args.source.resolve(), args.output.resolve())
