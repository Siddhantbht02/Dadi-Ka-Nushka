"""Zero-quota local end-to-end verification of all 7 API routes and multi-clip ingestion."""

from __future__ import annotations

import base64
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import MagicMock, patch
import jwt
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

os.environ.setdefault("MEDIA_BUCKET", "local-test-bucket")
os.environ.setdefault("CLOUDFRONT_DOMAIN", "d123.cloudfront.net")
os.environ.setdefault("SUPABASE_URL", "https://local.supabase.co")
os.environ.setdefault("SUPABASE_SERVICE_ROLE_KEY", "local-service-key")
os.environ.setdefault("SUPABASE_JWT_SECRET", "local-test-jwt-secret-at-least-32-bytes!!")
os.environ.setdefault("GEMINI_API_KEY", "local-gemini-key")

from functions.api_recipes import app as recipes_app
from functions.api_upload_url import app as upload_app
from functions.api_status import app as status_app
from functions.api_override import app as override_app
from functions.api_check_pan import app as check_pan_app
from functions.ingest_worker import app as ingest_app
from shared.config import get_settings
from shared.schemas import SAFETY_NOTE


class InMemorySupabase:
    def __init__(self) -> None:
        self.recipes: dict[str, dict] = {}
        self.jobs: dict[str, dict] = {}

    def create_recipe(self, row: dict) -> dict:
        self.recipes[row["id"]] = dict(row)
        return self.recipes[row["id"]]

    def get_recipe(self, recipe_id: str, user_id: str | None = None) -> dict | None:
        rec = self.recipes.get(recipe_id)
        if not rec or (user_id and rec["user_id"] != user_id):
            return None
        return dict(rec)

    def update_recipe(self, recipe_id: str, patch: dict) -> dict:
        self.recipes[recipe_id].update(patch)
        return dict(self.recipes[recipe_id])

    def create_clip_job(self, row: dict) -> dict:
        self.jobs[row["job_id"]] = dict(row)
        return self.jobs[row["job_id"]]

    def get_clip_job(self, job_id: str, user_id: str | None = None) -> dict | None:
        job = self.jobs.get(job_id)
        if not job or (user_id and job["user_id"] != user_id):
            return None
        return dict(job)

    def get_clip_job_by_raw_key(self, raw_video_key: str) -> dict | None:
        for job in self.jobs.values():
            if job.get("raw_video_key") == raw_video_key:
                return dict(job)
        return None

    def update_clip_job(self, job_id: str, patch: dict) -> dict:
        self.jobs[job_id].update(patch)
        return dict(self.jobs[job_id])


class InMemoryS3:
    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def generate_presigned_url(self, operation: str, Params: dict, ExpiresIn: int = 900) -> str:
        return f"https://s3.local/{Params['Bucket']}/{Params['Key']}?expires={ExpiresIn}"

    def put_object(self, Bucket: str, Key: str, Body: bytes, **kwargs) -> None:
        self.objects[Key] = Body if isinstance(Body, bytes) else Body.encode("utf-8")

    def get_object(self, Bucket: str, Key: str) -> dict:
        return {"Body": BytesIO(self.objects[Key])}

    def upload_file(self, Filename: str, Bucket: str, Key: str, **kwargs) -> None:
        self.objects[Key] = Path(Filename).read_bytes()

    def download_file(self, Bucket: str, Key: str, Filename: str) -> None:
        Path(Filename).write_bytes(self.objects.get(Key, b"fake-media"))


def main() -> None:
    get_settings.cache_clear()
    db = InMemorySupabase()
    s3 = InMemoryS3()
    token = jwt.encode(
        {"sub": "user-demo-1", "aud": "authenticated"},
        os.environ["SUPABASE_JWT_SECRET"],
        algorithm="HS256",
    )
    auth_headers = {"Authorization": f"Bearer {token}"}

    buf = BytesIO()
    Image.new("RGB", (640, 480), color=(210, 120, 40)).save(buf, format="JPEG")
    sample_jpeg = buf.getvalue()

    def fake_preprocess(recipe_id: str, clip_index: int, job_id: str, raw_key: str) -> dict:
        w_key = f"working-videos/{recipe_id}/clip-{clip_index}.mp4"
        s_key = f"storyboards/{recipe_id}/clip-{clip_index}-grid.jpg"
        a_key = f"audio/{job_id}.wav"
        s3.put_object("local-test-bucket", w_key, b"fake-720p-mp4")
        s3.put_object("local-test-bucket", s_key, sample_jpeg)
        s3.put_object("local-test-bucket", a_key, b"fake-16k-wav")
        return {
            "audio_key": a_key,
            "working_video_key": w_key,
            "storyboard_key": s_key,
            "spikes_sec": [12.0, 42.5],
        }

    def fake_grounding(**kw) -> dict:
        clip_idx = kw["clip_index"]
        frame_key = f"frames/{kw['recipe_id']}/clip{clip_idx}_step1_target.jpg"
        s3.put_object("local-test-bucket", frame_key, sample_jpeg)
        return {
            "needs_review": False,
            "steps": [{
                "step_number": 1,
                "clip_index": clip_idx,
                "clip_video_key": kw["working_video_key"],
                "start_sec": 10.0,
                "end_sec": 22.5,
                "trigger_type": "vague_quantity" if clip_idx == 1 else "silent_gesture",
                "original_quote": "thoda sa ghee" if clip_idx == 1 else "[Silent action detected in video]",
                "translated_action": "Add 2 tbsp ghee" if clip_idx == 1 else "Sprinkle 1/2 tsp cardamom",
                "estimated": True,
                "confidence": "medium",
                "visual_cue_label": "Before milk" if clip_idx == 1 else "Cardamom added",
                "reference_frame_key": frame_key,
                "sensory_checklist": ["Glossy orange colour"],
                "user_override": None,
                "needs_review": False,
            }],
        }

    with (
        patch.object(recipes_app, "SupabaseDB", return_value=db),
        patch.object(upload_app, "SupabaseDB", return_value=db),
        patch.object(upload_app, "get_s3_client", return_value=s3),
        patch.object(status_app, "SupabaseDB", return_value=db),
        patch.object(override_app, "SupabaseDB", return_value=db),
        patch.object(check_pan_app, "SupabaseDB", return_value=db),
        patch.object(check_pan_app, "get_s3_client", return_value=s3),
        patch.object(
            check_pan_app,
            "_call_check_pan_vlm",
            return_value=json.dumps({
                "verdict": "not_ready",
                "advisory": True,
                "reason": "Visible moisture remains.",
                "next_action": "Saute 3 more minutes.",
                "safety_note": SAFETY_NOTE,
            }),
        ),
        patch.object(ingest_app, "SupabaseDB", return_value=db),
        patch.object(ingest_app, "run_preprocess", side_effect=fake_preprocess),
        patch.object(
            ingest_app,
            "run_transcribe",
            return_value={"transcript_key": "transcripts/sha.json", "cached": True, "transcript": {"words": []}},
        ),
        patch.object(ingest_app, "run_agent_grounding", side_effect=fake_grounding),
        patch("functions.step_finalize_clip.app.SupabaseDB", return_value=db),
    ):
        # 1. POST /recipes
        r1 = json.loads(recipes_app.lambda_handler({
            "headers": auth_headers,
            "requestContext": {"http": {"method": "POST", "path": "/recipes"}},
            "body": json.dumps({"title": "Dadi's Gajar Ka Halwa", "language": "hinglish"}),
        }, None)["body"])
        recipe_id = r1["recipe_id"]

        # 2. Upload 2 clips + trigger ingest_worker
        job_ids = []
        for clip_idx in (1, 2):
            up = json.loads(upload_app.lambda_handler({
                "headers": auth_headers,
                "requestContext": {"http": {"method": "POST", "path": f"/recipes/{recipe_id}/upload-url"}},
                "body": json.dumps({
                    "clip_index": clip_idx,
                    "content_type": "video/mp4",
                    "file_size_bytes": 1024000,
                    "duration_sec": 60,
                    "consent_accepted": True,
                }),
            }, None)["body"])
            job_ids.append(up["job_id"])
            ingest_app.lambda_handler({"Records": [{"s3": {"object": {"key": up["video_key"]}}}]}, None)

        # 3. GET /status
        st = json.loads(status_app.lambda_handler({
            "headers": auth_headers,
            "queryStringParameters": {"job_id": job_ids[0]},
        }, None)["body"])
        assert st["status"] == "clip_ready"

        # 4. POST /recipes/{id}/finalize
        fin = json.loads(recipes_app.lambda_handler({
            "headers": auth_headers,
            "requestContext": {"http": {"method": "POST", "path": f"/recipes/{recipe_id}/finalize"}},
        }, None)["body"])
        assert fin["status"] == "ready" and fin["total_steps"] == 2

        # 5. POST /override
        ov = json.loads(override_app.lambda_handler({
            "headers": auth_headers,
            "body": json.dumps({"recipe_id": recipe_id, "step_number": 2, "custom_note": "Induction"}),
        }, None)["body"])
        assert ov["updated"] is True

        # 6. GET /recipe
        full = json.loads(recipes_app.lambda_handler({
            "headers": auth_headers,
            "requestContext": {"http": {"method": "GET", "path": "/recipe"}},
            "queryStringParameters": {"recipe_id": recipe_id},
        }, None)["body"])
        assert [s["step_number"] for s in full["steps"]] == [1, 2]
        assert full["steps"][0]["clip_video_url"].startswith("https://d123.cloudfront.net/")

        # 7. POST /check-pan
        pan = json.loads(check_pan_app.lambda_handler({
            "headers": auth_headers,
            "body": json.dumps({
                "recipe_id": recipe_id,
                "step_number": 1,
                "image_base64": base64.b64encode(sample_jpeg).decode("ascii"),
            }),
        }, None)["body"])
        assert pan["verdict"] == "not_ready" and pan["advisory"] is True

    print("ALL 7 ENDPOINTS + 2-CLIP INGESTION VERIFIED LOCALLY (0 API / 0 AWS QUOTA USED).")


if __name__ == "__main__":
    main()
