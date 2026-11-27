"""Adapter for a separately installed NeuroFM runtime."""

import argparse
import json
import os
from pathlib import Path


def main():
    from neurofm import NeuroFM

    parser = argparse.ArgumentParser()
    parser.add_argument("brain", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    model = NeuroFM(variant="neurofm-s", device=os.getenv("NEUROFM_DEVICE", "cpu"))
    age, brain_volume, ventricle_volume, _ = model.predict(str(args.brain), outputs=["brain_health"])["brain_health"]
    metrics = {"brain_age_years": float(age), "brain_volume_ml": float(brain_volume),
               "ventricle_volume_ml": float(ventricle_volume)}
    args.output.write_text(json.dumps(metrics, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()

