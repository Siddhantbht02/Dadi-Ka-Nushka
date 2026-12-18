"""S3 ObjectCreated entrypoint orchestrating preprocess -> transcribe -> grounding -> finalize."""

from datetime import datetime, timezone
from typing import Any
from urllib.parse import unquote_plus

from shared.supabase_db import SupabaseDB
from functions.step_preprocess.app import run_preprocess
from functions.step_transcribe.app import run_transcribe
from functions.step_agent_grounding.app import run_agent_grounding
from functions.step_finalize_clip.app import run_finalize_clip


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    db = SupabaseDB()
    results: list[dict[str, Any]] = []

    for record in event.get("Records", []):
        raw_key = unquote_plus(record["s3"]["object"]["key"])
        job = db.get_clip_job_by_raw_key(raw_key)
        if not job:
            continue

        job_id = job["job_id"]
        recipe_id = job["recipe_id"]
        clip_index = int(job["clip_index"])

        try:
            db.update_clip_job(
                job_id,
                {"status": "transcribing", "updated_at": datetime.now(timezone.utc).isoformat()},
            )
            prep = run_preprocess(recipe_id, clip_index, job_id, raw_key)
            stt = run_transcribe(job_id, prep["audio_key"])

            db.update_clip_job(
                job_id,
                {"status": "analyzing", "updated_at": datetime.now(timezone.utc).isoformat()},
            )
            grounded = run_agent_grounding(
                recipe_id=recipe_id,
                clip_index=clip_index,
                job_id=job_id,
                working_video_key=prep["working_video_key"],
                storyboard_key=prep["storyboard_key"],
                transcript=stt["transcript"],
                spikes_sec=prep["spikes_sec"],
            )
            fin = run_finalize_clip(
                recipe_id=recipe_id,
                job_id=job_id,
                clip_index=clip_index,
                working_video_key=prep["working_video_key"],
                transcript_key=stt["transcript_key"],
                storyboard_key=prep["storyboard_key"],
                steps=grounded["steps"],
                needs_review=grounded["needs_review"],
            )
            results.append(fin)
        except Exception as exc:
            db.update_clip_job(
                job_id,
                {
                    "status": "failed",
                    "error": str(exc)[:500],
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
            )
            raise

    return {"processed": results}
