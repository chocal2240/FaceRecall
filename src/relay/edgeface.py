"""EdgeFace architecture adapted from otroshi/edgeface, ba955538.

Copyright (c) 2024 Anjith George, Christophe Ecabert, Hatef Otroshi Shahreza,
Ketan Kotwal, Sebastien Marcel, Idiap Research Institute.
BSD-3-Clause; see licenses/edgeface-BSD-3-Clause.txt.
Parameter names and low-rank replacement match the upstream checkpoint.
"""
import timm
from torch import nn


class LoRaLin(nn.Module):
    def __init__(self, in_features, out_features, rank, bias=True):
        super().__init__()
        self.linear1 = nn.Linear(in_features, rank, bias=False)
        self.linear2 = nn.Linear(rank, out_features, bias=bias)

    def forward(self, x):
        return self.linear2(self.linear1(x))


def replace_linear(model, ratio=0.6):
    for name, module in model.named_children():
        if isinstance(module, nn.Linear) and "head" not in name:
            rank = max(2, int(min(module.in_features, module.out_features) * ratio))
            setattr(model, name, LoRaLin(module.in_features, module.out_features, rank, module.bias is not None))
        else:
            replace_linear(module, ratio)


class EdgeFaceXS(nn.Module):
    def __init__(self):
        super().__init__()
        self.model = timm.create_model("edgenext_x_small", pretrained=False)
        self.model.reset_classifier(512)
        replace_linear(self)

    def forward(self, x):
        return self.model(x)
