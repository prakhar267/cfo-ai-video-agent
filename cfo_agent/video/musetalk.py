"""Free, on-device lip-sync with MuseTalk 1.5 (open source, MIT licence): a photo's mouth follows the narration audio.

MuseTalk is a one-step latent-space inpainting model. The lower half of a 256x256 face is hidden, and a small UNet
fills it back in from a Whisper-tiny reading of the audio, one frame at a time, so the lips, jaw and teeth move the way
the real sounds would move them. Only the inference path is re-implemented here (PyTorch, runs on Apple's GPU via MPS,
CUDA or the CPU); the face finding, blending, blinks and head motion live in ``talkinghead.py``.

Weights (about 3.9 GB, downloaded once into ``~/.cache/cfo-agent/musetalk``)
    TMElyralab/MuseTalk   musetalkV15/unet.pth + musetalk.json   (MIT)
    stabilityai/sd-vae-ft-mse                                      (MIT)
    openai/whisper-tiny                                            (MIT)
Needs ``requirements-avatar.txt`` (torch, diffusers, transformers, mediapipe, opencv).
"""
from __future__ import annotations

import math
import os
import threading
import time
import urllib.request
from pathlib import Path

import numpy as np

ROOT = Path(os.environ.get("CFO_CACHE", Path.home() / ".cache" / "cfo-agent")) / "musetalk"
FILES = {  # local path under ROOT -> (url, size in bytes, or 0 when small)
    "MuseTalk/musetalkV15/unet.pth": ("TMElyralab/MuseTalk/resolve/main/musetalkV15/unet.pth", 3_400_000_000),
    "MuseTalk/musetalkV15/musetalk.json": ("TMElyralab/MuseTalk/resolve/main/musetalkV15/musetalk.json", 0),
    "sd-vae-ft-mse/config.json": ("stabilityai/sd-vae-ft-mse/resolve/main/config.json", 0),
    "sd-vae-ft-mse/diffusion_pytorch_model.safetensors": ("stabilityai/sd-vae-ft-mse/resolve/main/diffusion_pytorch_model.safetensors", 300_000_000),
    "whisper-tiny/config.json": ("openai/whisper-tiny/resolve/main/config.json", 0),
    "whisper-tiny/model.safetensors": ("openai/whisper-tiny/resolve/main/model.safetensors", 100_000_000),
    "whisper-tiny/preprocessor_config.json": ("openai/whisper-tiny/resolve/main/preprocessor_config.json", 0),
}
FPS = 25  # MuseTalk works at 25 frames a second (50 Whisper steps a second)


def weights_ready() -> bool:
    return all((ROOT / p).exists() and (ROOT / p).stat().st_size >= min_size and not Path(f"{ROOT / p}.parts").exists()
               for p, (_, min_size) in FILES.items())  # a .parts file means a download that has not finished


def available() -> bool:
    try:
        import cv2  # noqa: F401
        import diffusers  # noqa: F401
        import mediapipe  # noqa: F401
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except Exception:
        return False
    return weights_ready()


def download(log=print, connections: int = 16) -> None:
    """Fetch the weights (resumable, several connections at once: Hugging Face serves one stream slowly)."""
    for rel, (path, min_size) in FILES.items():
        dest = ROOT / rel
        if dest.exists() and dest.stat().st_size >= min_size and not Path(f"{dest}.parts").exists():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        log(f"downloading {rel}")
        _fetch(f"https://huggingface.co/{path}", dest, connections)


def _fetch(url: str, dest: Path, connections: int) -> None:
    total = int(urllib.request.urlopen(urllib.request.Request(url, method="HEAD")).headers["Content-Length"])
    chunk = 8 << 20
    parts = [(i, min(i + chunk, total) - 1) for i in range(0, total, chunk)]
    state = Path(f"{dest}.parts")  # chunks already written, so an interrupted download resumes
    done = set(state.read_text().split()) if state.exists() else set()
    if not dest.exists() or dest.stat().st_size != total:
        with open(dest, "wb") as f:
            f.truncate(total)
        done = set()
        state.unlink(missing_ok=True)
    todo = iter([p for p in parts if str(p[0]) not in done])
    lock, errors = threading.Lock(), []

    def work():
        while True:
            with lock:
                p = next(todo, None)
            if p is None:
                return
            for attempt in range(6):
                try:
                    r = urllib.request.Request(url, headers={"Range": f"bytes={p[0]}-{p[1]}"})
                    data = urllib.request.urlopen(r, timeout=90).read()
                    if len(data) != p[1] - p[0] + 1:
                        raise OSError("short read")
                    with lock, open(dest, "r+b") as f:
                        f.seek(p[0])
                        f.write(data)
                        with open(state, "a") as s:
                            s.write(f"{p[0]}\n")
                    break
                except Exception as ex:
                    if attempt == 5:
                        errors.append(ex)
                        return
                    time.sleep(2 + attempt * 3)

    threads = [threading.Thread(target=work) for _ in range(connections)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    if errors or len(set(state.read_text().split())) != len(parts):
        raise RuntimeError(f"download of {url} did not finish: {errors[:1]}")
    state.unlink(missing_ok=True)


def _device() -> str:
    import torch
    if torch.cuda.is_available():
        return "cuda"
    if torch.backends.mps.is_available():
        return "mps"
    return "cpu"


class LipSync:
    """Load once, then ``frames(voice, sr, face)`` for any number of narrations of the same face."""

    def __init__(self, device: str | None = None):
        import torch
        from diffusers import AutoencoderKL, UNet2DConditionModel
        from transformers import WhisperFeatureExtractor, WhisperModel
        import json
        self.torch = torch
        self.device = device or _device()
        self.dtype = torch.float16 if self.device in ("cuda", "mps") and os.environ.get("CFO_LIPSYNC_FP32") != "1" else torch.float32
        cfg = json.loads((ROOT / "MuseTalk/musetalkV15/musetalk.json").read_text())
        self.unet = UNet2DConditionModel(**cfg)
        self.unet.load_state_dict(torch.load(ROOT / "MuseTalk/musetalkV15/unet.pth", map_location="cpu"))
        self.unet.to(self.device, self.dtype).eval()
        self.vae = AutoencoderKL.from_pretrained(str(ROOT / "sd-vae-ft-mse")).to(self.device, self.dtype).eval()
        self.scale = self.vae.config.scaling_factor
        whisper = WhisperModel.from_pretrained(str(ROOT / "whisper-tiny"))
        self.whisper = whisper.get_encoder().to(self.device, self.dtype).eval()
        self.extractor = WhisperFeatureExtractor.from_pretrained(str(ROOT / "whisper-tiny"))
        pos = torch.arange(0, 5000, dtype=torch.float32)[:, None]  # sinusoidal position code added to the audio features
        div = torch.exp(torch.arange(0, 384, 2).float() * (-math.log(10000.0) / 384))
        pe = torch.zeros(5000, 384)
        pe[:, 0::2], pe[:, 1::2] = torch.sin(pos * div), torch.cos(pos * div)
        self.pe = pe.to(self.device, self.dtype)

    # ---- audio: Whisper-tiny hidden states, 10 steps (0.2 s) of context for every video frame -> (T, 50, 384)
    def audio_features(self, voice: np.ndarray, sr: int) -> "torch.Tensor":
        torch = self.torch
        from scipy.signal import resample_poly
        g = math.gcd(16000, sr)
        wav = resample_poly(voice.astype(np.float32), 16000 // g, sr // g).astype(np.float32)
        seg = 30 * 16000
        feats = []
        with torch.no_grad():
            for i in range(0, len(wav), seg):
                x = self.extractor(wav[i:i + seg], sampling_rate=16000, return_tensors="pt").input_features.to(self.device, self.dtype)
                feats.append(torch.stack(self.whisper(x, output_hidden_states=True).hidden_states, dim=2))  # (1, 1500, 5, 384)
        f = torch.cat(feats, dim=1)[:, : int(len(wav) / 16000 * 50)]
        f = torch.cat([torch.zeros_like(f[:, :4]), f, torch.zeros_like(f[:, :12])], dim=1)[0]  # 2 frames of context each side
        n = int(len(wav) / 16000 * FPS)
        idx = (torch.arange(n)[:, None] * 2 + torch.arange(10)[None, :]).clamp(max=f.shape[0] - 1)
        return f[idx].reshape(n, 50, 384)

    # ---- the 256x256 face: top half untouched, bottom half hidden, plus the full face as a reference
    def face_latents(self, face_rgb: np.ndarray) -> "torch.Tensor":
        torch = self.torch
        x = torch.from_numpy(np.ascontiguousarray(face_rgb)).float().div(255).permute(2, 0, 1)
        masked = x.clone()
        masked[:, 128:, :] = 0
        with torch.no_grad():
            lat = [self.vae.encode(((t - 0.5) / 0.5)[None].to(self.device, self.dtype)).latent_dist.mode() * self.scale for t in (masked, x)]
        return torch.cat(lat, dim=1)  # (1, 8, 32, 32)

    def frames(self, voice: np.ndarray, sr: int, face_rgb: np.ndarray, batch: int = 8, progress=None, smooth: float = 0.25):
        """Yield one 256x256 RGB uint8 face per video frame (25 a second) with the mouth saying ``voice``."""
        torch = self.torch
        audio = self.audio_features(voice, sr)
        latent = self.face_latents(face_rgb)
        t0 = torch.zeros(1, dtype=torch.long, device=self.device)
        n, prev = len(audio), None
        with torch.no_grad():
            for i in range(0, n, batch):
                a = audio[i:i + batch]
                a = a + self.pe[: a.shape[1]][None]
                pred = self.unet(latent.expand(len(a), -1, -1, -1), t0, encoder_hidden_states=a).sample
                if smooth:  # a light blend with the previous frame's latent keeps the lips from flickering
                    out = []
                    for p in pred:
                        prev = p if prev is None else (1 - smooth) * p + smooth * prev
                        out.append(prev)
                    pred = torch.stack(out)
                img = self.vae.decode(pred / self.scale).sample
                img = ((img / 2 + 0.5).clamp(0, 1) * 255).round().to(torch.uint8).permute(0, 2, 3, 1).cpu().numpy()
                for k in range(len(img)):
                    yield img[k]
                if progress:
                    progress(min(1.0, (i + batch) / n))
