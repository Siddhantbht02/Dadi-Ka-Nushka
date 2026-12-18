"""Lambda Function URL handler for POST /recipes, POST /recipes/{id}/finalize, GET /recipe."""

from datetime import datetime, timezone
import re
from typing import Any
import uuid
from pydantic import ValidationError

from shared.http import ApiError, error_response, json_response, parse_json_body, verify_supabase_jwt
from shared.schemas import CreateRecipeRequest
from shared.storage import cloudfront_url
from shared.supabase_db import SupabaseDB


def _slugify(title: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:32] or "recipe"
    return f"{slug}-{uuid.uuid4().hex[:6]}"


def _handle_create(user_id: str, event: dict[str, Any]) -> dict[str, Any]:
    body = parse_json_body(event)
    try:
        req = CreateRecipeRequest.model_validate(body)
    except ValidationError as exc:
        raise ApiError(400, "VALIDATION_ERROR", str(exc)) from exc

    now = datetime.now(timezone.utc).isoformat()
    recipe_id = _slugify(req.title)
    db = SupabaseDB()
    created = db.create_recipe({
        "id": recipe_id,
        "user_id": user_id,
        "title": req.title,
        "language": req.language,
        "status": "draft",
        "clip_count": 0,
        "steps": [],
        "created_at": now,
        "updated_at": now,
    })
    return json_response(201, {
        "recipe_id": created["id"],
        "status": created["status"],
        "created_at": created["created_at"],
    })


def _handle_finalize(user_id: str, recipe_id: str) -> dict[str, Any]:
    db = SupabaseDB()
    recipe = db.get_recipe(recipe_id, user_id=user_id)
    if not recipe:
        raise ApiError(404, "NOT_FOUND", f"Recipe '{recipe_id}' not found.")

    raw_steps = list(recipe.get("steps") or [])
    ordered = sorted(raw_steps, key=lambda s: (int(s.get("clip_index", 1)), float(s.get("start_sec", 0.0))))
    renumbered = []
    for idx, step in enumerate(ordered, start=1):
        renumbered.append({**step, "step_number": idx})

    now = datetime.now(timezone.utc).isoformat()
    db.update_recipe(
        recipe_id,
        {"status": "ready", "steps": renumbered, "updated_at": now},
    )
    return json_response(200, {
        "recipe_id": recipe_id,
        "status": "ready",
        "total_steps": len(renumbered),
    })


def _handle_get(user_id: str, recipe_id: str) -> dict[str, Any]:
    db = SupabaseDB()
    recipe = db.get_recipe(recipe_id, user_id=user_id)
    if not recipe:
        raise ApiError(404, "NOT_FOUND", f"Recipe '{recipe_id}' not found.")

    enriched_steps = []
    for step in recipe.get("steps") or []:
        enriched_steps.append({
            **step,
            "clip_video_url": cloudfront_url(step["clip_video_key"]),
            "reference_frame_url": cloudfront_url(step["reference_frame_key"]),
        })

    return json_response(200, {
        "recipe_id": recipe["id"],
        "user_id": recipe["user_id"],
        "title": recipe["title"],
        "language": recipe["language"],
        "status": recipe["status"],
        "clip_count": recipe["clip_count"],
        "created_at": recipe["created_at"],
        "updated_at": recipe["updated_at"],
        "steps": enriched_steps,
    })


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    try:
        user_id = verify_supabase_jwt(event)
        http = (event.get("requestContext") or {}).get("http") or {}
        method = http.get("method", "GET").upper()
        path = http.get("path", "/")
        qs = event.get("queryStringParameters") or {}

        if method == "POST" and path.rstrip("/") == "/recipes":
            return _handle_create(user_id, event)

        finalize_match = re.match(r"^/recipes/([^/]+)/finalize/?$", path)
        if method == "POST" and finalize_match:
            return _handle_finalize(user_id, finalize_match.group(1))

        if method == "GET" and path.rstrip("/") == "/recipe":
            recipe_id = qs.get("recipe_id", "")
            if not recipe_id:
                raise ApiError(400, "VALIDATION_ERROR", "Missing recipe_id query parameter.")
            return _handle_get(user_id, recipe_id)

        raise ApiError(404, "NOT_FOUND", f"Unsupported route: {method} {path}")
    except ApiError as err:
        return error_response(err.status_code, err.code, err.message)
