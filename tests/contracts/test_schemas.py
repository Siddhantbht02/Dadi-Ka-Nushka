"""Pydantic JSON contract tests for VLM outputs (StepGroundingOutput & PanCheckVerdict)."""

import pytest
from pydantic import ValidationError

from shared.schemas import PanCheckVerdict, SAFETY_NOTE, StepGroundingOutput


def test_step_grounding_valid_vague_quantity():
    step = StepGroundingOutput.model_validate({
        "step_number": 1,
        "clip_index": 1,
        "clip_video_key": "working-videos/gajar-halwa-01/clip-1.mp4",
        "start_sec": 42.0,
        "end_sec": 88.5,
        "trigger_type": "vague_quantity",
        "original_quote": "Ab isme thoda sa ghee daalo.",
        "translated_action": "Add about 2 tbsp ghee (measured via steel chamcha).",
        "estimated": True,
        "confidence": "medium",
        "visual_cue_label": "Before adding milk",
        "reference_frame_key": "frames/gajar-halwa-01/clip1_step1_target.jpg",
        "sensory_checklist": ["Carrot moisture has mostly evaporated"],
        "user_override": None,
    })
    assert step.estimated is True
    assert step.trigger_type == "vague_quantity"


def test_step_grounding_valid_silent_gesture():
    step = StepGroundingOutput.model_validate({
        "step_number": 2,
        "clip_index": 2,
        "clip_video_key": "working-videos/gajar-halwa-01/clip-2.mp4",
        "start_sec": 14.0,
        "end_sec": 21.5,
        "trigger_type": "silent_gesture",
        "original_quote": "[Silent action detected in video]",
        "translated_action": "Sprinkle about 1/2 tsp crushed green cardamom powder.",
        "estimated": True,
        "confidence": "medium",
        "visual_cue_label": "Cardamom pinch added silently",
        "reference_frame_key": "frames/gajar-halwa-01/clip2_step1_target.jpg",
        "sensory_checklist": ["Fine cardamom flecks visible on top"],
    })
    assert step.original_quote == "[Silent action detected in video]"


def test_step_grounding_rejects_non_estimated_or_bad_window():
    with pytest.raises(ValidationError):
        StepGroundingOutput.model_validate({
            "step_number": 1,
            "clip_index": 1,
            "clip_video_key": "working-videos/r1/clip-1.mp4",
            "start_sec": 20.0,
            "end_sec": 10.0,
            "trigger_type": "vague_quantity",
            "original_quote": "thoda sa",
            "translated_action": "Add 1 tbsp ghee.",
            "estimated": False,
            "confidence": "high",
            "visual_cue_label": "Before milk",
            "reference_frame_key": "frames/r1/clip1_step1_target.jpg",
            "sensory_checklist": ["Glossy orange"],
        })


@pytest.mark.parametrize("verdict", ["ready", "not_ready", "unclear"])
def test_pan_check_verdict_contracts(verdict):
    obj = PanCheckVerdict.model_validate({
        "verdict": verdict,
        "advisory": True,
        "reason": "Visible moisture comparison.",
        "next_action": "Continue for 3 minutes." if verdict == "not_ready" else "Proceed.",
        "safety_note": SAFETY_NOTE,
    })
    assert obj.verdict == verdict
    assert obj.advisory is True


def test_pan_check_rejects_advisory_false():
    with pytest.raises(ValidationError):
        PanCheckVerdict.model_validate({
            "verdict": "ready",
            "advisory": False,
            "reason": "Looks ready.",
            "next_action": "Proceed.",
            "safety_note": SAFETY_NOTE,
        })
