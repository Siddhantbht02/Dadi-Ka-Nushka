"""Phase 1: Deterministic FFmpeg preprocessing Lambda."""

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any

from shared.config import get_settings
from shared.storage import get_s3_client

FFMPEG_BIN = os.environ.get("FFMPEG_BIN", "/opt/bin/ffmpeg")
if not Path(FFMPEG_BIN).exists():
    FFMPEG_BIN = shutil.which("ffmpeg") or "ffmpeg"


def build_audio_cmd(input_path: str, output_wav: str) -> list[str]:
    return [
        FFMPEG_BIN, "-y", "-i", input_path,
        "-vn", "-ac", "1", "-ar", "16000", "-acodec", "pcm_s16le",
        output_wav,
    ]


def build_working_video_cmd(input_path: str, output_mp4: str) -> list[str]:
    return [
        FFMPEG_BIN, "-y", "-i", input_path,
        "-vf", "scale=-2:720",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "26",
        "-c:a", "aac", "-b:a", "96k",
        "-movflags", "+faststart",
        output_mp4,
    ]


def build_scene_spikes_cmd(input_path: str, threshold: float = 0.3) -> list[str]:
    return [
        FFMPEG_BIN, "-i", input_path,
        "-vf", f"select='gt(scene,{threshold})',showinfo",
        "-f", "null", "-",
    ]


def _default_font_file() -> str | None:
    candidates = [
        "/opt/fonts/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return path.replace(":", "\\:")
    return None


def build_storyboard_cmd(input_path: str, output_jpg: str) -> list[str]:
    font = _default_font_file()
    font_opt = f"fontfile='{font}':" if font else ""
    vf = (
        "fps=1/3,scale=240:-2,"
        f"drawtext={font_opt}text='%{{pts\\:hms}}':"
        "x=8:y=8:fontsize=16:fontcolor=white:box=1:boxcolor=black@0.65,"
        "tile=10x10"
    )
    return [
        FFMPEG_BIN, "-y", "-i", input_path,
        "-vf", vf, "-frames:v", "1", "-update", "1", "-q:v", "3",
        output_jpg,
    ]


def parse_scene_spikes(ffmpeg_stderr: str) -> list[float]:
    """Extract pts_time timestamps from FFmpeg showinfo stderr output."""
    matches = re.findall(r"pts_time:([0-9]+(?:\.[0-9]+)?)", ffmpeg_stderr)
    return sorted({round(float(m), 2) for m in matches})


def run_preprocess(recipe_id: str, clip_index: int, job_id: str, raw_video_key: str) -> dict[str, Any]:
    """Download raw clip, run FFmpeg extractions, upload outputs, and clean /tmp."""
    settings = get_settings()
    s3 = get_s3_client()
    work_dir = Path("/tmp") / f"prep_{job_id}"
    work_dir.mkdir(parents=True, exist_ok=True)

    raw_path = work_dir / "raw.mp4"
    audio_path = work_dir / "audio.wav"
    working_path = work_dir / "working.mp4"
    storyboard_path = work_dir / "storyboard.jpg"
    spikes_path = work_dir / "spikes.json"

    try:
        s3.download_file(settings.media_bucket, raw_video_key, str(raw_path))

        subprocess.run(build_audio_cmd(str(raw_path), str(audio_path)), check=True, capture_output=True)
        subprocess.run(build_working_video_cmd(str(raw_path), str(working_path)), check=True, capture_output=True)
        spike_proc = subprocess.run(
            build_scene_spikes_cmd(str(working_path)),
            check=False,
            capture_output=True,
            text=True,
        )
        spikes = parse_scene_spikes(spike_proc.stderr or "")
        spikes_path.write_text(json.dumps({"spikes_sec": spikes}), encoding="utf-8")

        subprocess.run(build_storyboard_cmd(str(working_path), str(storyboard_path)), check=True, capture_output=True)

        audio_key = f"audio/{job_id}.wav"
        working_key = f"working-videos/{recipe_id}/clip-{clip_index}.mp4"
        spikes_key = f"meta/{recipe_id}/clip-{clip_index}-spikes.json"
        storyboard_key = f"storyboards/{recipe_id}/clip-{clip_index}-grid.jpg"

        s3.upload_file(str(audio_path), settings.media_bucket, audio_key)
        s3.upload_file(
            str(working_path),
            settings.media_bucket,
            working_key,
            ExtraArgs={"ContentType": "video/mp4"},
        )
        s3.upload_file(
            str(spikes_path),
            settings.media_bucket,
            spikes_key,
            ExtraArgs={"ContentType": "application/json"},
        )
        s3.upload_file(
            str(storyboard_path),
            settings.media_bucket,
            storyboard_key,
            ExtraArgs={"ContentType": "image/jpeg"},
        )

        return {
            "audio_key": audio_key,
            "working_video_key": working_key,
            "spikes_key": spikes_key,
            "storyboard_key": storyboard_key,
            "spikes_sec": spikes,
        }
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return run_preprocess(
        recipe_id=event["recipe_id"],
        clip_index=int(event["clip_index"]),
        job_id=event["job_id"],
        raw_video_key=event["raw_video_key"],
    )
