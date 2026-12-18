"""One-shot real pipeline test on the local video using .env keys (0 AWS/Supabase calls)."""

from __future__ import annotations

from io import BytesIO
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

# Load .env without printing secrets
env_path = ROOT / ".env"
if env_path.exists():
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ[k.strip()] = v.strip().strip('"').strip("'")

os.environ.setdefault(
    "FFMPEG_BIN",
    r"C:\Users\Siddh\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg_Microsoft.Winget.Source_8wekyb3d8bbwe\ffmpeg-9.1-full_build\bin\ffmpeg.exe",
)
os.environ.setdefault("MEDIA_BUCKET", "local-one-shot")

from functions.step_preprocess import app as prep_app
from functions.step_transcribe import app as stt_app
from functions.step_agent_grounding import app as ground_app
from shared.config import get_settings


class LocalS3:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def put_object(self, Bucket: str, Key: str, Body: bytes, **kwargs) -> None:
        self.objects[Key] = Body if isinstance(Body, bytes) else Body.encode("utf-8")

    def get_object(self, Bucket: str, Key: str) -> dict:
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": BytesIO(self.objects[Key])}

    def upload_file(self, Filename: str, Bucket: str, Key: str, **kwargs) -> None:
        self.objects[Key] = Path(Filename).read_bytes()

    def download_file(self, Bucket: str, Key: str, Filename: str) -> None:
        if Key not in self.objects:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        Path(Filename).write_bytes(self.objects[Key])


def main() -> None:
    get_settings.cache_clear()
    videos = sorted(ROOT.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not videos:
        raise FileNotFoundError("No .mp4 file found in workspace root.")

    video_path = Path(sys.argv[1]) if len(sys.argv) > 1 else videos[0]
    recipe_id = "one-shot-test"
    job_id = "job-oneshot-1"
    raw_key = f"raw-videos/{recipe_id}/clip-1.mp4"

    s3 = LocalS3()
    s3.upload_file(str(video_path), "local-one-shot", raw_key)

    report: dict = {"video": video_path.name, "size_bytes": video_path.stat().st_size}

    with (
        patch.object(prep_app, "get_s3_client", return_value=s3),
        patch.object(stt_app, "get_s3_client", return_value=s3),
        patch.object(ground_app, "get_s3_client", return_value=s3),
    ):
        try:
            prep = prep_app.run_preprocess(recipe_id, 1, job_id, raw_key)
            report["preprocess"] = {
                "audio_bytes": len(s3.objects[prep["audio_key"]]),
                "working_video_bytes": len(s3.objects[prep["working_video_key"]]),
                "storyboard_bytes": len(s3.objects[prep["storyboard_key"]]),
                "spikes_sec": prep["spikes_sec"],
            }

            stt = stt_app.run_transcribe(job_id, prep["audio_key"])
            report["transcribe"] = {
                "provider": stt["transcript"].get("provider"),
                "model": stt["transcript"].get("model"),
                "text": stt["transcript"].get("text"),
                "word_count": len(stt["transcript"].get("words") or []),
            }

            grounded = ground_app.run_agent_grounding(
                recipe_id=recipe_id,
                clip_index=1,
                job_id=job_id,
                working_video_key=prep["working_video_key"],
                storyboard_key=prep["storyboard_key"],
                transcript=stt["transcript"],
                spikes_sec=prep["spikes_sec"],
            )
            report["grounding"] = grounded
            report["status"] = "success"
        except Exception as exc:
            report["status"] = "failed"
            report["error"] = f"{type(exc).__name__}: {exc}"

    out_path = ROOT / "tmp_one_shot_result.json"
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    # Save generated media artifacts locally so the user can inspect all outputs
    out_dir = ROOT / "tmp_outputs"
    for key, data in s3.objects.items():
        if key.startswith(("working-videos/", "storyboards/", "frames/", "transcripts/", "meta/")):
            dest = out_dir / key
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)

    print(f"Status: {report['status']} | Saved: {out_path} | Artifacts: {out_dir}")


if __name__ == "__main__":
    main()
