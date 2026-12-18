"""Lambda Function URL handler for POST /override."""

from datetime import datetime, timezone
from typing import Any
from pydantic import ValidationError

from shared.http import ApiError, error_response, json_response, parse_json_body, verify_supabase_jwt
from shared.schemas import OverrideRequest
from shared.supabase_db import SupabaseDB


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    try:
        user_id = verify_supabase_jwt(event)
        body = parse_json_body(event)
        try:
            req = OverrideRequest.model_validate(body)
        except ValidationError as exc:
            raise ApiError(400, "VALIDATION_ERROR", str(exc)) from exc

        db = SupabaseDB()
        recipe = db.get_recipe(req.recipe_id, user_id=user_id)
        if not recipe:
            raise ApiError(404, "NOT_FOUND", f"Recipe '{req.recipe_id}' not found.")

        steps = list(recipe.get("steps") or [])
        updated = False
        for idx, step in enumerate(steps):
            if int(step.get("step_number", -1)) == req.step_number:
                steps[idx] = {
                    **step,
                    "user_override": {
                        "custom_action": req.custom_action,
                        "custom_note": req.custom_note,
                    },
                }
                updated = True
                break

        if not updated:
            raise ApiError(404, "NOT_FOUND", f"Step {req.step_number} not found in recipe '{req.recipe_id}'.")

        db.update_recipe(
            req.recipe_id,
            {"steps": steps, "updated_at": datetime.now(timezone.utc).isoformat()},
        )
        return json_response(200, {"updated": True, "step_number": req.step_number})
    except ApiError as err:
        return error_response(err.status_code, err.code, err.message)
