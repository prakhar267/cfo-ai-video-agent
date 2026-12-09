"""A talking presenter from one photo, free and on-device.

MuseTalk 1.5 (``musetalk.py``) re-draws the lower half of the face from the narration audio, so the lips, jaw and
teeth move with the actual sounds. This module does the rest: it finds the face once (MediaPipe), crops the photo,
pastes the generated mouth back with a soft edge, then adds what the model does not do on its own: blinks, brow lifts
on the key words, and a little head sway. The result is a short square clip that ``motion.py`` lays on the finished
video as the round badge in the bottom-left corner.

Needs ``requirements-avatar.txt`` and the MuseTalk weights (``python -m cfo_agent avatar-setup``). Without them the
video simply keeps the still photo badge.
"""
from __future__ import annotations

import os
import subprocess
import urllib.request
from pathlib import Path

import numpy as np

from cfo_agent.video import musetalk

FPS = musetalk.FPS
SIZE = 512  # working size of the face crop (px); the badge on screen is smaller
MODEL_URL = "https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task"
MODEL_DIR = Path(os.environ.get("CFO_CACHE", Path.home() / ".cache" / "cfo-agent"))

# MediaPipe face-mesh indices
FACE_OVAL = [10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288, 397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150,
             136, 172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109]
CHEEKS = (234, 454)
CHIN = 152
EYES = {  # outline of each eye opening (upper lid left to right, then lower lid back)
    "r": [33, 246, 161, 160, 159, 158, 157, 173, 133, 155, 154, 153, 145, 144, 163, 7],
    "l": [362, 398, 384, 385, 386, 387, 388, 466, 263, 249, 390, 373, 374, 380, 381, 382],
}
BROWS = {"r": [70, 63, 105, 66, 107], "l": [336, 296, 334, 293, 300]}


def available() -> bool:
    return musetalk.available()


def _model() -> Path:
    p = MODEL_DIR / "face_landmarker.task"
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(MODEL_URL, p)
    return p


def find_face(rgb: np.ndarray) -> np.ndarray:
    """478 face points (x, y in pixels) of the largest face, or raise ValueError."""
    import mediapipe as mp
    from mediapipe.tasks.python import BaseOptions, vision
    det = vision.FaceLandmarker.create_from_options(
        vision.FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path=str(_model())), num_faces=1))
    res = det.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
    if not res.face_landmarks:
        raise ValueError("No face found in the narrator photo")
    h, w = rgb.shape[:2]
    return np.array([[p.x * w, p.y * h] for p in res.face_landmarks[0]], dtype=np.float32)


class Presenter:
    """The cropped photo, the mouth region for MuseTalk, and the per-frame blink / brow / head motion."""

    def __init__(self, photo: Path):
        import cv2
        from PIL import Image, ImageOps
        self.cv2 = cv2
        rgb = np.array(ImageOps.exif_transpose(Image.open(photo)).convert("RGB"))
        pts = find_face(rgb)
        # square crop around the face (head and a little shoulder), scaled to SIZE
        cx, cy = pts[:, 0].mean(), pts[:, 1].mean() - 6
        span = (pts[:, 0].max() - pts[:, 0].min()) * 1.78
        s = SIZE / span
        M = np.array([[s, 0, SIZE / 2 - cx * s], [0, s, SIZE / 2 - cy * s]], dtype=np.float32)
        self.img = cv2.warpAffine(rgb, M, (SIZE, SIZE), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
        self.pts = (pts @ M[:, :2].T + M[:, 2]).astype(np.float32)
        p = self.pts
        self.fw = float(p[CHEEKS[1], 0] - p[CHEEKS[0], 0])
        yy, xx = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32)
        self.xx, self.yy = xx, yy
        # face box the way MuseTalk was trained: cheek to cheek, brow line to just below the chin
        brow_top = min(p[BROWS["r"], 1].min(), p[BROWS["l"], 1].min())
        chin = float(p[CHIN, 1])
        self.box = (int(round(p[CHEEKS[0], 0])), int(round(brow_top)), int(round(p[CHEEKS[1], 0])), int(round(chin + 0.045 * (chin - brow_top))))
        self.skin = {k: self._sample(p[EYES[k][4]] + [0, -0.12 * self.fw]) for k in EYES}
        self._mask = self._mouth_mask()

    def _sample(self, xy) -> np.ndarray:
        x, y = int(xy[0]), int(xy[1])
        return self.img[max(y - 2, 0): y + 3, max(x - 4, 0): x + 5].reshape(-1, 3).mean(0)

    # ---- MuseTalk input / output
    def face_crop(self) -> np.ndarray:
        x1, y1, x2, y2 = self.box
        return self.cv2.resize(self.img[y1:y2, x1:x2], (256, 256), interpolation=self.cv2.INTER_LANCZOS4)

    def _mouth_mask(self) -> np.ndarray:
        """Soft mask of the part of the face MuseTalk redraws: the lower half of the face box, inside the jaw line."""
        cv2 = self.cv2
        x1, y1, x2, y2 = self.box
        oval = self.pts[FACE_OVAL]
        m = np.zeros((SIZE, SIZE), np.float32)
        for drop in (0.0, 0.03, 0.06, 0.09):  # the jaw swings down when the mouth opens
            q = oval.copy()
            q[:, 1] += drop * (y2 - y1)
            cv2.fillPoly(m, [q.astype(np.int32)], 1.0)
        ymid = y1 + (y2 - y1) / 2
        feather = 0.06 * (y2 - y1)
        m *= np.clip((self.yy - (ymid - feather)) / (1.2 * feather), 0, 1)  # fade in across the seam
        m[: int(ymid - feather)] = 0
        m[:, :x1] = 0
        m[:, x2 + 1:] = 0
        k = int(0.05 * self.fw) * 2 + 1
        return cv2.GaussianBlur(m, (k, k), 0)

    def with_mouth(self, face256: np.ndarray) -> np.ndarray:
        """The photo crop with MuseTalk's lower face laid in."""
        cv2 = self.cv2
        x1, y1, x2, y2 = self.box
        gen = cv2.resize(face256, (x2 - x1, y2 - y1), interpolation=cv2.INTER_CUBIC).astype(np.float32)
        orig = self.img[y1:y2, x1:x2].astype(np.float32)
        mask = self._mask[y1:y2, x1:x2]
        ring = (mask > 0.02) & (mask < 0.98)  # match the generated patch's tone to the photo around the seam
        if ring.sum() > 50:
            gain = (orig[ring].mean(0) + 1) / (gen[ring].mean(0) + 1)
            gen = np.clip(gen * np.clip(gain, 0.9, 1.1), 0, 255)
        out = self.img.copy()
        out[y1:y2, x1:x2] = np.clip(orig * (1 - mask[..., None]) + gen * mask[..., None], 0, 255).astype(np.uint8)
        return out

    # ---- blinks, brows, head motion
    def frame(self, base: np.ndarray, blink: float, brow: float, rot: float, shift: tuple[float, float]) -> np.ndarray:
        cv2 = self.cv2
        dy = np.zeros((SIZE, SIZE), np.float32)
        if brow > 0.01:
            for k in BROWS:
                b = self.pts[BROWS[k]].mean(0)
                g = np.exp(-(((self.xx - b[0]) / (0.30 * self.fw)) ** 2) - (((self.yy - b[1]) / (0.16 * self.fw)) ** 2))
                dy -= brow * 0.035 * self.fw * g
        c = SIZE / 2
        R = cv2.getRotationMatrix2D((c, c), rot, 1.0)  # head tilt around the centre
        R[:, 2] += shift
        Ri = cv2.invertAffineTransform(R)
        sy = self.yy - dy
        mx = Ri[0, 0] * self.xx + Ri[0, 1] * sy + Ri[0, 2]
        my = Ri[1, 0] * self.xx + Ri[1, 1] * sy + Ri[1, 2]
        out = cv2.remap(base, mx.astype(np.float32), my.astype(np.float32), cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
        if blink > 0.02:  # the lid comes down over the eye
            for k, ids in EYES.items():
                eye = self.pts[ids] @ R[:, :2].T + R[:, 2]
                y0, y1 = eye[:, 1].min(), eye[:, 1].max()
                cut = y0 + (y1 - y0) * blink * 1.05
                m = np.zeros((SIZE, SIZE), np.float32)
                cv2.fillPoly(m, [eye.astype(np.int32)], 1.0)
                m *= (self.yy < cut)
                m = cv2.GaussianBlur(m, (0, 0), 1.0)
                skin = np.array(self.skin[k], np.float32)
                rgb = out.astype(np.float32) * (1 - m[..., None]) + skin * m[..., None]
                out[:] = np.clip(rgb, 0, 255).astype(np.uint8)
                x0, x1 = int(eye[:, 0].min()), int(eye[:, 0].max())
                cv2.line(out, (x0 + 1, int(cut)), (x1 - 1, int(cut)), (45, 32, 28), 1, cv2.LINE_AA)
        return out


# --------------------------------------------------------------------------- whole clip
def _blinks(n: int, seed: int = 7) -> np.ndarray:
    rng = np.random.default_rng(seed)
    b = np.zeros(n)
    t = int(rng.uniform(40, 90))
    while t < n - 6:
        for i, v in enumerate([0.35, 0.8, 1.0, 0.7, 0.3, 0.1]):
            b[t + i] = v
        t += int(rng.uniform(60, 125))  # a blink every 2.4 to 5 seconds
    return b


def _pulses(times, n: int, width: float = 0.32) -> np.ndarray:
    t = np.arange(n) / FPS
    out = np.zeros(n)
    for x in times:
        out = np.maximum(out, np.exp(-(((t - x - 0.08) / width) ** 2)))
    return out


def render_clip(photo: Path, voice: np.ndarray, sr: int, total: float, out_mp4: Path, emphasis=(), size: int = 360, progress=None) -> None:
    """Write the presenter clip (square, ``size`` px, 25 fps, no sound) for a narration of ``total`` seconds."""
    pres = Presenter(photo)
    n = int(np.ceil(total * FPS))
    t = np.arange(n) / FPS
    blink = _blinks(n)
    emph = _pulses(emphasis, n)
    rot = 0.9 * np.sin(2 * np.pi * t / 6.3) + 0.4 * np.sin(2 * np.pi * t / 2.7 + 1) + 0.9 * emph * np.sin(2 * np.pi * t * 1.3)
    sway = np.stack([1.4 * np.sin(2 * np.pi * t / 7.1), 1.2 * np.sin(2 * np.pi * t / 4.3 + 2) + 1.8 * emph], 1)
    faces = musetalk.LipSync().frames(voice[: int(total * sr) + sr], sr, pres.face_crop(), progress=progress)
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{size}x{size}", "-r", str(FPS), "-i", "-",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "16", "-preset", "veryfast", "-movflags", "+faststart", str(out_mp4)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        face = None
        for i in range(n):
            face = next(faces, face)  # the audio can end a frame early: hold the last mouth
            f = pres.frame(pres.with_mouth(face), float(blink[i]), float(emph[i]), float(rot[i]), (float(sway[i, 0]), float(sway[i, 1])))
            if size != SIZE:
                f = pres.cv2.resize(f, (size, size), interpolation=pres.cv2.INTER_AREA)
            proc.stdin.write(f.tobytes())
    finally:
        proc.stdin.close()
        proc.wait()
    if proc.returncode:
        raise RuntimeError("ffmpeg failed while writing the presenter clip")
