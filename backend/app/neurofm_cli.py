"""Adapter for a separately installed NeuroFM runtime."""

import argparse
import json
import os
from pathlib import Path


def main():
    from neurofm import NeuroFM
    from neurofm.model import BRAIN_HEALTH_KEYS

    parser = argparse.ArgumentParser()
    parser.add_argument("brain", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    model = NeuroFM(variant="neurofm-s", device=os.getenv("NEUROFM_DEVICE", "cpu"),
                    weights=os.getenv("MRI_NEUROFM_WEIGHTS"))
    prediction = model.predict(str(args.brain), outputs=["brain_health"])["brain_health"]
    if prediction is None:
        raise ValueError("NeuroFM did not return brain health metrics")
    values = dict(zip(BRAIN_HEALTH_KEYS, prediction, strict=True))
    scale = 1000 if os.getenv("MRI_NEUROFM_VOLUME_UNIT", "mm3") == "mm3" else 1
    metrics = {"brain_age_years": float(values["brain_age"]),
               "brain_volume_ml": float(values["brain_volume"]) / scale,
               "ventricle_volume_ml": float(values["ventricle_volume"]) / scale}
    args.output.write_text(json.dumps(metrics, allow_nan=False), encoding="utf-8")


if __name__ == "__main__":
    main()

