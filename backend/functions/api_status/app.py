"""Lambda Function URL handler for GET /status?job_id={id}."""

from typing import Any

from shared.http import ApiError, error_response, json_response, verify_supabase_jwt
from shared.supabase_db import SupabaseDB


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    try:
        user_id = verify_supabase_jwt(event)
        qs = event.get("queryStringParameters") or {}
        job_id = qs.get("job_id", "").strip()
        if not job_id:
            raise ApiError(400, "VALIDATION_ERROR", "Missing job_id query parameter.")

        db = SupabaseDB()
        job = db.get_clip_job(job_id, user_id=user_id)
        if not job:
            raise ApiError(404, "NOT_FOUND", f"Job '{job_id}' not found.")

        return json_response(200, {
            "job_id": job["job_id"],
            "recipe_id": job["recipe_id"],
            "clip_index": job["clip_index"],
            "status": job["status"],
            "error": job.get("error"),
        })
    except ApiError as err:
        return error_response(err.status_code, err.code, err.message)
