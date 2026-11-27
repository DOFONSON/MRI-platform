import argparse
from pathlib import Path

import nibabel as nib
import numpy as np


def main():
    parser = argparse.ArgumentParser(description="Создать синтетический NIfTI для проверки загрузки и просмотра.")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists() or not str(args.output).endswith((".nii", ".nii.gz")):
        parser.error("Укажите новый файл .nii или .nii.gz")
    x, y, z = np.ogrid[-1:1:96j, -1:1:96j, -1:1:96j]
    radius = (x / 0.74)**2 + (y / 0.88)**2 + (z / 0.81)**2
    scan = np.zeros(radius.shape, dtype=np.int16)
    scan[radius < 1] = 70
    scan[radius < 0.70] = 100
    scan[radius < 0.43] = 140
    scan[(abs(x) < 0.1) & (abs(y) < 0.28) & (abs(z) < 0.24)] = 28
    affine = np.array([[1, 0, 0, -48], [0, 1, 0, -48], [0, 0, 1, -48], [0, 0, 0, 1]])
    nib.save(nib.Nifti1Image(scan, affine), args.output)


if __name__ == "__main__":
    main()

