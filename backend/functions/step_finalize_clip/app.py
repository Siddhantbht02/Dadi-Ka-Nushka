"""Phase 2/3: Validate grounded steps and persist clip results to Supabase."""

from datetime import datetime, timezone
from typing import Any

from shared.schemas import StepGroundingOutput
from shared.supabase_db import SupabaseDB


def run_finalize_clip(
    recipe_id: str,
    job_id: str,
    clip_index: int,
    working_video_key: str,
    transcript_key: str,
    storyboard_key: str,
    steps: list[dict[str, Any]],
    needs_review: bool,
) -> dict[str, Any]:
    """Validate step contracts, append clip steps to recipe, and mark job status."""
    validated_steps = [StepGroundingOutput.model_validate(s).model_dump() for s in steps]
    db = SupabaseDB()

    recipe = db.get_recipe(recipe_id)
    if recipe is None:
        raise RuntimeError(f"Recipe {recipe_id} not found")

    existing_steps = [s for s in (recipe.get("steps") or []) if s.get("clip_index") != clip_index]
    merged = sorted([*existing_steps, *validated_steps], key=lambda s: (s["clip_index"], s["step_number"]))

    now = datetime.now(timezone.utc).isoformat()
    db.update_recipe(
        recipe_id,
        {
            "steps": merged,
            "clip_count": max(int(recipe.get("clip_count") or 0), clip_index),
            "updated_at": now,
        },
    )

    final_status = "needs_review" if needs_review else "clip_ready"
    db.update_clip_job(
        job_id,
        {
            "status": final_status,
            "working_video_key": working_video_key,
            "transcript_key": transcript_key,
            "storyboard_key": storyboard_key,
            "updated_at": now,
        },
    )
    return {"job_id": job_id, "status": final_status, "step_count": len(validated_steps)}
