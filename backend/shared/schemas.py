"""Pydantic v2 contracts for Dadi Ka Nuskha (v1.2)."""

from typing import Literal, Optional
from pydantic import BaseModel, Field, field_validator


TriggerType = Literal["vague_quantity", "sensory_transition", "silent_gesture"]
ConfidenceLevel = Literal["high", "medium", "low"]
PanVerdict = Literal["ready", "not_ready", "unclear"]
CheckPanStatus = Literal["ready", "keep_cooking", "needs_adjustment", "unclear"]
ChecklistCueState = Literal["met", "partial", "not_met", "not_verifiable_visually"]
RecipePhase = Literal["intro_preview", "prep", "cook", "bake", "serve", "outro"]
IngredientSource = Literal["spoken", "on_screen", "visual"]
ReviewReason = Literal[
    "missing_ingredient",
    "low_confidence",
    "possible_duplicate",
    "temp_or_unit_conflict",
    "non_action_caption",
    "placeholder_quantity",
    "window_overlap",
]


class IngredientItem(BaseModel):
    name: str = Field(min_length=1)
    quantity: str = Field(default="to taste")
    source: IngredientSource = "spoken"
    is_vague: bool = False
    optional: bool = False

SAFETY_NOTE = (
    "Advisory only. Keep clear of hot oil splatter and open flames; "
    "never leave pan unattended."
)


class UserOverride(BaseModel):
    custom_action: Optional[str] = None
    custom_note: Optional[str] = None


class StepGroundingOutput(BaseModel):
    """Strict JSON contract returned by zero-shot VLM grounding."""

    step_number: int = Field(ge=1)
    clip_index: int = Field(ge=1)
    clip_video_key: str
    start_sec: float = Field(ge=0.0)
    end_sec: float = Field(gt=0.0)
    trigger_type: TriggerType
    original_quote: str
    translated_action: str = Field(min_length=3)
    estimated: Literal[True] = True
    confidence: ConfidenceLevel
    visual_cue_label: str = Field(min_length=2)
    reference_frame_key: str
    sensory_checklist: list[str] = Field(min_length=1)
    phase: RecipePhase = "prep"
    is_teaser: bool = False
    user_override: Optional[UserOverride] = None
    needs_review: bool = False
    review_reasons: list[ReviewReason] = Field(default_factory=list)

    @field_validator("end_sec")
    @classmethod
    def end_after_start(cls, v: float, info) -> float:
        start = info.data.get("start_sec", 0.0)
        if v <= start:
            raise ValueError("end_sec must be greater than start_sec")
        return v


class VlmGroundingRaw(BaseModel):
    """Subset produced directly by the VLM before clip metadata enrichment."""

    translated_action: str = Field(min_length=3)
    estimated: Literal[True] = True
    confidence: ConfidenceLevel
    visual_cue_label: str = Field(min_length=2)
    sensory_checklist: list[str] = Field(min_length=1)


class ChecklistEvaluationItem(BaseModel):
    cue: str
    state: ChecklistCueState
    note: str = ""


class PanCheckVerdict(BaseModel):
    """Strict JSON contract returned by POST /check-pan."""

    verdict: PanVerdict
    status: CheckPanStatus = "unclear"
    confidence: ConfidenceLevel = "medium"
    readiness_score: float = Field(default=0.0, ge=0.0, le=1.0)
    advisory: Literal[True] = True
    coach_message: str = ""
    reason: str = Field(min_length=3)
    matched_cues: list[str] = Field(default_factory=list)
    gap_cues: list[str] = Field(default_factory=list)
    next_action: str = Field(min_length=3)
    estimated_wait_sec: int = Field(default=0, ge=0)
    checklist_evaluation: list[ChecklistEvaluationItem] = Field(default_factory=list)
    safety_note: str = SAFETY_NOTE


class CreateRecipeRequest(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    language: str = Field(default="hinglish")


class UploadUrlRequest(BaseModel):
    clip_index: int = Field(ge=1)
    content_type: str
    file_size_bytes: int = Field(gt=0)
    duration_sec: float = Field(gt=0)
    consent_accepted: bool


class OverrideRequest(BaseModel):
    recipe_id: str = Field(min_length=1)
    step_number: int = Field(ge=1)
    custom_action: Optional[str] = None
    custom_note: Optional[str] = None


class CheckPanRequest(BaseModel):
    recipe_id: str = Field(min_length=1)
    step_number: int = Field(ge=1)
    image_base64: str = Field(min_length=16)
