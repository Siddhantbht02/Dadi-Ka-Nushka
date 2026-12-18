"""Lambda Function URL handler for POST /recipes/{recipe_id}/upload-url."""

from datetime import datetime, timezone
import re
from typing import Any
import uuid
from pydantic import ValidationError

from shared.config import get_settings
from shared.http import ApiError, error_response, json_response, parse_json_body, verify_supabase_jwt
from shared.schemas import UploadUrlRequest
from shared.storage import get_s3_client
from shared.supabase_db import SupabaseDB

MAX_FILE_BYTES = 209_715_200  # 200 MB
MAX_DURATION_SEC = 300.0      # 5 minutes
ALLOWED_MIME_TYPES = {"video/mp4", "video/quicktime", "video/webm"}


def _extract_recipe_id(event: dict[str, Any]) -> str:
    path = ((event.get("requestContext") or {}).get("http") or {}).get("path", "")
    match = re.match(r"^/recipes/([^/]+)/upload-url/?$", path)
    if match:
        return match.group(1)
    qs = event.get("queryStringParameters") or {}
    if qs.get("recipe_id"):
        return qs["recipe_id"]
    raise ApiError(400, "VALIDATION_ERROR", "Missing recipe_id in path.")


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    try:
        user_id = verify_supabase_jwt(event)
        recipe_id = _extract_recipe_id(event)
        body = parse_json_body(event)

        if body.get("consent_accepted") is not True:
            raise ApiError(
                400,
                "CONSENT_REQUIRED",
                "Third-party AI processing consent must be accepted prior to upload.",
            )

        try:
            req = UploadUrlRequest.model_validate(body)
        except ValidationError as exc:
            raise ApiError(400, "VALIDATION_ERROR", str(exc)) from exc

        if req.file_size_bytes > MAX_FILE_BYTES:
            raise ApiError(400, "FILE_TOO_LARGE", "Clip exceeds maximum size of 200 MB (209,715,200 bytes).")
        if req.duration_sec > MAX_DURATION_SEC:
            raise ApiError(400, "CLIP_TOO_LONG", "Clip duration must be <= 300 seconds.")
        if req.content_type not in ALLOWED_MIME_TYPES:
            raise ApiError(400, "UNSUPPORTED_MEDIA_TYPE", f"Unsupported content_type: {req.content_type}")

        db = SupabaseDB()
        recipe = db.get_recipe(recipe_id, user_id=user_id)
        if not recipe:
            raise ApiError(404, "NOT_FOUND", f"Recipe '{recipe_id}' not found.")

        settings = get_settings()
        s3 = get_s3_client()
        job_id = f"job-{uuid.uuid4().hex[:12]}"
        video_key = f"raw-videos/{recipe_id}/clip-{req.clip_index}.mp4"
        now = datetime.now(timezone.utc).isoformat()

        db.create_clip_job({
            "job_id": job_id,
            "recipe_id": recipe_id,
            "user_id": user_id,
            "clip_index": req.clip_index,
            "status": "uploaded",
            "raw_video_key": video_key,
            "created_at": now,
            "updated_at": now,
        })

        upload_url = s3.generate_presigned_url(
            "put_object",
            Params={
                "Bucket": settings.media_bucket,
                "Key": video_key,
                "ContentType": req.content_type,
                "ContentLength": req.file_size_bytes,
            },
            ExpiresIn=900,
        )

        return json_response(200, {
            "job_id": job_id,
            "upload_url": upload_url,
            "video_key": video_key,
            "expires_in_sec": 900,
        })
    except ApiError as err:
        return error_response(err.status_code, err.code, err.message)
