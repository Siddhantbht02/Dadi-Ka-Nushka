"""Unit tests for FFmpeg command builders, window padding, and SHA-256 STT caching."""

import json
from pathlib import Path
import struct
from unittest.mock import MagicMock
from botocore.exceptions import ClientError

from functions.step_preprocess.app import (
    build_audio_cmd,
    build_scene_spikes_cmd,
    build_storyboard_cmd,
    build_working_video_cmd,
    parse_scene_spikes,
)
from functions.step_agent_grounding import app as ground_app
from functions.step_agent_grounding.app import (
    _clean_action_placeholders,
    _enforce_ingredient_quantities,
    _infer_phase,
    _inject_quote_ingredients,
    _normalize_ingredients,
    calibrate_needs_review,
    cap_and_unnest_windows,
    deduplicate_overlapping_steps,
    find_missing_ingredients,
    find_uncovered_action_gaps,
    pad_gesture_window,
    reconcile_recipe_with_transcript,
)
from functions.step_transcribe import app as stt_app
from shared.config import get_settings


def test_pad_gesture_window_clamps_bounds():
    assert pad_gesture_window(1.0, 5.0, pad_sec=2.5, clip_duration=60.0) == (0.0, 7.5)
    assert pad_gesture_window(55.0, 59.0, pad_sec=2.5, clip_duration=60.0) == (52.5, 60.0)


def test_ffmpeg_commands_and_spike_parsing():
    audio_cmd = build_audio_cmd("in.mp4", "out.wav")
    assert "-ar" in audio_cmd and "16000" in audio_cmd

    vid_cmd = build_working_video_cmd("in.mp4", "work.mp4")
    assert "scale=-2:720" in vid_cmd

    spike_cmd = build_scene_spikes_cmd("work.mp4", threshold=0.3)
    assert "select='gt(scene,0.3)',showinfo" in spike_cmd

    board_cmd = build_storyboard_cmd("work.mp4", "grid.jpg")
    assert any("fps=1/3" in arg for arg in board_cmd)

    stderr = "[Parsed_showinfo_1] n:0 pts:120 pts_time:4.000\npts_time:12.500\n"
    assert parse_scene_spikes(stderr) == [4.0, 12.5]


def test_transcribe_uses_sha256_cache(monkeypatch, tmp_path):
    monkeypatch.setenv("MEDIA_BUCKET", "test-bucket")
    get_settings.cache_clear()

    cached_payload = {"provider": "groq", "model": "whisper-large-v3", "text": "thoda sa ghee", "words": []}
    fake_body = MagicMock()
    fake_body.read.return_value = json.dumps(cached_payload).encode("utf-8")

    fake_s3 = MagicMock()
    def _download(bucket, key, dest):
        Path(dest).write_bytes(b"fake-wav-bytes")
    fake_s3.download_file.side_effect = _download
    fake_s3.get_object.return_value = {"Body": fake_body}

    monkeypatch.setattr(stt_app, "get_s3_client", lambda: fake_s3)
    groq_spy = MagicMock()
    monkeypatch.setattr(stt_app, "_call_groq_whisper", groq_spy)

    res = stt_app.run_transcribe("job-1", "audio/job-1.wav")
    assert res["cached"] is True
    assert res["transcript"]["text"] == "thoda sa ghee"
    groq_spy.assert_not_called()


def test_transcribe_falls_back_to_sarvam(monkeypatch):
    monkeypatch.setenv("MEDIA_BUCKET", "test-bucket")
    monkeypatch.setenv("SARVAM_API_KEY", "sarvam-key")
    get_settings.cache_clear()

    fake_s3 = MagicMock()
    fake_s3.download_file.side_effect = lambda b, k, d: Path(d).write_bytes(b"wav2")
    fake_s3.get_object.side_effect = ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")

    monkeypatch.setattr(stt_app, "get_s3_client", lambda: fake_s3)
    monkeypatch.setattr(stt_app, "_call_groq_whisper", MagicMock(side_effect=RuntimeError("429")))
    monkeypatch.setattr(
        stt_app,
        "_call_sarvam_stt",
        lambda *a, **kw: {"provider": "sarvam", "model": "saaras:v2", "text": "bhuno", "words": []},
    )

    res = stt_app.run_transcribe("job-2", "audio/job-2.wav")
    assert res["cached"] is False
    assert res["transcript"]["provider"] == "sarvam"
    fake_s3.put_object.assert_called_once()


def test_synthesize_chunk_words_with_vad():
    # 1s silence + 1s loud speech at 16kHz 16-bit mono
    silence = struct.pack("<16000h", *([0] * 16000))
    speech = struct.pack("<16000h", *([4000] * 16000))
    words = stt_app._synthesize_chunk_words(
        "Add the oil now",
        offset_sec=25.0,
        duration_sec=2.0,
        pcm_bytes=silence + speech,
        sample_rate=16000,
    )
    assert len(words) == 4
    assert words[0]["start_sec"] >= 26.0
    assert words[-1]["end_sec"] <= 27.0


def test_deduplicate_ingredients_and_review_reasons():
    ings = _normalize_ingredients([
        {"name": "salt", "quantity": "thoda sa", "source": "spoken"},
        {"name": "plain flour", "quantity": "150g", "source": "on_screen"},
    ])
    assert ings[0]["is_vague"] is True
    assert ings[1]["is_vague"] is False

    steps = [
        {
            "step_number": 1,
            "phase": "prep",
            "start_sec": 10.0,
            "end_sec": 25.0,
            "trigger_type": "silent_gesture",
            "original_quote": "[Silent action detected in video]",
            "translated_action": "Pour batter into lined loaf pan",
            "visual_cue_label": "loaf_pan",
            "reference_frame_key": "frames/r/s1.jpg",
            "sensory_checklist": ["Smooth pale batter"],
            "confidence": "high",
        },
        {
            "step_number": 2,
            "phase": "prep",
            "start_sec": 22.0,
            "end_sec": 34.0,
            "trigger_type": "vague_quantity",
            "original_quote": "Pour it into a lined loaf pan",
            "translated_action": "Pour batter into lined loaf pan and burst bubbles",
            "visual_cue_label": "loaf_pan",
            "reference_frame_key": "frames/r/s2.jpg",
            "sensory_checklist": ["Bubbles popped"],
            "confidence": "medium",
        },
        {
            "step_number": 3,
            "start_sec": 40.0,
            "end_sec": 60.0,
            "trigger_type": "sensory_transition",
            "original_quote": "Bake at 170C or 350F",
            "translated_action": "Really good homemade cake!",
            "visual_cue_label": "baking_loaf_in_oven",
            "reference_frame_key": "frames/r/s3.jpg",
            "sensory_checklist": ["Golden crust"],
            "confidence": "low",
        },
    ]
    deduped = deduplicate_overlapping_steps(steps)
    assert len(deduped) == 2
    assert deduped[0]["end_sec"] == 34.0
    assert deduped[0]["original_quote"] == "Pour it into a lined loaf pan"

    missing = find_missing_ingredients(ings, deduped)
    assert missing == ["salt", "plain flour"]

    # Strict noun matching: 'vegetables' must NOT satisfy 'spinach leaves',
    # and 'coriander powder' must NOT satisfy 'coriander leaves'
    strict_missing = find_missing_ingredients(
        [
            {"name": "spinach leaves", "quantity": "8-10"},
            {"name": "coriander leaves", "quantity": "handful"},
        ],
        [{"translated_action": "Saute vegetables and coriander powder in pan", "original_quote": ""}],
    )
    assert strict_missing == ["spinach leaves", "coriander leaves"]

    # Optional substitutes must NOT trigger missing_ingredients
    with_optional = find_missing_ingredients(
        [
            {"name": "radish leaves", "quantity": "to taste", "optional": True},
            {"name": "wheat flour", "quantity": "1/2 cup", "optional": False},
        ],
        [{"translated_action": "Add 1/2 cup wheat flour to bowl", "original_quote": ""}],
    )
    assert with_optional == []

    # cap_and_unnest_windows drops outer container windows and caps widths
    unnested = cap_and_unnest_windows([
        {"start_sec": 10.0, "end_sec": 90.0},
        {"start_sec": 18.0, "end_sec": 30.0},
    ])
    assert len(unnested) == 1 and unnested[0]["start_sec"] == 18.0

    # Non-overlapping same-phase/same-vessel micro-steps (5s gap) must merge
    water_steps = [
        {
            "step_number": 1,
            "phase": "prep",
            "start_sec": 25.0,
            "end_sec": 35.0,
            "visual_cue_label": "bowl",
            "translated_action": "Add a little water into the bowl",
            "original_quote": "add a little water",
            "reference_frame_key": "f1.jpg",
            "sensory_checklist": ["absorbing water"],
        },
        {
            "step_number": 2,
            "phase": "prep",
            "start_sec": 40.0,
            "end_sec": 49.0,
            "visual_cue_label": "bowl",
            "translated_action": "Add water into the bowl and stir",
            "original_quote": "add only a little water",
            "reference_frame_key": "f2.jpg",
            "sensory_checklist": ["viscous batter"],
        },
    ]
    assert len(deduplicate_overlapping_steps(water_steps)) == 1

    # Distinct verbs on same vessel must NOT merge even if overlapping
    pan_steps = [
        {"step_number": 1, "phase": "cook", "start_sec": 240.0, "end_sec": 252.0, "visual_cue_label": "pan", "translated_action": "Grease the pan with oil", "original_quote": "", "reference_frame_key": "a.jpg", "sensory_checklist": ["oil"]},
        {"step_number": 2, "phase": "cook", "start_sec": 250.0, "end_sec": 265.0, "visual_cue_label": "pan", "translated_action": "Pour batter onto the pan", "original_quote": "", "reference_frame_key": "b.jpg", "sensory_checklist": ["batter"]},
        {"step_number": 3, "phase": "cook", "start_sec": 263.0, "end_sec": 280.0, "visual_cue_label": "pan", "translated_action": "Flip the pancake in the pan", "original_quote": "", "reference_frame_key": "c.jpg", "sensory_checklist": ["golden"]},
    ]
    assert len(deduplicate_overlapping_steps(pan_steps)) == 3
    assert _infer_phase({"visual_cue_label": "plate", "translated_action": "Serve on plate"}) == "serve"
    assert _infer_phase({"visual_cue_label": "bowl", "translated_action": "Add spices"}) == "prep"

    calibrated, any_review, top_reasons = calibrate_needs_review(deduped, missing)
    assert any_review is True
    assert "missing_ingredient" in top_reasons
    assert set(calibrated[1]["review_reasons"]) >= {
        "low_confidence",
        "temp_or_unit_conflict",
        "non_action_caption",
    }


def test_find_uncovered_action_gaps():
    steps = [
        {"start_sec": 160.0, "end_sec": 180.0},
        {"start_sec": 247.0, "end_sec": 267.0},
    ]
    transcript = {
        "words": [
            {"word": "mix", "start_sec": 210.0},
            {"word": "tempering", "start_sec": 212.0},
            {"word": "flip", "start_sec": 282.0},
            {"word": "serve", "start_sec": 325.0},
        ]
    }
    gaps = find_uncovered_action_gaps(steps, transcript, clip_duration=350.0)
    assert len(gaps) == 3
    assert gaps[0][0] >= 180.0 and gaps[0][1] <= 247.0
    assert gaps[-1][0] >= 267.0


def test_deduplicate_synonym_ingredients_and_serve_phase():
    merged = _normalize_ingredients([
        {"name": "Diced green capsicum", "quantity": "As required", "source": "spoken", "is_vague": True},
        {"name": "Green pepper", "quantity": "1/4 cup", "source": "on_screen", "is_vague": False},
        {"name": "Red and yellow peppers", "quantity": "As required", "source": "spoken", "is_vague": False},
        {"name": "Red and yellow capsicum", "quantity": "As required", "source": "spoken", "is_vague": False, "optional": True},
    ])
    assert len(merged) == 2
    assert merged[0]["quantity"] == "1/4 cup" and merged[0]["source"] == "on_screen"
    assert merged[1]["optional"] is False

    assert _infer_phase({
        "visual_cue_label": "pan",
        "translated_action": "Add salt, turn off gas, and plate the paneer dish garnished with spring onion",
    }) == "serve"

    assert _infer_phase({
        "visual_cue_label": "paneer cubes in mixing bowl with seasonings",
        "translated_action": "Cut the paneer into cubes, add salt, chili powder, and cornflour, then lightly mix.",
    }) == "prep"

    synced = _enforce_ingredient_quantities(
        "Add 2 tbsp Tomato Ketchup and a pinch of sugar into the pan",
        [{"name": "Tomato Ketchup", "quantity": "1 tbsp", "is_vague": False}],
    )
    assert "1 tbsp Tomato Ketchup" in synced

    fry_steps = [
        {
            "step_number": 2,
            "phase": "cook",
            "start_sec": 38.8,
            "end_sec": 58.8,
            "visual_cue_label": "frying paneer in hot oil",
            "translated_action": "Deep fry the paneer in hot oil, rotating gently.",
            "original_quote": "deep fry this paneer",
            "reference_frame_key": "f1.jpg",
            "sensory_checklist": ["bubbling oil"],
        },
        {
            "step_number": 3,
            "phase": "cook",
            "start_sec": 56.3,
            "end_sec": 76.3,
            "visual_cue_label": "frying paneer in a pan",
            "translated_action": "Fry paneer pieces in oil in the pan until crispy.",
            "original_quote": "fry them until crispy",
            "reference_frame_key": "f2.jpg",
            "sensory_checklist": ["crispy shell"],
        },
    ]
    merged_fry = deduplicate_overlapping_steps(fry_steps)
    assert len(merged_fry) == 1
    assert merged_fry[0]["start_sec"] == 38.8 and merged_fry[0]["end_sec"] == 76.3

    # Also merge when first step starts with 'Add a little water, then deep fry this paneer...'
    fry_with_lead = [
        {**fry_steps[0], "translated_action": "Add a little water, then deep fry this paneer in hot oil."},
        fry_steps[1],
    ]
    assert len(deduplicate_overlapping_steps(fry_with_lead)) == 1

    # Strip non-ASCII Devanagari leak & inject missing quote ingredient
    assert _clean_action_placeholders("Add 1/2 tbsp ginger, chopped (अदरक) and garlic") == "Add 1/2 tbsp ginger, chopped and garlic"
    injected = _inject_quote_ingredients(
        "Add 1 tbsp tomato ketchup and a pinch of sugar into the pan",
        "Soy sauce will go in this. Tomato ketchup. A pinch of sugar.",
        [{"name": "Soy sauce", "quantity": "2 1/4 tbsp", "optional": False}],
    )
    assert "2 1/4 tbsp Soy sauce" in injected

    # Invariant gate flags placeholder_quantity and window_overlap
    flagged, any_rev, reasons = calibrate_needs_review(
        [{
            "step_number": 1,
            "start_sec": 0.0,
            "end_sec": 30.0,
            "translated_action": "Add as required salt",
            "confidence": "high",
        }],
        [],
    )
    assert any_rev is True
    assert set(reasons) >= {"placeholder_quantity", "window_overlap"}


def test_reconcile_recipe_with_transcript(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "test-key")
    get_settings.cache_clear()

    steps = [
        {
            "step_number": 1,
            "start_sec": 6.0,
            "end_sec": 26.0,
            "original_quote": "Cut paneer into cubes and mix with salt.",
            "translated_action": "Cook paneer",
            "phase": "cook",
            "reference_frame_key": "frames/r/s1.jpg",
            "sensory_checklist": ["cubes"],
        },
        {
            "step_number": 2,
            "start_sec": 250.0,
            "end_sec": 270.0,
            "original_quote": "Turn off the gas and plate.",
            "translated_action": "Plate the dish",
            "phase": "cook",
            "reference_frame_key": "frames/r/s2.jpg",
            "sensory_checklist": ["plated"],
        },
    ]
    monkeypatch.setattr(
        ground_app,
        "_gemini_generate_json",
        lambda *a, **kw: json.dumps({
            "outro_target_frame_key": None,
            "steps": [
                {
                    "step_number": 1,
                    "start_sec": 6.0,
                    "end_sec": 26.0,
                    "translated_action": "Cut paneer into cubes and mix with a little salt",
                    "phase": "prep",
                    "reference_frame_key": "frames/r/s1.jpg",
                    "sensory_checklist": ["cubes"],
                },
                {
                    "step_number": 2,
                    "start_sec": 250.0,
                    "end_sec": 270.0,
                    "translated_action": "Turn off the gas and plate the paneer",
                    "phase": "serve",
                    "reference_frame_key": "frames/r/s2.jpg",
                    "sensory_checklist": ["plated"],
                },
            ],
        }),
    )
    reconciled, reconciled_ings, missing_ings, outro = reconcile_recipe_with_transcript("Cut paneer...", [], steps)
    assert [s["step_number"] for s in reconciled] == [1, 2]
    assert reconciled[0]["phase"] == "prep"
    assert reconciled[1]["phase"] == "serve"
    assert outro == "frames/r/s2.jpg"
    assert missing_ings == []
