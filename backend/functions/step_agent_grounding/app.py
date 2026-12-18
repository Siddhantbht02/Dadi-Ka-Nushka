"""Phase 2: Culinary cleanup, audio-visual gesture alignment & zero-shot grounding."""

import base64
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Any
import httpx
from pydantic import ValidationError

from shared.config import get_settings
from shared.schemas import IngredientItem, TriggerType, VlmGroundingRaw
from shared.storage import get_s3_client

FFMPEG_BIN = os.environ.get("FFMPEG_BIN", "/opt/bin/ffmpeg")
if not Path(FFMPEG_BIN).exists():
    FFMPEG_BIN = shutil.which("ffmpeg") or "ffmpeg"

SILENT_QUOTE = "[Silent action detected in video]"
_STOPWORDS = {
    "the", "and", "with", "into", "from", "over", "onto", "then", "until",
    "about", "for", "that", "this", "using", "bowl", "pan", "hand", "hands",
}
_GENERIC_NOUNS = {"leaves", "leaf", "powder", "paste", "seeds", "seed", "oil", "water"}
_VAGUE_PATTERNS = ("thoda", "mutthi", "handful", "taste", "andaaz", "pinch", "dash", "swaad", "approx")
_IMPERATIVE_NON_VERBS = {
    "this", "really", "very", "nice", "good", "here", "look", "super",
    "delicious", "it", "that", "our", "you", "we", "they", "enjoy",
}
_COOKING_VERBS = {
    "add", "pour", "mix", "stir", "whisk", "sift", "fold", "heat", "saute", "sauté",
    "cook", "fry", "bake", "flip", "grease", "serve", "transfer", "slice", "chop",
    "peel", "shred", "spread", "cover", "cool", "rest", "inspect", "check", "burst",
    "cut", "toss", "coat", "season",
}
_GAP_ACTION_CUES = _COOKING_VERBS | {
    "golden", "plate", "brush", "tempering", "ready", "both", "sides", "eat", "enjoy",
}


def pad_gesture_window(
    start_sec: float,
    end_sec: float,
    pad_sec: float = 2.5,
    clip_duration: float | None = None,
) -> tuple[float, float]:
    """Pad vague-quantity/gesture windows by +-2.5s clamped to [0, clip_duration]."""
    padded_start = max(0.0, round(start_sec - pad_sec, 2))
    padded_end = round(end_sec + pad_sec, 2)
    if clip_duration is not None:
        padded_end = min(padded_end, round(clip_duration, 2))
    if padded_end <= padded_start:
        padded_end = round(padded_start + 1.0, 2)
    return padded_start, padded_end


def _strip_json_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _openrouter_generate_json(
    model: str,
    parts: list[dict[str, Any]],
    temperature: float,
    api_key: str,
) -> str:
    content: list[dict[str, Any]] = []
    for p in parts:
        if "text" in p:
            content.append({"type": "text", "text": p["text"]})
        elif "inlineData" in p:
            mime = p["inlineData"]["mimeType"]
            data = p["inlineData"]["data"]
            content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}})

    payload = {
        "model": model,
        "messages": [{"role": "user", "content": content}],
        "temperature": temperature,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    for attempt in range(2):
        with httpx.Client(timeout=45.0) as client:
            resp = client.post("https://openrouter.ai/api/v1/chat/completions", headers=headers, json=payload)
        if resp.status_code == 200:
            raw = resp.json()["choices"][0]["message"]["content"]
            return _strip_json_fences(raw)
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < 1:
            time.sleep(1.0)
            continue
        resp.raise_for_status()
    raise RuntimeError(f"OpenRouter model {model} exhausted retries")


def _gemini_generate_json(
    model: str,
    parts: list[dict[str, Any]],
    temperature: float,
    api_key: str,
) -> str:
    settings = get_settings()
    if "/" in model:
        return _openrouter_generate_json(model, parts, temperature, settings.openrouter_api_key)
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    payload = {
        "contents": [{"parts": parts}],
        "generationConfig": {
            "temperature": temperature,
            "responseMimeType": "application/json",
        },
    }
    for attempt in range(2):
        try:
            with httpx.Client(timeout=20.0) as client:
                resp = client.post(url, headers={"x-goog-api-key": api_key}, json=payload)
        except httpx.TimeoutException:
            raise
        if resp.status_code == 200:
            data = resp.json()
            return _strip_json_fences(data["candidates"][0]["content"]["parts"][0]["text"])
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < 1:
            time.sleep(1.0)
            continue
        resp.raise_for_status()
    raise RuntimeError(f"Model {model} exhausted retries")


def cleanup_culinary_transcript(transcript: dict[str, Any]) -> dict[str, Any]:
    """Normalize Devanagari/Roman culinary terms while preserving word timestamps."""
    settings = get_settings()
    words = transcript.get("words") or []
    if not words or not settings.gemini_api_key:
        return transcript

    prompt = (
        "Normalize Indian culinary terms (ghee, kadhai, khoya, mawa, bhuno, katori, "
        "chamcha, andaaz, thoda sa, ek mutthi) in this word list while preserving exact "
        "start_sec and end_sec timestamps. Return JSON: {\"words\": [{\"word\": str, "
        "\"start_sec\": float, \"end_sec\": float}]}.\n"
        f"Input: {json.dumps(words)}"
    )
    try:
        raw = _gemini_generate_json(
            settings.model_text_cleanup,
            [{"text": prompt}],
            temperature=0.1,
            api_key=settings.gemini_api_key,
        )
        parsed = json.loads(raw)
        if isinstance(parsed.get("words"), list) and len(parsed["words"]) > 0:
            return {**transcript, "words": parsed["words"]}
    except Exception:
        pass
    return transcript


def _probe_duration_sec(video_path: Path) -> float | None:
    """Parse video duration from ffmpeg -i stderr (avoids needing ffprobe)."""
    proc = subprocess.run([FFMPEG_BIN, "-i", str(video_path)], check=False, capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", proc.stderr or "")
    if not m:
        return None
    h, mins, secs = int(m.group(1)), int(m.group(2)), float(m.group(3))
    return round(max(0.5, h * 3600 + mins * 60 + secs - 0.15), 2)


def extract_keyframes(video_path: Path, start_sec: float, end_sec: float, out_dir: Path, prefix: str) -> list[Path]:
    """Extract 3 high-resolution frames (start, midpoint, end) from the working video."""
    mid_sec = round((start_sec + end_sec) / 2.0, 2)
    timestamps = [("start", start_sec), ("mid", mid_sec), ("end", end_sec)]
    frames: list[Path] = []
    for label, ts in timestamps:
        out_path = out_dir / f"{prefix}_{label}.jpg"
        cmd = [
            FFMPEG_BIN, "-y", "-ss", str(ts), "-i", str(video_path),
            "-frames:v", "1", "-update", "1", "-q:v", "2", str(out_path),
        ]
        subprocess.run(cmd, check=True, capture_output=True)
        frames.append(out_path)
    return frames


def _canonical_ingredient_key(name: str) -> str:
    """Normalize synonyms and prep adjectives so 'Diced green capsicum' == 'Green pepper'."""
    text = name.lower()
    text = re.sub(r"\b(diced|chopped|finely|sliced|fresh|crushed|grated|minced)\b", " ", text)
    text = re.sub(r"\bcapsicums?\b", "pepper", text)
    text = re.sub(r"\bpeppers\b", "pepper", text)
    tokens = sorted(set(re.findall(r"[a-z]+", text)))
    return " ".join(tokens)


def deduplicate_ingredients(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge synonym ingredients, preferring exact on-screen quantities over vague spoken ones."""
    by_key: dict[str, dict[str, Any]] = {}
    for item in items:
        key = _canonical_ingredient_key(item.get("name", ""))
        if not key:
            continue
        existing = by_key.get(key)
        if existing is None:
            by_key[key] = dict(item)
            continue
        # Prefer exact/on-screen quantity over vague/spoken fallback
        new_score = (item.get("source") == "on_screen", not item.get("is_vague", True), item.get("optional") is False)
        old_score = (existing.get("source") == "on_screen", not existing.get("is_vague", True), existing.get("optional") is False)
        if new_score > old_score:
            merged = dict(item)
            merged["optional"] = existing.get("optional", False) and item.get("optional", False)
            by_key[key] = merged
        else:
            existing["optional"] = existing.get("optional", False) and item.get("optional", False)
    return list(by_key.values())


def _normalize_ingredients(raw_items: list[Any]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for item in raw_items:
        if isinstance(item, str):
            text = item.strip()
            if not text:
                continue
            is_vague = any(p in text.lower() for p in _VAGUE_PATTERNS)
            normalized.append(
                IngredientItem(name=text, quantity="as shown" if is_vague else "see step", source="spoken", is_vague=is_vague).model_dump()
            )
        elif isinstance(item, dict) and item.get("name"):
            qty = str(item.get("quantity") or "to taste")
            is_vague = bool(item.get("is_vague", any(p in qty.lower() for p in _VAGUE_PATTERNS)))
            is_optional = bool(item.get("optional", False))
            src = item.get("source", "spoken")
            if src not in ("spoken", "on_screen", "visual"):
                src = "spoken"
            normalized.append(
                IngredientItem(
                    name=str(item["name"]).strip(),
                    quantity=qty,
                    source=src,
                    is_vague=is_vague,
                    optional=is_optional,
                ).model_dump()
            )
    return deduplicate_ingredients(normalized)


def inspect_visual_cue(
    frames: list[Path],
    quote: str,
    trigger_type: TriggerType,
    core_start_sec: float | None = None,
    core_end_sec: float | None = None,
    padded_start_sec: float | None = None,
    padded_end_sec: float | None = None,
    preferred_model: str | None = None,
    ingredients_hint: list[dict[str, Any]] | None = None,
) -> tuple[VlmGroundingRaw | None, bool]:
    """Zero-shot VLM inspection scoped strictly to [core_start_sec, core_end_sec]."""
    settings = get_settings()
    image_parts = [
        {
            "inlineData": {
                "mimeType": "image/jpeg",
                "data": base64.b64encode(p.read_bytes()).decode("ascii"),
            }
        }
        for p in frames
    ]

    ing_str = ", ".join(
        f"{i['name']} ({i['quantity']})"
        if str(i.get("quantity", "")).strip().lower() not in {"as required", "as needed", "unspecified", "unspecified quantity", ""}
        else i["name"]
        for i in (ingredients_hint or [])
    ) or "none listed"
    core_range = (
        f"[{core_start_sec}s, {core_end_sec}s] (within context window [{padded_start_sec}s, {padded_end_sec}s])"
        if core_start_sec is not None and core_end_sec is not None
        else "the core action window"
    )

    base_prompt = (
        "You are a multimodal culinary vision assistant. Inspect these 3 sequential cooking "
        "frames (start, midpoint, end).\n"
        "Rules:\n"
        f"1) NEIGHBOR-BLEED GUARD: Use the full window for context, but describe ONLY the action occurring within {core_range} that matches the quote—do NOT include trailing actions from the next step.\n"
        "2) ADAPTIVE NEUTRAL SCALE ANCHOR: Use neutral scale-anchor terms (small bowl, mixing bowl, pan, ladle, spoon, spatula, measuring cup, hand). Only use 'katori' or 'chamcha' if it is unmistakably a traditional Indian steel katori/chamcha.\n"
        "3) IMPERATIVE ENGLISH ACTION & QUANTITY INJECTION: Write `translated_action` in clean English starting with an imperative cooking verb (e.g., Add, Cut, Whisk, Sift, Fold, Pour, Sauté, Bake, Slice, Serve). "
        "SINGLE SOURCE OF TRUTH: Use the EXACT quantity from `Detected recipe ingredients` (never re-estimate a different number) and include EVERY ingredient named in `original_quote`. Preserve exact verbs from on-screen text (e.g., 'Burst bubbles').\n"
        "4) TRANSFER COMPLETION: If `original_quote` ends with a transfer phrase (e.g., 'add it inside', 'pour into the pan'), include BOTH the bowl prep AND the transfer into the pan in `translated_action`.\n"
        "5) TEMPERATURE CHECK: If spoken vs on-screen temperatures disagree (e.g., 170C = 338F vs spoken 350F), explicitly note the discrepancy.\n"
        "6) Set confidence to 'low' only when key ingredients or actions are occluded/blurred. Always set estimated to true.\n"
        f"Trigger type: {trigger_type}\n"
        f"Spoken/detected quote (keep any traditional terms clear): {quote}\n"
        f"Detected recipe ingredients: {ing_str}\n"
        "Return strict JSON matching: "
        '{"translated_action": str, "estimated": true, "confidence": "high|medium|low", '
        '"visual_cue_label": str, "sensory_checklist": [str, ...]}'
    )

    models_to_try = [
        settings.model_vision_grounding,
        settings.model_vision_grounding_fb,
        settings.model_vision_check_pan,
        settings.model_text_cleanup,
    ]
    if preferred_model and preferred_model in models_to_try:
        models_to_try = [preferred_model] + [m for m in models_to_try if m != preferred_model]

    last_error = ""
    for attempt in range(2):
        prompt = base_prompt if attempt == 0 else f"{base_prompt}\nFix validation error: {last_error}"
        for model in models_to_try:
            try:
                raw_json = _gemini_generate_json(
                    model,
                    [{"text": prompt}, *image_parts],
                    temperature=settings.vlm_temperature,
                    api_key=settings.gemini_api_key,
                )
                return VlmGroundingRaw.model_validate_json(raw_json), False
            except (ValidationError, json.JSONDecodeError) as exc:
                last_error = str(exc)
                break
            except Exception as exc:
                last_error = str(exc)
                continue
    return None, True


def _clip_quote_to_window(
    llm_quote: str,
    words: list[dict[str, Any]],
    start_sec: float,
    end_sec: float,
) -> str:
    """Keep original_quote strictly scoped to words within [start_sec, end_sec]."""
    if not words:
        return llm_quote
    scoped = [
        str(w.get("word", "")).strip()
        for w in words
        if (start_sec - 0.5) <= float(w.get("start_sec", 0.0)) <= (end_sec + 0.5)
    ]
    scoped_text = " ".join(w for w in scoped if w).strip()
    if scoped_text and (len(llm_quote.split()) > 35 or len(scoped_text) < len(llm_quote)):
        return scoped_text
    return llm_quote


def _clean_action_placeholders(action: str) -> str:
    """Strip non-Latin parenthetical leaks and literal placeholder phrases."""
    cleaned = re.sub(r"\s*\([^)]*[^\x00-\x7F]+[^)]*\)", "", action)
    cleaned = re.sub(r"\b(as required|as needed|unspecified quantity|unspecified)\b\s*", "", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s{2,}", " ", cleaned).strip()


def _inject_quote_ingredients(
    action: str,
    quote: str,
    ingredients: list[dict[str, Any]],
) -> str:
    """Ensure every non-optional ingredient mentioned in original_quote appears in translated_action."""
    if not quote or quote == SILENT_QUOTE:
        return action
    q_low = quote.lower()
    a_low = action.lower()
    missing_from_action: list[str] = []

    for ing in ingredients:
        if ing.get("optional"):
            continue
        name = str(ing.get("name", "")).strip()
        if not name:
            continue
        tokens = _ingredient_specific_tokens(name)
        if not tokens:
            continue
        in_quote = all(re.search(rf"\b{re.escape(t)}\b", q_low) for t in tokens) if len(tokens) <= 2 else any(re.search(rf"\b{re.escape(t)}\b", q_low) for t in tokens)
        if not in_quote:
            continue
        in_action = all(re.search(rf"\b{re.escape(t)}\b", a_low) for t in tokens) if len(tokens) <= 2 else any(re.search(rf"\b{re.escape(t)}\b", a_low) for t in tokens)
        if not in_action:
            qty = str(ing.get("quantity", "")).strip()
            if qty and qty.lower() not in {"as required", "as needed", "unspecified", "unspecified quantity", "to taste"}:
                missing_from_action.append(f"{qty} {name}")
            else:
                missing_from_action.append(name)

    if not missing_from_action:
        return action
    joined = ", ".join(missing_from_action)
    if action.lower().startswith("add "):
        return f"Add {joined}, {action[4:]}"
    return f"Add {joined}, then {action[0].lower()}{action[1:]}" if len(action) > 1 else action


def detect_candidate_windows(
    transcript: dict[str, Any],
    spikes_sec: list[float],
    storyboard_path: Path,
    clip_duration: float | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], float | None, str]:
    """Fuse narration/timestamps/storyboard/spikes into content-based windows + structured ingredients."""
    settings = get_settings()
    storyboard_b64 = base64.b64encode(storyboard_path.read_bytes()).decode("ascii")
    full_text = (transcript.get("text") or "").strip()
    low_speech = len(full_text.split()) < 8

    speech_guidance = (
        "LOW-SPEECH / SILENT VIDEO: Speech is sparse or music-only. Segment primarily using "
        "visual scene-change spikes (`spikes_sec`) and storyboard transitions, setting `trigger_type: 'silent_gesture'`."
        if low_speech
        else "Whenever narration describes an action (in English, Hindi, Hinglish, or regional language), "
        "set `trigger_type` to `'vague_quantity'` or `'sensory_transition'` and keep `original_quote` in the spoken language/script. "
        "ONLY use `'silent_gesture'` when a visual action has no matching speech."
    )

    prompt = (
        "Analyze the full narration, word timestamps, FFmpeg scene-change spikes, and composite storyboard grid (1 frame/3s).\n"
        "1) UNIVERSAL INGREDIENT EXTRACTOR: Merge (a) spoken ingredients, (b) on-screen text overlays, and "
        "(c) clearly visible unmentioned ingredients into `ingredients[]` objects: "
        '{"name": str, "quantity": str, "source": "spoken|on_screen|visual", "is_vague": bool, "optional": bool}. '
        "When an on-screen text overlay gives an exact measurement (e.g. '1/2 tbsp Garlic', '1/4 cup Green Capsicum', '1/2 tbsp Vinegar', '2 tbsp Water'), "
        "always use that exact measurement with `source: 'on_screen'`, `is_vague: false` instead of vague spoken fallbacks like 'As required' or 'a little'. "
        "Do not emit duplicate synonym entries (e.g. merge 'Diced green capsicum' and 'Green pepper'). "
        "Mark `is_vague: true` for relative amounts like 'thoda sa', 'one handful', 'to taste', 'andaaz se'. "
        "Mark `optional: true` whenever the transcript uses phrases like 'if you want', 'you can add', 'or', 'skip', or 'whatever you prefer'.\n"
        "2) CONTENT-BASED PHASE CLASSIFICATION (NEVER time-based): Classify each segment by its content as "
        "`intro_preview | prep | cook | bake | serve | outro`. Fast-cut Reels may start `prep` at 0:01; long vlogs may talk before prepping. "
        "Mark `is_teaser: true` ONLY for opening finished-dish hooks (`intro_preview`) or outro beauty shots (`outro`).\n"
        f"3) {speech_guidance}\n"
        "Return strict JSON: {\"ingredients\": [...], \"windows\": [{\"start_sec\": float, "
        "\"end_sec\": float, \"trigger_type\": \"vague_quantity|sensory_transition|silent_gesture\", "
        "\"original_quote\": str, \"phase\": \"intro_preview|prep|cook|bake|serve|outro\", \"is_teaser\": bool}]}\n"
        f"Full narration: {full_text}\n"
        f"Transcript words: {json.dumps(transcript.get('words', []))}\n"
        f"Scene spikes (sec): {json.dumps(spikes_sec)}"
    )

    raw: str | None = None
    used_model: str = settings.model_vision_grounding
    last_exc: Exception | None = None
    for model in (
        settings.model_vision_grounding,
        settings.model_vision_grounding_fb,
        settings.model_vision_check_pan,
        settings.model_text_cleanup,
    ):
        try:
            raw = _gemini_generate_json(
                model,
                [
                    {"text": prompt},
                    {"inlineData": {"mimeType": "image/jpeg", "data": storyboard_b64}},
                ],
                temperature=settings.vlm_temperature,
                api_key=settings.gemini_api_key,
            )
            used_model = model
            break
        except Exception as exc:
            last_exc = exc
            continue
    if raw is None:
        raise last_exc or RuntimeError("All vision grounding models failed")

    parsed = json.loads(raw)
    ingredients = _normalize_ingredients(parsed.get("ingredients") or [])
    windows = parsed.get("windows") or []
    result: list[dict[str, Any]] = []
    outro_ts: float | None = None

    for w in windows:
        phase = w.get("phase", "prep")
        if phase == "outro":
            outro_ts = round(float(w.get("end_sec", 0.0)), 2)
        is_teaser = bool(w.get("is_teaser", False)) or phase in ("intro_preview", "outro")
        if is_teaser:
            continue

        core_start = max(0.0, round(float(w["start_sec"]), 2))
        core_end = max(core_start + 0.5, round(float(w["end_sec"]), 2))
        if core_end - core_start > 15.0:
            core_end = round(core_start + 15.0, 2)
        if clip_duration is not None:
            core_end = min(core_end, round(clip_duration, 2))
        pad_start, pad_end = pad_gesture_window(core_start, core_end, clip_duration=clip_duration)
        if pad_end - pad_start > 20.0:
            pad_end = round(pad_start + 20.0, 2)

        t_type = w.get("trigger_type", "silent_gesture")
        quote = (w.get("original_quote") or "").strip()
        if t_type == "silent_gesture" or not quote:
            quote = SILENT_QUOTE
        else:
            quote = _clip_quote_to_window(quote, transcript.get("words") or [], pad_start, pad_end)
        result.append({
            "core_start_sec": core_start,
            "core_end_sec": core_end,
            "start_sec": pad_start,
            "end_sec": pad_end,
            "trigger_type": t_type,
            "original_quote": quote,
            "phase": phase,
            "is_teaser": False,
        })
    return cap_and_unnest_windows(result), ingredients, outro_ts, used_model


def cap_and_unnest_windows(windows: list[dict[str, Any]], max_window_sec: float = 20.0) -> list[dict[str, Any]]:
    """Cap window widths and drop outer windows that completely contain a smaller specific window."""
    capped: list[dict[str, Any]] = []
    for w in windows:
        item = dict(w)
        if float(item["end_sec"]) - float(item["start_sec"]) > max_window_sec:
            item["end_sec"] = round(float(item["start_sec"]) + max_window_sec, 2)
        capped.append(item)

    filtered: list[dict[str, Any]] = []
    for idx, outer in enumerate(capped):
        o_start, o_end = float(outer["start_sec"]), float(outer["end_sec"])
        o_span = o_end - o_start
        contains_smaller = any(
            j != idx
            and float(inner["start_sec"]) >= o_start
            and float(inner["end_sec"]) <= o_end
            and (float(inner["end_sec"]) - float(inner["start_sec"])) < o_span
            for j, inner in enumerate(capped)
        )
        if not contains_smaller:
            filtered.append(outer)
    return filtered


def _action_tokens(text: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", text.lower()) if len(t) > 2 and t not in _STOPWORDS}


def _lead_verb(action: str) -> str:
    words = re.findall(r"[a-z]+", action.lower())
    return words[0] if words else ""


def _infer_phase(step: dict[str, Any]) -> str:
    """Infer recipe phase from vessel + action rather than defaulting to 'cook'."""
    cue = step.get("visual_cue_label", "").lower()
    action = step.get("translated_action", "").lower()
    verb = _lead_verb(action)
    if "plate" in cue or "plating" in cue or verb in {"serve", "transfer", "plate"} or any(w in action for w in ("plate", "plating", "garnish", "ready to serve")):
        return "serve"
    if "oven" in cue or verb == "bake":
        return "bake"
    has_heat_vessel = bool(re.search(r"\b(pan|tawa|griddle|kadhai|stove|hot oil)\b", f"{cue} {action}"))
    has_heat_verb = verb in {"heat", "saute", "sauté", "flip", "grease", "fry", "deep", "cook"}
    if has_heat_vessel or has_heat_verb:
        return "cook"
    if "bowl" in cue or verb in {"add", "mix", "whisk", "sift", "fold", "rest", "inspect", "soak", "pour", "cut", "toss", "coat", "season"}:
        return "prep"
    return step.get("phase", "prep")


def _steps_are_duplicate(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """Merge consecutive steps with same phase, vessel/action, and core verb + ingredient."""
    gap = float(b["start_sec"]) - float(a["end_sec"])
    if gap > 10.0:
        return False
    if a.get("phase") != b.get("phase"):
        return False

    verbs_a = {w for w in re.findall(r"[a-z]+", a.get("translated_action", "").lower()) if w in _COOKING_VERBS}
    verbs_b = {w for w in re.findall(r"[a-z]+", b.get("translated_action", "").lower()) if w in _COOKING_VERBS}
    verb_a, verb_b = _lead_verb(a.get("translated_action", "")), _lead_verb(b.get("translated_action", ""))

    tok_a = _action_tokens(a.get("translated_action", "")) - _COOKING_VERBS
    tok_b = _action_tokens(b.get("translated_action", "")) - _COOKING_VERBS
    if not tok_a or not tok_b:
        return False

    # Back-to-back overlapping cook steps with shared core cooking verb + main object (e.g. fry + paneer)
    shared_core_verbs = (verbs_a & verbs_b) & {"fry", "saute", "sauté", "bake"}
    shared_objects = (tok_a & tok_b) - {"oil", "medium", "high", "heat", "hot", "minutes", "little", "water"}
    if gap <= 2.0 and a.get("phase") == "cook" and shared_core_verbs and shared_objects:
        return True

    cue_a = a.get("visual_cue_label", "").strip().lower()
    cue_b = b.get("visual_cue_label", "").strip().lower()
    if not cue_a or cue_a != cue_b:
        return False
    if verb_a != verb_b:
        return False
    return bool(tok_a & tok_b) and (len(tok_a & tok_b) / len(tok_a | tok_b)) >= 0.45


def _trim_leading_fragment(quote: str) -> str:
    """Drop partial leading fragment before the first sentence boundary (e.g., 'little water. Done. Now...')."""
    if not quote or quote == SILENT_QUOTE:
        return quote
    if quote[0].islower() and ". " in quote[:45]:
        return quote.split(". ", 1)[1].strip()
    return quote


def deduplicate_overlapping_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge consecutive overlapping steps covering the same action and renumber 1..N."""
    if not steps:
        return []
    merged: list[dict[str, Any]] = [dict(steps[0])]
    for curr in steps[1:]:
        curr_copy = dict(curr)
        prev = merged[-1]
        if float(curr_copy["start_sec"]) < float(prev["end_sec"]):
            curr_copy["original_quote"] = _trim_leading_fragment(curr_copy.get("original_quote", ""))

        if _steps_are_duplicate(prev, curr_copy):
            prev["end_sec"] = max(float(prev["end_sec"]), float(curr_copy["end_sec"]))
            if len(curr_copy.get("translated_action", "")) > len(prev.get("translated_action", "")):
                prev["translated_action"] = curr_copy["translated_action"]
                prev["reference_frame_key"] = curr_copy["reference_frame_key"]
            if prev.get("original_quote") == SILENT_QUOTE and curr_copy.get("original_quote") != SILENT_QUOTE:
                prev["original_quote"] = curr_copy["original_quote"]
                prev["trigger_type"] = curr_copy["trigger_type"]
            merged_checks = list(dict.fromkeys([*prev.get("sensory_checklist", []), *curr_copy.get("sensory_checklist", [])]))
            prev["sensory_checklist"] = merged_checks[:6]
        else:
            merged.append(curr_copy)

    for idx, step in enumerate(merged, start=1):
        step["step_number"] = idx
    return merged


def _enforce_ingredient_quantities(action: str, ingredients: list[dict[str, Any]]) -> str:
    """Replace mismatched VLM quantities with exact quantities from ingredients[]."""
    updated = action
    for ing in ingredients:
        qty = str(ing.get("quantity", "")).strip()
        name = str(ing.get("name", "")).strip()
        if not name or not qty or ing.get("is_vague", True):
            continue
        if qty.lower() in {"as required", "as needed", "unspecified", "to taste"}:
            continue
        escaped_name = re.escape(name)
        pattern = rf"\b\d+(?:\s+\d+/\d+|/\d+|\.\d+)?\s*(?:tbsp|tsp|cups?|ml|g|grams?|kg|spoons?)\s+(?={escaped_name}\b)"
        updated = re.sub(pattern, f"{qty} ", updated, flags=re.IGNORECASE)
    return updated


def reconcile_recipe_with_transcript(
    transcript_text: str,
    ingredients: list[dict[str, Any]],
    steps: list[dict[str, Any]],
    outro_target_frame_key: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[str], str | None]:
    """Step B: Final quality-assurance editor reconciling steps & ingredients against transcript."""
    settings = get_settings()
    if not steps or not (settings.gemini_api_key or settings.openrouter_api_key):
        return steps, ingredients, find_missing_ingredients(ingredients, steps), outro_target_frame_key

    valid_frames = {s["reference_frame_key"]: s for s in steps if s.get("reference_frame_key")}
    compact_steps = [
        {
            "step_number": s["step_number"],
            "start_sec": s["start_sec"],
            "end_sec": s["end_sec"],
            "original_quote": s["original_quote"],
            "translated_action": s["translated_action"],
            "phase": s.get("phase", "prep"),
            "visual_cue_label": s.get("visual_cue_label", ""),
            "sensory_checklist": s.get("sensory_checklist", []),
            "reference_frame_key": s["reference_frame_key"],
        }
        for s in steps
    ]

    prompt = (
        "You are the final quality-assurance editor for a cooking-video recipe extractor.\n"
        "You will receive:\n"
        "1. `transcript`: the full spoken narration from the video.\n"
        "2. `ingredients`: the extracted ingredient list (name, quantity, source, is_vague, optional).\n"
        "3. `steps`: the grounded recipe steps generated by a vision model.\n\n"
        "Your job is to reconcile `steps` and `ingredients` against `transcript` and return a clean, accurate, cook-along-ready JSON object.\n\n"
        "### Rules (Follow Strictly)\n"
        "1. **Preserve visual truth & keys:**\n"
        "   - Do NOT invent new timestamps or change `reference_frame_key` values.\n"
        "   - Do NOT delete `sensory_checklist` items or override `source: \"on_screen\"` quantities with vague spoken phrases like \"a little\" or \"as required\".\n"
        "   - Keep `original_quote` authentic to the transcript (even if it is in Hindi/Hinglish); only clean up obvious leading/trailing sentence fragments that clearly belong to the previous/next step.\n"
        "2. **Align `translated_action` with the actual action in `original_quote`:**\n"
        "   - Every `translated_action` must be clean English (strip any parenthetical non-Latin text like \"(अदरक)\") and start with an imperative cooking verb (e.g., Add, Cut, Mix, Heat, Fry, Remove, Sauté, Pour, Flip, Bake, Taste, Turn off, Plate, Serve).\n"
        "   - Never echo promotional text or captions (e.g., \"Really good homemade cake!\").\n"
        "   - Only include ingredients that are actively being added or manipulated in that step. Do NOT prepend \"Add <ingredient>\" when the transcript only mentions it as context, a reason, or something already in the pan (e.g., \"coat the paneer very well\" or \"because soy sauce has salt\").\n"
        "   - Never leave placeholder phrases like \"as required\", \"as needed\", or \"unspecified\" inside `translated_action`. If an ingredient has an exact quantity in `ingredients[]`, use that exact quantity.\n"
        "3. **Deduplicate & merge redundant steps:**\n"
        "   - If two consecutive steps in the same phase repeat the exact same cooking stage (e.g., two back-to-back windows of \"fry paneer in hot oil\"), merge them into one step: keep the earlier `start_sec`, the later `end_sec`, combine their `sensory_checklist` without duplicates, and keep the clearer `reference_frame_key`.\n"
        "   - Renumber `step_number` sequentially from `1..N`.\n"
        "4. **Assign `phase` strictly:**\n"
        "   - `\"prep\"`: cutting, mixing, coating, sifting, making a slurry, or combining ingredients with no heat/stove/oven.\n"
        "   - `\"cook\"` / `\"bake\"`: heating oil, frying, sautéing, simmering, flipping, tasting/adjusting on the stove, or baking in an oven.\n"
        "   - `\"serve\"`: turning off the gas/heat, plating, garnishing for serving, cooling to slice, or serving.\n"
        "5. **Set `ingredients[].optional` and `missing_ingredients` accurately:**\n"
        "   - Mark `optional: true` for substitutes or avoidable items (\"if you want\", \"optional\", \"you can avoid\", \"or\", \"whatever you prefer\").\n"
        "   - Deduplicate obvious synonyms (e.g., \"green capsicum\" vs. \"green pepper\").\n"
        "   - List in `missing_ingredients` ONLY non-optional ingredients from `ingredients[]` that are genuinely absent from all steps.\n"
        "6. **Set `outro_target_frame_key` and `needs_review`:**\n"
        "   - If `outro_target_frame_key` is null, set it to the `reference_frame_key` of the final `phase: \"serve\"` step.\n"
        "   - Set `needs_review: true` (and populate `review_reasons[]`) only if a real issue remains: `missing_ingredient`, `low_confidence`, `non_action_caption`, or `window_overlap` (two steps overlapping by more than 50%). Otherwise set `needs_review: false` and `review_reasons: []`.\n\n"
        f"TRANSCRIPT:\n{transcript_text}\n\n"
        f"INGREDIENTS:\n{json.dumps(ingredients)}\n\n"
        f"STEPS:\n{json.dumps(compact_steps)}\n\n"
        "Return ONLY the reconciled JSON matching this schema:\n"
        "{\n"
        "  \"ingredients\": [...],\n"
        "  \"missing_ingredients\": [...],\n"
        "  \"outro_target_frame_key\": \"string or null\",\n"
        "  \"steps\": [...],\n"
        "  \"needs_review\": boolean,\n"
        "  \"review_reasons\": [...]\n"
        "}"
    )

    model = settings.model_text_cleanup or "gemini-2.5-flash"
    for candidate_model in (model, settings.model_vision_grounding_fb):
        try:
            raw = _gemini_generate_json(
                candidate_model,
                [{"text": prompt}],
                temperature=0.1,
                api_key=settings.gemini_api_key,
            )
            parsed = json.loads(raw)
            break
        except Exception:
            parsed = None
            continue

    if parsed:
        try:
            by_frame = {s["reference_frame_key"]: s for s in steps}
            reconciled: list[dict[str, Any]] = []
            for item in (parsed.get("steps") or []):
                fkey = item.get("reference_frame_key", "")
                base = by_frame.get(fkey)
                if base is None:
                    continue
                merged = dict(base)
                merged["start_sec"] = float(item.get("start_sec", base["start_sec"]))
                merged["end_sec"] = float(item.get("end_sec", base["end_sec"]))
                if item.get("original_quote"):
                    merged["original_quote"] = str(item["original_quote"]).strip()
                action = str(item.get("translated_action", "")).strip()
                if len(action) >= 3:
                    merged["translated_action"] = _clean_action_placeholders(action)
                phase = item.get("phase", base.get("phase", "prep"))
                if phase in ("prep", "cook", "bake", "serve"):
                    merged["phase"] = phase
                if item.get("visual_cue_label"):
                    merged["visual_cue_label"] = str(item["visual_cue_label"]).strip()
                if isinstance(item.get("sensory_checklist"), list) and item["sensory_checklist"]:
                    merged["sensory_checklist"] = [str(c) for c in item["sensory_checklist"]]
                reconciled.append(merged)

            reconciled_ings = _normalize_ingredients(parsed.get("ingredients")) if isinstance(parsed.get("ingredients"), list) else ingredients
            if reconciled:
                for idx, s in enumerate(reconciled, start=1):
                    s["step_number"] = idx
                outro_key = outro_target_frame_key or parsed.get("outro_target_frame_key")
                if outro_key not in valid_frames and outro_key != outro_target_frame_key:
                    outro_key = outro_target_frame_key
                if not outro_key:
                    serve_steps = [s for s in reconciled if s.get("phase") == "serve"]
                    if serve_steps:
                        outro_key = serve_steps[-1]["reference_frame_key"]
                missing_ings = find_missing_ingredients(reconciled_ings, reconciled)
                return reconciled, reconciled_ings, missing_ings, outro_key
        except Exception:
            pass
    return steps, ingredients, find_missing_ingredients(ingredients, steps), outro_target_frame_key


def reconcile_steps_global(
    steps: list[dict[str, Any]],
    model: str,
    ingredients: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Single-call lightweight pass to strip neighbor bleed, sync quantities, and enforce imperative verbs."""
    settings = get_settings()
    if len(steps) < 2 or not settings.gemini_api_key:
        return deduplicate_overlapping_steps(steps)

    compact = [
        {
            "step_number": s["step_number"],
            "original_quote": s["original_quote"],
            "translated_action": s["translated_action"],
        }
        for s in steps
    ]
    ing_list = [f"{i['name']}: {i['quantity']}" for i in (ingredients or []) if not i.get("optional")]
    prompt = (
        "Clean this ordered cooking step list:\n"
        "1) Strip any trailing clause that belongs to the next step (neighbor bleed).\n"
        "2) Rewrite every `translated_action` to start with an imperative English cooking verb.\n"
        "3) Ensure EVERY ingredient named in `original_quote` appears in `translated_action` using the EXACT quantity from `Ingredients`.\n"
        "4) If `original_quote` ends with a transfer phrase ('add it inside', 'pour into pan'), keep the transfer action in `translated_action`.\n"
        "Return JSON: {\"steps\": [{\"step_number\": int, \"translated_action\": str}]}\n"
        f"Ingredients: {json.dumps(ing_list)}\n"
        f"Input: {json.dumps(compact)}"
    )
    try:
        reconcile_model = settings.model_text_cleanup if "/" in model else model
        raw = _gemini_generate_json(
            reconcile_model,
            [{"text": prompt}],
            temperature=0.1,
            api_key=settings.gemini_api_key,
        )
        updates = {int(item["step_number"]): item["translated_action"] for item in (json.loads(raw).get("steps") or [])}
        for s in steps:
            if s["step_number"] in updates and len(updates[s["step_number"]].strip()) >= 3:
                s["translated_action"] = updates[s["step_number"]].strip()
    except Exception:
        pass
    for s in steps:
        s["translated_action"] = _enforce_ingredient_quantities(s.get("translated_action", ""), ingredients or [])
    return deduplicate_overlapping_steps(steps)


def _ingredient_specific_tokens(name: str) -> list[str]:
    tokens = [
        w for w in re.findall(r"[a-z]+", name.lower())
        if len(w) > 2 and w not in {"tsp", "tbsp", "cup", "cups", "grams", "gram", "plain", "chopped", "finely"}
    ]
    specific = [w for w in tokens if w not in _GENERIC_NOUNS]
    return specific or tokens


def find_missing_ingredients(ingredients: list[Any], steps: list[dict[str, Any]]) -> list[str]:
    """Strictly match specific ingredient nouns against translated_action + original_quote."""
    corpus = " ".join(
        f"{s.get('translated_action', '')} {s.get('original_quote', '')}"
        for s in steps
    ).lower()
    missing: list[str] = []
    for item in ingredients:
        if isinstance(item, dict) and item.get("optional") is True:
            continue
        label = item.get("name", "") if isinstance(item, dict) else str(item)
        tokens = _ingredient_specific_tokens(label)
        if not tokens:
            continue
        # Require all specific modifier tokens (e.g., both 'coriander' and 'leaves' when distinguishing from powder)
        full_tokens = [
            w for w in re.findall(r"[a-z]+", label.lower())
            if len(w) > 2 and w not in {"tsp", "tbsp", "cup", "cups", "grams", "gram", "plain"}
        ]
        if "leaves" in full_tokens or "powder" in full_tokens:
            matched = all(w in corpus for w in full_tokens)
        else:
            matched = any(w in corpus for w in tokens)
        if not matched:
            missing.append(label)
    return missing


def _find_ingredient_timestamp(ingredient_name: str, words: list[dict[str, Any]]) -> float | None:
    tokens = _ingredient_specific_tokens(ingredient_name)
    for idx, w in enumerate(words):
        word_text = str(w.get("word", "")).lower()
        if any(tok in word_text for tok in tokens):
            return float(w.get("start_sec", 0.0))
    return None


def find_uncovered_action_gaps(
    steps: list[dict[str, Any]],
    transcript: dict[str, Any],
    clip_duration: float | None,
    min_gap_sec: float = 25.0,
) -> list[tuple[float, float]]:
    """Find mid-recipe or tail gaps > 25s that still contain spoken cooking/serving cues."""
    if not steps:
        return []
    words = transcript.get("words") or []
    ordered = sorted(steps, key=lambda s: float(s["start_sec"]))

    candidate_ranges: list[tuple[float, float]] = []
    for i in range(len(ordered) - 1):
        g_start = float(ordered[i]["end_sec"])
        g_end = float(ordered[i + 1]["start_sec"])
        if g_end - g_start > min_gap_sec:
            candidate_ranges.append((g_start, g_end))

    if clip_duration is not None:
        tail_start = float(ordered[-1]["end_sec"])
        tail_end = round(clip_duration - 5.0, 2)
        if tail_end - tail_start > min_gap_sec:
            candidate_ranges.append((tail_start, tail_end))

    action_windows: list[tuple[float, float]] = []
    for g_start, g_end in candidate_ranges:
        gap_words = [
            w for w in words
            if g_start <= float(w.get("start_sec", 0.0)) <= g_end
        ]
        hit_times = [
            float(w.get("start_sec", 0.0))
            for w in gap_words
            if any(cue in str(w.get("word", "")).lower() for cue in _GAP_ACTION_CUES)
        ]
        if not hit_times:
            continue
        cursor = hit_times[0]
        for t in hit_times:
            if t < cursor:
                continue
            w_start = max(g_start, round(t - 3.0, 2))
            w_end = min(g_end, round(w_start + 16.0, 2))
            if w_end - w_start >= 4.0:
                action_windows.append((w_start, w_end))
            cursor = w_end + 2.0
    return action_windows


def backfill_action_gaps(
    steps: list[dict[str, Any]],
    ingredients: list[dict[str, Any]],
    transcript: dict[str, Any],
    video_path: Path,
    work_dir: Path,
    recipe_id: str,
    clip_index: int,
    working_video_key: str,
    clip_duration: float | None,
    working_model: str,
    s3: Any,
    media_bucket: str,
    next_step_idx: int,
) -> list[dict[str, Any]]:
    """Ground uncovered mid-recipe and tail cooking/serving windows."""
    gaps = find_uncovered_action_gaps(steps, transcript, clip_duration)
    if not gaps:
        return []
    words = transcript.get("words") or []
    added: list[dict[str, Any]] = []
    for offset, (core_start, core_end) in enumerate(gaps):
        pad_start, pad_end = pad_gesture_window(core_start, core_end, clip_duration=clip_duration)
        if pad_end - pad_start > 20.0:
            pad_end = round(pad_start + 20.0, 2)
        quote_words = [
            str(w.get("word", ""))
            for w in words
            if core_start - 1.5 <= float(w.get("start_sec", 0.0)) <= core_end + 1.5
        ]
        quote = " ".join(quote_words).strip() or "[Action detected in gap]"
        step_num = next_step_idx + offset
        frames = extract_keyframes(video_path, pad_start, pad_end, work_dir, f"gap_{step_num}")
        frame_key = f"frames/{recipe_id}/clip{clip_index}_step{step_num}_target.jpg"
        s3.upload_file(str(frames[2]), media_bucket, frame_key, ExtraArgs={"ContentType": "image/jpeg"})

        vlm_out, failed = inspect_visual_cue(
            frames,
            quote,
            "sensory_transition",
            core_start_sec=core_start,
            core_end_sec=core_end,
            padded_start_sec=pad_start,
            padded_end_sec=pad_end,
            preferred_model=working_model,
            ingredients_hint=ingredients,
        )
        if not failed and vlm_out is not None:
            step_obj = {
                "step_number": step_num,
                "clip_index": clip_index,
                "clip_video_key": working_video_key,
                "start_sec": pad_start,
                "end_sec": pad_end,
                "trigger_type": "sensory_transition",
                "original_quote": quote,
                **vlm_out.model_dump(),
                "reference_frame_key": frame_key,
                "phase": "cook",
                "is_teaser": False,
                "user_override": None,
                "needs_review": False,
                "review_reasons": [],
            }
            step_obj["phase"] = _infer_phase(step_obj)
            added.append(step_obj)
    return added


def backfill_missing_ingredients(
    missing: list[str],
    ingredients: list[dict[str, Any]],
    transcript: dict[str, Any],
    video_path: Path,
    work_dir: Path,
    recipe_id: str,
    clip_index: int,
    working_video_key: str,
    clip_duration: float | None,
    working_model: str,
    s3: Any,
    media_bucket: str,
    next_step_idx: int,
) -> list[dict[str, Any]]:
    """Create targeted backfill steps for any ingredients omitted from initial windows."""
    if not missing:
        return []
    words = transcript.get("words") or []
    clusters: list[dict[str, Any]] = []
    for name in missing:
        ts = _find_ingredient_timestamp(name, words)
        if ts is None:
            continue
        placed = False
        for c in clusters:
            if abs(ts - c["ts"]) <= 12.0:
                c["items"].append(name)
                c["end_ts"] = max(c["end_ts"], ts)
                placed = True
                break
        if not placed:
            clusters.append({"ts": ts, "end_ts": ts, "items": [name]})

    backfilled: list[dict[str, Any]] = []
    for offset, cluster in enumerate(clusters):
        core_start = max(0.0, round(cluster["ts"] - 4.0, 2))
        core_end = min(round(core_start + 11.0, 2), round(cluster["end_ts"] + 7.0, 2))
        if clip_duration is not None:
            core_end = min(core_end, round(clip_duration, 2))
        pad_start, pad_end = pad_gesture_window(core_start, core_end, clip_duration=clip_duration)
        if pad_end - pad_start > 16.0:
            pad_end = round(pad_start + 16.0, 2)

        quote_words = [
            str(w.get("word", ""))
            for w in words
            if core_start - 2.0 <= float(w.get("start_sec", 0.0)) <= core_end + 2.0
        ]
        quote = " ".join(quote_words).strip() or f"Add {', '.join(cluster['items'])}"
        hint_items = [i for i in ingredients if i["name"] in cluster["items"]] or [
            {"name": n, "quantity": "as shown", "source": "spoken", "is_vague": True} for n in cluster["items"]
        ]

        step_num = next_step_idx + offset
        frames = extract_keyframes(video_path, pad_start, pad_end, work_dir, f"backfill_{step_num}")
        frame_key = f"frames/{recipe_id}/clip{clip_index}_step{step_num}_target.jpg"
        s3.upload_file(str(frames[2]), media_bucket, frame_key, ExtraArgs={"ContentType": "image/jpeg"})

        vlm_out, failed = inspect_visual_cue(
            frames,
            quote,
            "vague_quantity",
            core_start_sec=core_start,
            core_end_sec=core_end,
            padded_start_sec=pad_start,
            padded_end_sec=pad_end,
            preferred_model=working_model,
            ingredients_hint=hint_items,
        )
        if not failed and vlm_out is not None:
            step_obj = {
                "step_number": step_num,
                "clip_index": clip_index,
                "clip_video_key": working_video_key,
                "start_sec": pad_start,
                "end_sec": pad_end,
                "trigger_type": "vague_quantity",
                "original_quote": quote,
                **vlm_out.model_dump(),
                "reference_frame_key": frame_key,
                "phase": "prep",
                "is_teaser": False,
                "user_override": None,
                "needs_review": False,
                "review_reasons": [],
            }
            step_obj["phase"] = _infer_phase(step_obj)
            backfilled.append(step_obj)
    return backfilled


def _has_temp_or_unit_conflict(step: dict[str, Any]) -> bool:
    text = f"{step.get('original_quote', '')} {step.get('translated_action', '')} {' '.join(step.get('sensory_checklist', []))}"
    c_match = re.search(r"(\d{2,3})\s*(?:°\s*c|c\b|celsius)", text.lower())
    f_match = re.search(r"(\d{2,3})\s*(?:°\s*f|f\b|fahrenheit)", text.lower())
    if c_match and f_match:
        expected_f = round(int(c_match.group(1)) * 9 / 5 + 32)
        if abs(expected_f - int(f_match.group(1))) >= 10:
            return True
    return False


def _is_non_action_caption(translated_action: str) -> bool:
    words = re.findall(r"[a-z]+", translated_action.lower())
    return not words or words[0] in _IMPERATIVE_NON_VERBS


def _has_placeholder_quantity(action: str) -> bool:
    return bool(re.search(r"\b(as required|as needed|unspecified quantity|unspecified)\b", action, flags=re.IGNORECASE))


def _has_window_overlap_issue(idx: int, steps: list[dict[str, Any]]) -> bool:
    curr = steps[idx]
    dur = float(curr["end_sec"]) - float(curr["start_sec"])
    if dur > 25.0:
        return True
    for j in (idx - 1, idx + 1):
        if 0 <= j < len(steps):
            other = steps[j]
            overlap = min(float(curr["end_sec"]), float(other["end_sec"])) - max(float(curr["start_sec"]), float(other["start_sec"]))
            min_dur = min(dur, float(other["end_sec"]) - float(other["start_sec"]))
            if overlap > 0 and min_dur > 0 and (overlap / min_dur) > 0.5:
                return True
    return False


def calibrate_needs_review(
    steps: list[dict[str, Any]],
    missing_ingredients: list[str],
) -> tuple[list[dict[str, Any]], bool, list[str]]:
    """Final invariant gate: populate actionable review_reasons[] per step and at the top level."""
    top_reasons: list[str] = []
    if missing_ingredients:
        top_reasons.append("missing_ingredient")

    for idx, step in enumerate(steps):
        reasons: list[str] = list(step.get("review_reasons") or [])
        if step.get("confidence") == "low" and "low_confidence" not in reasons:
            reasons.append("low_confidence")
        if idx > 0 and _steps_are_duplicate(steps[idx - 1], step) and "possible_duplicate" not in reasons:
            reasons.append("possible_duplicate")
        if _has_temp_or_unit_conflict(step) and "temp_or_unit_conflict" not in reasons:
            reasons.append("temp_or_unit_conflict")
        if _is_non_action_caption(step.get("translated_action", "")) and "non_action_caption" not in reasons:
            reasons.append("non_action_caption")
        if _has_placeholder_quantity(step.get("translated_action", "")) and "placeholder_quantity" not in reasons:
            reasons.append("placeholder_quantity")
        if _has_window_overlap_issue(idx, steps) and "window_overlap" not in reasons:
            reasons.append("window_overlap")

        step["review_reasons"] = reasons
        step["needs_review"] = bool(reasons) or bool(step.get("needs_review", False))
        for r in reasons:
            if r not in top_reasons:
                top_reasons.append(r)

    any_review = bool(top_reasons) or any(s.get("needs_review") for s in steps)
    return steps, any_review, top_reasons


def run_agent_grounding(
    recipe_id: str,
    clip_index: int,
    job_id: str,
    working_video_key: str,
    storyboard_key: str,
    transcript: dict[str, Any],
    spikes_sec: list[float],
) -> dict[str, Any]:
    """Run cleanup, content-based windowing, core-scoped grounding, reconciliation, and diagnostics."""
    settings = get_settings()
    s3 = get_s3_client()
    work_dir = Path("/tmp") / f"ground_{job_id}"
    work_dir.mkdir(parents=True, exist_ok=True)
    video_path = work_dir / "working.mp4"
    storyboard_path = work_dir / "storyboard.jpg"

    try:
        s3.download_file(settings.media_bucket, working_video_key, str(video_path))
        s3.download_file(settings.media_bucket, storyboard_key, str(storyboard_path))

        cleaned_transcript = cleanup_culinary_transcript(transcript)
        clip_duration = _probe_duration_sec(video_path)
        windows, ingredients, outro_ts, working_model = detect_candidate_windows(
            cleaned_transcript,
            spikes_sec,
            storyboard_path,
            clip_duration=clip_duration,
        )

        outro_target_frame_key: str | None = None
        if outro_ts is not None:
            outro_frames = extract_keyframes(video_path, max(0.0, outro_ts - 1.0), outro_ts, work_dir, "outro")
            outro_target_frame_key = f"frames/{recipe_id}/clip{clip_index}_target_result.jpg"
            s3.upload_file(str(outro_frames[2]), settings.media_bucket, outro_target_frame_key, ExtraArgs={"ContentType": "image/jpeg"})

        steps: list[dict[str, Any]] = []
        for idx, win in enumerate(windows, start=1):
            frames = extract_keyframes(
                video_path,
                win["start_sec"],
                win["end_sec"],
                work_dir,
                f"step_{idx}",
            )
            target_frame = frames[2]
            frame_key = f"frames/{recipe_id}/clip{clip_index}_step{idx}_target.jpg"
            s3.upload_file(
                str(target_frame),
                settings.media_bucket,
                frame_key,
                ExtraArgs={"ContentType": "image/jpeg"},
            )

            quote_low = win["original_quote"].lower()
            step_ings = [
                ing for ing in ingredients
                if any(re.search(rf"\b{re.escape(t)}\b", quote_low) for t in _ingredient_specific_tokens(ing["name"]))
            ]
            vlm_out, failed = inspect_visual_cue(
                frames,
                win["original_quote"],
                win["trigger_type"],
                core_start_sec=win.get("core_start_sec"),
                core_end_sec=win.get("core_end_sec"),
                padded_start_sec=win["start_sec"],
                padded_end_sec=win["end_sec"],
                preferred_model=working_model,
                ingredients_hint=step_ings,
            )
            if failed or vlm_out is None:
                steps.append({
                    "step_number": idx,
                    "clip_index": clip_index,
                    "clip_video_key": working_video_key,
                    "start_sec": win["start_sec"],
                    "end_sec": win["end_sec"],
                    "trigger_type": win["trigger_type"],
                    "original_quote": win["original_quote"],
                    "translated_action": "Review step manually (visual grounding needs review).",
                    "estimated": True,
                    "confidence": "low",
                    "visual_cue_label": "Needs manual review",
                    "reference_frame_key": frame_key,
                    "sensory_checklist": ["Verify visual readiness before proceeding"],
                    "phase": win.get("phase", "prep"),
                    "is_teaser": False,
                    "user_override": None,
                    "needs_review": True,
                    "review_reasons": ["low_confidence"],
                })
            else:
                steps.append({
                    "step_number": idx,
                    "clip_index": clip_index,
                    "clip_video_key": working_video_key,
                    "start_sec": win["start_sec"],
                    "end_sec": win["end_sec"],
                    "trigger_type": win["trigger_type"],
                    "original_quote": win["original_quote"],
                    **vlm_out.model_dump(),
                    "reference_frame_key": frame_key,
                    "phase": win.get("phase", "prep"),
                    "is_teaser": False,
                    "user_override": None,
                    "needs_review": False,
                    "review_reasons": [],
                })

        reconciled = reconcile_steps_global(steps, working_model, ingredients=ingredients)
        initial_missing = find_missing_ingredients(ingredients, reconciled)
        if initial_missing:
            extra_steps = backfill_missing_ingredients(
                missing=initial_missing,
                ingredients=ingredients,
                transcript=cleaned_transcript,
                video_path=video_path,
                work_dir=work_dir,
                recipe_id=recipe_id,
                clip_index=clip_index,
                working_video_key=working_video_key,
                clip_duration=clip_duration,
                working_model=working_model,
                s3=s3,
                media_bucket=settings.media_bucket,
                next_step_idx=len(windows) + 1,
            )
            if extra_steps:
                combined = sorted([*reconciled, *extra_steps], key=lambda s: float(s["start_sec"]))
                reconciled = deduplicate_overlapping_steps(combined)

        gap_steps = backfill_action_gaps(
            steps=reconciled,
            ingredients=ingredients,
            transcript=cleaned_transcript,
            video_path=video_path,
            work_dir=work_dir,
            recipe_id=recipe_id,
            clip_index=clip_index,
            working_video_key=working_video_key,
            clip_duration=clip_duration,
            working_model=working_model,
            s3=s3,
            media_bucket=settings.media_bucket,
            next_step_idx=len(windows) + len(initial_missing) + 10,
        )
        if gap_steps:
            combined = sorted([*reconciled, *gap_steps], key=lambda s: float(s["start_sec"]))
            reconciled = deduplicate_overlapping_steps(combined)

        # Step B: Global transcript + ingredients reconciliation
        reconciled, ingredients, missing_ingredients, outro_target_frame_key = reconcile_recipe_with_transcript(
            transcript_text=(cleaned_transcript.get("text") or "").strip(),
            ingredients=ingredients,
            steps=reconciled,
            outro_target_frame_key=outro_target_frame_key,
        )

        # Lightweight Python sanity check: clean placeholders, 1..N numbering, outro fallback, and needs_review
        for idx, s in enumerate(reconciled, start=1):
            s["step_number"] = idx
            s["translated_action"] = _clean_action_placeholders(s.get("translated_action", ""))
        if outro_target_frame_key is None and reconciled:
            serve_steps = [s for s in reconciled if s.get("phase") == "serve"]
            if serve_steps:
                outro_target_frame_key = serve_steps[-1].get("reference_frame_key")

        calibrated, any_needs_review, top_reasons = calibrate_needs_review(reconciled, missing_ingredients)
        return {
            "ingredients": ingredients,
            "missing_ingredients": missing_ingredients,
            "outro_target_frame_key": outro_target_frame_key,
            "steps": calibrated,
            "needs_review": any_needs_review,
            "review_reasons": top_reasons,
        }
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)
