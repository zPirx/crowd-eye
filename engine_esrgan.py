"""Vendored Real-ESRGAN x4 (RRDBNet). torch-only, no basicsr/realesrgan.
Future-proof: pure nn.Module, no legacy build. Weights: RealESRGAN_x4plus.pth."""
import torch
from torch import nn
from torch.nn import functional as F


def _make_layer(block, n, **kw):
    return nn.Sequential(*[block(**kw) for _ in range(n)])


class ResidualDenseBlock(nn.Module):
    def __init__(self, nf=64, gc=32):
        super().__init__()
        self.conv1 = nn.Conv2d(nf, gc, 3, 1, 1)
        self.conv2 = nn.Conv2d(nf + gc, gc, 3, 1, 1)
        self.conv3 = nn.Conv2d(nf + 2 * gc, gc, 3, 1, 1)
        self.conv4 = nn.Conv2d(nf + 3 * gc, gc, 3, 1, 1)
        self.conv5 = nn.Conv2d(nf + 4 * gc, nf, 3, 1, 1)
        self.lrelu = nn.LeakyReLU(0.2, inplace=True)

    def forward(self, x):
        x1 = self.lrelu(self.conv1(x))
        x2 = self.lrelu(self.conv2(torch.cat((x, x1), 1)))
        x3 = self.lrelu(self.conv3(torch.cat((x, x1, x2), 1)))
        x4 = self.lrelu(self.conv4(torch.cat((x, x1, x2, x3), 1)))
        x5 = self.conv5(torch.cat((x, x1, x2, x3, x4), 1))
        return x5 * 0.2 + x


class RRDB(nn.Module):
    def __init__(self, nf, gc=32):
        super().__init__()
        self.rdb1 = ResidualDenseBlock(nf, gc)
        self.rdb2 = ResidualDenseBlock(nf, gc)
        self.rdb3 = ResidualDenseBlock(nf, gc)

    def forward(self, x):
        return self.rdb3(self.rdb2(self.rdb1(x))) * 0.2 + x


class RRDBNet(nn.Module):
    """x4 super-resolution. Matches RealESRGAN_x4plus weight keys."""
    def __init__(self, in_ch=3, out_ch=3, nf=64, nb=23, gc=32):
        super().__init__()
        self.conv_first = nn.Conv2d(in_ch, nf, 3, 1, 1)
        self.body = _make_layer(RRDB, nb, nf=nf, gc=gc)
        self.conv_body = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up1 = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_up2 = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_hr = nn.Conv2d(nf, nf, 3, 1, 1)
        self.conv_last = nn.Conv2d(nf, out_ch, 3, 1, 1)
        self.lrelu = nn.LeakyReLU(0.2, inplace=True)

    def forward(self, x):
        feat = self.conv_first(x)
        feat = feat + self.conv_body(self.body(feat))
        feat = self.lrelu(self.conv_up1(F.interpolate(feat, scale_factor=2, mode="nearest")))
        feat = self.lrelu(self.conv_up2(F.interpolate(feat, scale_factor=2, mode="nearest")))
        return self.conv_last(self.lrelu(self.conv_hr(feat)))


def load_rrdbnet(weight_path, device):
    """Load x4plus weights. Real-ESRGAN stores under params_ema."""
    net = RRDBNet()
    sd = torch.load(weight_path, map_location=device)
    if "params_ema" in sd:
        sd = sd["params_ema"]
    elif "params" in sd:
        sd = sd["params"]
    net.load_state_dict(sd, strict=True)
    return net.eval().to(device)


@torch.no_grad()
def enhance(net, img_bgr, device, tile=512, pad=16, scale=4):
    """Tiled x4 inference. img_bgr: HxWx3 uint8 (BGR). Returns HxWx3 uint8 (BGR)."""
    import numpy as np
    rgb = img_bgr[:, :, ::-1].copy()
    t = torch.from_numpy(rgb).permute(2, 0, 1).float().div(255).unsqueeze(0).to(device)
    _, _, H, W = t.shape
    out = torch.zeros(1, 3, H * scale, W * scale, device=device)
    for y in range(0, H, tile):
        for x in range(0, W, tile):
            y0, x0 = max(0, y - pad), max(0, x - pad)
            y1, x1 = min(H, y + tile + pad), min(W, x + tile + pad)
            patch = net(t[:, :, y0:y1, x0:x1])
            ty, tx = (y - y0) * scale, (x - x0) * scale
            hy, wx = min(tile, H - y) * scale, min(tile, W - x) * scale
            out[:, :, y * scale:y * scale + hy, x * scale:x * scale + wx] = \
                patch[:, :, ty:ty + hy, tx:tx + wx]
    arr = out.clamp(0, 1).squeeze(0).permute(1, 2, 0).mul(255).round().byte().cpu().numpy()
    return arr[:, :, ::-1].copy()
