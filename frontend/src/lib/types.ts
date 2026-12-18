export type TriggerType = "vague_quantity" | "sensory_transition" | "silent_gesture";
export type ConfidenceLevel = "high" | "medium" | "low";
export type RecipePhase = "intro_preview" | "prep" | "cook" | "bake" | "serve" | "outro";
export type ReviewReason =
  | "missing_ingredient"
  | "low_confidence"
  | "possible_duplicate"
  | "temp_or_unit_conflict"
  | "non_action_caption"
  | "placeholder_quantity"
  | "window_overlap";

export interface IngredientItem {
  name: string;
  quantity: string;
  source: "spoken" | "on_screen" | "visual";
  is_vague: boolean;
  optional?: boolean;
}

export interface UserOverride {
  custom_action?: string | null;
  custom_note?: string | null;
}

export interface RecipeStep {
  step_number: number;
  clip_index: number;
  clip_video_key: string;
  clip_video_url?: string;
  start_sec: number;
  end_sec: number;
  trigger_type: TriggerType;
  original_quote: string;
  translated_action: string;
  estimated: true;
  confidence: ConfidenceLevel;
  visual_cue_label: string;
  reference_frame_key: string;
  reference_frame_url?: string;
  sensory_checklist: string[];
  phase: RecipePhase;
  is_teaser?: boolean;
  user_override?: UserOverride | null;
  needs_review: boolean;
  review_reasons?: ReviewReason[];
}

export interface RecipeDetail {
  recipe_id: string;
  user_id: string;
  title: string;
  language: string;
  status: "draft" | "finalizing" | "ready";
  clip_count: number;
  created_at: string;
  updated_at: string;
  ingredients?: IngredientItem[];
  outro_target_frame_key?: string | null;
  steps: RecipeStep[];
}

export interface ClipJobStatus {
  job_id: string;
  recipe_id: string;
  clip_index: number;
  status: "uploaded" | "transcribing" | "analyzing" | "clip_ready" | "needs_review" | "failed";
  error?: string | null;
}

export interface ChecklistEvaluationItem {
  cue: string;
  state: "met" | "partial" | "not_met" | "not_verifiable_visually";
  note: string;
}

export interface PanCheckResponse {
  verdict: "ready" | "not_ready" | "unclear";
  status: "ready" | "keep_cooking" | "needs_adjustment" | "unclear";
  confidence: ConfidenceLevel;
  readiness_score: number;
  advisory: true;
  coach_message: string;
  reason: string;
  matched_cues: string[];
  gap_cues: string[];
  next_action: string;
  estimated_wait_sec: number;
  checklist_evaluation: ChecklistEvaluationItem[];
  safety_note: string;
}
