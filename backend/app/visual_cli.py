"""Run the published atrophy score checkpoints on the FreeSurfer artifacts."""

import argparse
import importlib.util
import json
import os
from pathlib import Path


def predict(prepared: Path):
    import torch
    from monai import transforms

    source = Path(os.environ["MRI_VISUAL_SOURCE"]) / "src/model.py"
    spec = importlib.util.spec_from_file_location("visual_score_model", source)
    if spec is None or spec.loader is None:
        raise RuntimeError("Cannot load the visual score model architecture")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    weights = Path(os.environ["MRI_VISUAL_WEIGHTS"])
    device = torch.device(os.getenv("MRI_VISUAL_DEVICE", "cpu"))
    torch.set_num_threads(int(os.getenv("MRI_VISUAL_THREADS", "2")))
    transform = transforms.Compose([
        transforms.LoadImage(reader="NibabelReader"),
        transforms.EnsureChannelFirst(),
        transforms.EnsureType(),
        transforms.Orientation(as_closest_canonical=True),
        transforms.DivisiblePad(k=32),
        transforms.NormalizeIntensity(subtrahend=0, divisor=255),
        transforms.ToTensor(dtype=torch.float32),
    ])
    inputs = {
        "full": "norm_to_mni305_2mm.nii.gz",
        "left": "norm_to_mni305_1mm_left.nii.gz",
        "right": "norm_to_mni305_1mm_right.nii.gz",
    }
    scores = {}
    with torch.inference_mode():
        tensors = {name: transform(str(prepared / file)).unsqueeze(0).to(device) for name, file in inputs.items()}
        for score, classes, regions in (("gca", 4, ("full",)), ("mta", 5, ("left", "right")),
                                         ("erica", 4, ("left", "right"))):
            model = module.CustomResNet(pretrained=False, num_classes=classes)
            state = torch.load(weights / f"{score}_model.pth", map_location="cpu", weights_only=True)
            model.load_state_dict({key.removeprefix("module."): tensor for key, tensor in state.items()})
            model.to(device).eval()
            for region in regions:
                key = score if region == "full" else f"{score}_{region}"
                logits = model(tensors[region])
                if logits.shape != (1, classes) or not torch.isfinite(logits).all():
                    raise ValueError(f"Invalid visual score logits: {score}")
                scores[key] = logits.argmax(dim=1).item()
    return scores


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("prepared", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    args.output.write_text(json.dumps(predict(args.prepared), allow_nan=False), encoding="utf-8")
