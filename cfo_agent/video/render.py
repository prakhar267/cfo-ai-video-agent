"""Compose animated slides + narration into an MP4 with burnt-in captions and an SRT file.

Per slide: an intro animation (a chapter title card then the page building up, or kinetic text on a
story card) plays under the first sentence, then the finished slide holds for the rest of the narration.
Per sentence: caption (PIL) + TTS audio -> one short MP4 segment, so there is exactly one SRT
cue per sentence. Segments are concatenated losslessly with ffmpeg's concat demuxer.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import textwrap
from pathlib import Path

from matplotlib import font_manager
from PIL import Image, ImageDraw, ImageFont

from cfo_agent import fmt
from cfo_agent.video import tts
from cfo_agent.video.slides import CAPTION_TOP, FPS, H, INK, W, draw, render_slide

PAD = 0.25  # seconds of silence after each sentence


def _font(size: int, bold: bool = False):
    path = font_manager.findfont(font_manager.FontProperties(family="DejaVu Sans", weight="bold" if bold else "normal"))
    return ImageFont.truetype(path, size)


def _caption(base: Path, text: str, out: Path) -> Path:
    img = Image.open(base).convert("RGB")
    draw = ImageDraw.Draw(img)
    font = _font(23)
    lines = textwrap.wrap(text, 92)[:3]
    lh = 31
    y = CAPTION_TOP + (H - CAPTION_TOP - lh * len(lines)) // 2 + 2
    ink = tuple(int(INK[i:i + 2], 16) for i in (1, 3, 5))
    for ln in lines:
        w = draw.textlength(ln, font=font)
        draw.text(((W - w) / 2, y), ln, font=font, fill=ink)
        y += lh
    img.save(out)
    return out


def _duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def _ts(t: float) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s % 1) * 1000)) % 1000:03d}"


def engine() -> str:
    """'motion' (explainer-style motion graphics via HyperFrames; needs Node) or 'slides' (matplotlib, Python only)."""
    from cfo_agent.video import motion
    return os.environ.get("CFO_VIDEO_ENGINE") or ("motion" if motion.available() else "slides")


def render_video(report: dict, out_dir: Path, provider: str | None = None, progress=None) -> dict:
    for s in report["slides"]:  # '$51.0K' reads and shows as '$51K'
        s["narration"] = [fmt.trim0(x) for x in s["narration"]]
    out_dir.mkdir(parents=True, exist_ok=True)
    if engine() == "motion":
        try:
            return _render_motion(report, out_dir, provider, progress)
        except (RuntimeError, OSError, subprocess.CalledProcessError) as ex:  # fall back to the Python-only renderer
            print(f"motion render failed, using slides: {ex}"[:500])
            shutil.rmtree(out_dir / "_motion", ignore_errors=True)
    return _render_slides(report, out_dir, provider, progress)


def _render_motion(report: dict, out_dir: Path, provider: str | None, progress) -> dict:
    from cfo_agent.video import motion
    provider = provider or tts.pick_provider()
    proj = out_dir / "_motion"
    plan = motion.build_project(report, proj, provider, progress)
    raw = proj / "render.mp4"
    motion.render(proj, raw, progress)
    stem = _stem(report)
    srt_path = out_dir / f"{stem}.srt"
    srt_path.write_text("\n".join(f"{n}\n{_ts(a)} --> {_ts(b)}\n{text}\n" for n, (a, b, text) in enumerate(plan["cues"], 1)))
    mp4 = out_dir / f"{stem}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(raw), "-i", str(srt_path), "-map", "0", "-map", "1", "-c", "copy",
                    "-c:s", "mov_text", "-metadata:s:s:0", f"language={'hin' if report.get('lang') == 'hi' else 'eng'}", "-movflags", "+faststart", str(mp4)], check=True)
    if progress:
        progress(0.97, "Saving chapters")
    thumbs = motion.thumbnails(mp4, plan["scenes"], out_dir / "slides")
    for s, th in zip(report["slides"], thumbs):
        s["image"] = Path(th).name
    shutil.rmtree(proj, ignore_errors=True)
    transcript = out_dir / f"{stem}_transcript.md"
    head = report.get("title") if report.get("custom") else f"{report['entity']} - {report['period_display']} vs {report['compare_display']}"
    transcript.write_text(f"# {head}\n\n" + "\n".join(f"## {s['title']}\n\n" + " ".join(s["narration"]) + "\n" for s in report["slides"]))
    (out_dir / "report.json").write_text(json.dumps(report, indent=1, default=str))
    return {"video": mp4.name, "srt": srt_path.name, "transcript": transcript.name, "duration_s": round(plan["total"], 1),
            "slides": thumbs, "tts": provider, "engine": "motion"}


def _render_slides(report: dict, out_dir: Path, provider: str | None = None, progress=None) -> dict:
    work = out_dir / "_work"
    work.mkdir(exist_ok=True)
    provider = provider or tts.pick_provider()
    slides = report["slides"]
    total_sentences = sum(len(s["narration"]) for s in slides)
    segments, srt, t, n = [], [], 0.0, 0
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "128k", "-ac", "1", "-ar", "44100"]
    for i, slide in enumerate(slides, start=1):
        frames = render_slide(report, slide, i, len(slides), work)
        slide["image"] = frames[-1].name
        anim_s = len(frames) / FPS
        for j, sentence in enumerate(slide["narration"]):
            n += 1
            if progress:
                progress(n / total_sentences, f"Slide {i}/{len(slides)}: {slide['title']}")
            audio = tts.synth(sentence, work / f"a_{i:02d}_{j:02d}", provider, report.get("voice"))
            dur = _duration(audio) + PAD
            seg = work / f"s_{i:02d}_{j:02d}.mp4"
            audio_f = f"[1:a]aresample=44100,apad=pad_dur={PAD}[a]"
            if j == 0:  # intro animation, then hold the finished slide
                for f, fr in enumerate(frames):
                    _caption(fr, sentence, work / f"c_{i:02d}_{f:03d}.png")
                dur = max(dur, anim_s + 0.4)
                subprocess.run([
                    "ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-i", str(work / f"c_{i:02d}_%03d.png"), "-i", str(audio),
                    "-filter_complex", f"[0:v]tpad=stop_mode=clone:stop_duration={dur:.3f}[v];{audio_f}",
                    "-map", "[v]", "-map", "[a]", "-t", f"{dur:.3f}", *enc, str(seg)], check=True)
            else:
                frame = _caption(frames[-1], sentence, work / f"f_{i:02d}_{j:02d}.png")
                subprocess.run([
                    "ffmpeg", "-v", "error", "-y", "-loop", "1", "-framerate", str(FPS), "-i", str(frame), "-i", str(audio),
                    "-filter_complex", audio_f, "-map", "0:v", "-map", "[a]", "-t", f"{dur:.3f}",
                    *enc, str(seg)], check=True)
            dur = _duration(seg)
            srt.append(f"{n}\n{_ts(t)} --> {_ts(t + dur - PAD)}\n{sentence}\n")
            segments.append(seg)
            t += dur

    stem = _stem(report)
    lst = work / "segments.txt"
    lst.write_text("".join(f"file '{s.name}'\n" for s in segments))
    srt_path = out_dir / f"{stem}.srt"
    srt_path.write_text("\n".join(srt))
    mp4 = out_dir / f"{stem}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(srt_path),
                    "-map", "0", "-map", "1", "-c", "copy", "-c:s", "mov_text", "-metadata:s:s:0", "language=eng",
                    "-movflags", "+faststart", str(mp4)], check=True)

    # keep slide images (for thumbnails / PDF pack), drop intermediates
    slides_dir = out_dir / "slides"
    slides_dir.mkdir(exist_ok=True)
    for i, s in enumerate(slides, start=1):
        shutil.copy(work / s["image"], slides_dir / f"slide_{i:02d}.png")
        s["image"] = f"slide_{i:02d}.png"
    shutil.rmtree(work, ignore_errors=True)

    transcript = out_dir / f"{stem}_transcript.md"
    head = report.get("title") if report.get("custom") else f"{report['entity']} - {report['period_display']} vs {report['compare_display']}"
    transcript.write_text(f"# {head}\n\n" + "\n".join(
        f"## {s['title']}\n\n" + " ".join(s["narration"]) + "\n" for s in slides))
    (out_dir / "report.json").write_text(json.dumps(report, indent=1, default=str))
    return {"video": mp4.name, "srt": srt_path.name, "transcript": transcript.name, "duration_s": round(t, 1),
            "slides": [f"slides/{s['image']}" for s in slides], "tts": provider}


def _stem(report: dict) -> str:
    stem = f"{report['entity'].replace(' ', '_')}_{report['period']}_vs_{report['compare_period']}"
    return stem + "_custom" if report.get("custom") else stem


def render_slides_only(report: dict, out_dir: Path) -> list[Path]:
    """Finished slide images only (no ffmpeg, no voice), for hosts that cannot encode video: the web app shows
    them as a presentation and the browser reads ``slide['narration']`` aloud. Writes only under ``out_dir``."""
    out_dir = Path(out_dir)
    slides_dir = out_dir / "slides"
    slides_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, slide in enumerate(report["slides"], start=1):
        path = draw(report, slide, i, len(report["slides"]), 1.0, slides_dir / f"slide_{i:02d}.png")
        slide["image"] = path.name
        paths.append(path)
    (out_dir / "report.json").write_text(json.dumps(report, indent=1, default=str))
    return paths
