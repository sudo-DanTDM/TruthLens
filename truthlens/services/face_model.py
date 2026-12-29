"""Rebuilds the published face manipulation detector as a normal PyTorch module.

The authors publish a traced file that only runs in bfloat16, which takes about
30 seconds per face on a CPU without native support. The same weights in a
standard CLIP vision encoder run in 32-bit floats in about a second.
"""
import re

import torch
from transformers import CLIPVisionConfig, CLIPVisionModel


class FaceForgeryDetector(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.encoder = CLIPVisionModel(CLIPVisionConfig(
            hidden_size=1024, intermediate_size=4096, num_hidden_layers=24, num_attention_heads=16,
            image_size=224, patch_size=14, projection_dim=768, hidden_act="quick_gelu"))
        self.linear = torch.nn.Linear(1024, 2)

    def forward(self, pixels):
        features = self.encoder(pixel_values=pixels).pooler_output
        return self.linear(torch.nn.functional.normalize(features, dim=1))


def load(path):
    published = torch.jit.load(path, map_location="cpu").state_dict()
    model = FaceForgeryDetector()
    prefix = next(k for k in model.encoder.state_dict() if k.endswith("embeddings.class_embedding"))
    prefix = "encoder." + prefix[: -len("embeddings.class_embedding")]
    weights = {}
    for name, value in published.items():
        if name.endswith("position_ids") or ".base_layer." in name and _tuned(name) in published:
            continue  # replaced by the tuned layer norm below
        name = name.replace(".ln_tuning_layers.default.", ".").replace(".base_layer.", ".")
        name = re.sub(r"^feature_extractor\.base_model\.model\.vision_model\.", prefix, name)
        weights[re.sub(r"^model\.linear\.", "linear.", name)] = value.float()
    missing, unexpected = model.load_state_dict(weights, strict=False)
    missing = [m for m in missing if not m.endswith("position_ids")]
    if missing or unexpected:  # a partly loaded model would give meaningless scores
        raise RuntimeError(f"weights do not match the model ({len(missing)} missing, {len(unexpected)} unexpected)")
    return model.eval()


def _tuned(name):
    return name.replace(".base_layer.", ".ln_tuning_layers.default.")
