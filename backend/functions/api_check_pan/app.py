"""Phase 4: Non-agentic Check with Dadi Lambda Function URL (POST /check-pan)."""

import base64
from io import BytesIO
import json
import re
import time
from typing import Any
import httpx
from PIL import Image
from pydantic import ValidationError

from shared.config import get_settings
from shared.http import ApiError, error_response, json_response, parse_json_body, verify_supabase_jwt
from shared.schemas import CheckPanRequest, PanCheckVerdict, SAFETY_NOTE
from shared.storage import get_s3_client
from shared.supabase_db import SupabaseDB

_STATUS_TO_VERDICT = {
    "ready": "ready",
    "keep_cooking": "not_ready",
    "needs_adjustment": "not_ready",
    "unclear": "unclear",
}


def resize_pan_image(raw_bytes: bytes, max_dim: int = 1024) -> bytes:
    """Resize user pan photo with Pillow (max 1024px) and re-encode as JPEG."""
    with Image.open(BytesIO(raw_bytes)) as img:
        rgb = img.convert("RGB")
        rgb.thumbnail((max_dim, max_dim))
        out = BytesIO()
        rgb.save(out, format="JPEG", quality=85)
        return out.getvalue()


def _strip_json_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _call_check_pan_vlm(
    user_jpeg_b64: str,
    ref_jpeg_b64: str,
    step_action: str,
    original_quote: str = "",
    sensory_checklist: list[str] | None = None,
    phase: str = "cook",
    error_hint: str | None = None,
) -> str:
    settings = get_settings()
    checklist_json = json.dumps(sensory_checklist or [])
    prompt = (
        "You are a warm, sharp-eyed cooking coach inside \"Dadi Ka Nuskha\" helping a home cook "
        "check if their pan/bowl matches the target stage of a recipe.\n\n"
        "You will receive TWO images and step context:\n"
        "1. IMAGE 1 (REFERENCE): The target frame from the original recipe video.\n"
        "2. IMAGE 2 (USER LIVE): The user's current pan/bowl photo or webcam frame.\n"
        "3. Step details:\n"
        f"   - Step instruction (`translated_action`): {step_action}\n"
        f"   - Spoken cue (`original_quote`): {original_quote}\n"
        f"   - Visual & sensory checklist (`sensory_checklist`): {checklist_json}\n"
        f"   - Phase (`phase`): {phase}\n\n"
        "### Rules (Follow Strictly)\n"
        "1. **Judge only visible evidence:** Focus on color/browning, texture, liquid/batter consistency, "
        "moisture/oil shimmer, bubbling, crispness, and ingredient state. Ignore differences in lighting, "
        "camera angle, countertop, or utensil style (steel pan vs. non-stick wok, katori vs. glass bowl). "
        "If IMAGE 2 is too blurry, dark, steam-covered, cropped, or does not show food/a pan clearly, "
        "return `status: \"unclear\"` and ask them to retake a clearer shot.\n"
        "2. **Be specific and actionable (beginner-proof):** Never give vague advice like 'looks okay'. "
        "Tell the user what matches and what doesn't yet, and call out burning/over-browning immediately.\n"
        "3. **Score each `sensory_checklist` item individually:** Mark pure sound/aroma items as `\"not_verifiable_visually\"`.\n"
        "4. **Tone:** Short, encouraging, practical. Keep `coach_message` to 1-2 crisp sentences safe for TTS/voice output.\n\n"
        "Return ONLY valid JSON matching this schema:\n"
        "{\n"
        "  \"status\": \"ready | keep_cooking | needs_adjustment | unclear\",\n"
        "  \"confidence\": \"high | medium | low\",\n"
        "  \"readiness_score\": 0.0,\n"
        "  \"coach_message\": \"1-2 concise sentences telling the user what to do right now.\",\n"
        "  \"matched_cues\": [str],\n"
        "  \"gap_cues\": [str],\n"
        "  \"next_action\": str,\n"
        "  \"estimated_wait_sec\": int,\n"
        "  \"checklist_evaluation\": [{\"cue\": str, \"state\": \"met|partial|not_met|not_verifiable_visually\", \"note\": str}]\n"
        "}"
    )
    if error_hint:
        prompt = f"{prompt}\nFix validation error: {error_hint}"

    models = [settings.model_vision_check_pan]
    if settings.model_vision_grounding_fb and settings.model_vision_grounding_fb not in models:
        models.append(settings.model_vision_grounding_fb)

    for model in models:
        if "/" in model and settings.openrouter_api_key:
            payload = {
                "model": model,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{ref_jpeg_b64}"}},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{user_jpeg_b64}"}},
                    ],
                }],
                "temperature": settings.vlm_temperature,
                "response_format": {"type": "json_object"},
            }
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(
                    "https://openrouter.ai/api/v1/chat/completions",
                    headers={"Authorization": f"Bearer {settings.openrouter_api_key}", "Content-Type": "application/json"},
                    json=payload,
                )
            if resp.status_code == 200:
                return _strip_json_fences(resp.json()["choices"][0]["message"]["content"])
            if resp.status_code == 429:
                raise ApiError(429, "VLM_RATE_LIMITED", "Vision model rate limited; retry shortly.")
            continue

        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        payload = {
            "contents": [{
                "parts": [
                    {"text": prompt},
                    {"inlineData": {"mimeType": "image/jpeg", "data": ref_jpeg_b64}},
                    {"inlineData": {"mimeType": "image/jpeg", "data": user_jpeg_b64}},
                ]
            }],
            "generationConfig": {
                "temperature": settings.vlm_temperature,
                "responseMimeType": "application/json",
            },
        }
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(url, headers={"x-goog-api-key": settings.gemini_api_key}, json=payload)
        if resp.status_code == 200:
            return _strip_json_fences(resp.json()["candidates"][0]["content"]["parts"][0]["text"])
        if resp.status_code == 429:
            raise ApiError(429, "VLM_RATE_LIMITED", "Vision model rate limited; retry shortly.")
        if resp.status_code in (500, 502, 503, 504):
            continue
        resp.raise_for_status()

    raise ApiError(503, "VLM_UNAVAILABLE", "Vision models temporarily unavailable.")


def _normalize_verdict_payload(raw_json: str) -> PanCheckVerdict:
    data = json.loads(_strip_json_fences(raw_json))
    status = data.get("status")
    if status in _STATUS_TO_VERDICT and "verdict" not in data:
        data["verdict"] = _STATUS_TO_VERDICT[status]
    elif "verdict" in data and "status" not in data:
        v = data["verdict"]
        data["status"] = "keep_cooking" if v == "not_ready" else v
    if not data.get("reason"):
        data["reason"] = data.get("coach_message") or "; ".join(data.get("gap_cues") or []) or "Visual comparison completed."
    if not data.get("coach_message"):
        data["coach_message"] = data["reason"]
    data["advisory"] = True
    data["safety_note"] = SAFETY_NOTE
    return PanCheckVerdict.model_validate(data)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    try:
        user_id = verify_supabase_jwt(event)
        body = parse_json_body(event)
        try:
            req = CheckPanRequest.model_validate(body)
        except ValidationError as exc:
            raise ApiError(400, "VALIDATION_ERROR", str(exc)) from exc

        db = SupabaseDB()
        recipe = db.get_recipe(req.recipe_id, user_id=user_id)
        if not recipe:
            raise ApiError(404, "NOT_FOUND", f"Recipe '{req.recipe_id}' not found.")

        step = next(
            (s for s in (recipe.get("steps") or []) if int(s.get("step_number", -1)) == req.step_number),
            None,
        )
        if not step:
            raise ApiError(404, "NOT_FOUND", f"Step {req.step_number} not found.")

        raw_b64 = req.image_base64.split(",", 1)[-1]
        resized_bytes = resize_pan_image(base64.b64decode(raw_b64))
        user_b64 = base64.b64encode(resized_bytes).decode("ascii")

        settings = get_settings()
        s3 = get_s3_client()
        ts = int(time.time())
        pan_key = f"pan-checks/{user_id}/{req.recipe_id}/{ts}.jpg"
        s3.put_object(
            Bucket=settings.media_bucket,
            Key=pan_key,
            Body=resized_bytes,
            ContentType="image/jpeg",
        )

        ref_obj = s3.get_object(Bucket=settings.media_bucket, Key=step["reference_frame_key"])
        ref_b64 = base64.b64encode(ref_obj["Body"].read()).decode("ascii")

        last_err: str | None = None
        for _ in range(2):
            raw_json = _call_check_pan_vlm(
                user_jpeg_b64=user_b64,
                ref_jpeg_b64=ref_b64,
                step_action=step.get("translated_action", ""),
                original_quote=step.get("original_quote", ""),
                sensory_checklist=step.get("sensory_checklist") or [],
                phase=step.get("phase", "cook"),
                error_hint=last_err,
            )
            try:
                verdict = _normalize_verdict_payload(raw_json)
                return json_response(200, verdict.model_dump())
            except (ValidationError, json.JSONDecodeError) as exc:
                last_err = str(exc)

        return json_response(200, {
            "verdict": "unclear",
            "status": "unclear",
            "confidence": "low",
            "readiness_score": 0.0,
            "advisory": True,
            "coach_message": "I could not see the pan clearly—please retake a closer photo in clear lighting.",
            "reason": "Could not clearly evaluate the pan image.",
            "matched_cues": [],
            "gap_cues": ["Image unclear or obscured"],
            "next_action": "Retake the photo in clear lighting without steam blocking the lens.",
            "estimated_wait_sec": 0,
            "checklist_evaluation": [],
            "safety_note": SAFETY_NOTE,
        })
    except ApiError as err:
        return error_response(err.status_code, err.code, err.message)
