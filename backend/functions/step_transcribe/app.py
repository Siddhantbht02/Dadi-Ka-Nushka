"""Phase 1: Audio transcription Lambda with SHA-256 S3 cache, Groq Whisper, and Sarvam fallback."""

import json
from pathlib import Path
import shutil
import struct
import time
from typing import Any
import wave
from botocore.exceptions import ClientError
import httpx

from shared.config import get_settings
from shared.storage import get_s3_client, sha256_file


def _call_groq_whisper(audio_path: Path, api_key: str, model: str) -> dict[str, Any]:
    url = "https://api.groq.com/openai/v1/audio/transcriptions"
    headers = {"Authorization": f"Bearer {api_key}"}

    for attempt in range(3):
        with open(audio_path, "rb") as audio_file:
            files = {"file": (audio_path.name, audio_file, "audio/wav")}
            data = {
                "model": model,
                "response_format": "verbose_json",
                "timestamp_granularities[]": "word",
            }
            with httpx.Client(timeout=90.0) as client:
                resp = client.post(url, headers=headers, files=files, data=data)
        if resp.status_code == 200:
            raw = resp.json()
            words = [
                {
                    "word": w.get("word", "").strip(),
                    "start_sec": float(w.get("start", 0.0)),
                    "end_sec": float(w.get("end", 0.0)),
                }
                for w in (raw.get("words") or [])
            ]
            return {
                "provider": "groq",
                "model": model,
                "text": raw.get("text", ""),
                "words": words,
            }
        if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            time.sleep(2 ** attempt)
            continue
        resp.raise_for_status()
    raise RuntimeError("Groq transcription exhausted retries")


def _detect_speech_segments(pcm_bytes: bytes, sample_rate: int, frame_ms: int = 200) -> list[tuple[float, float]]:
    """Simple energy-based VAD returning active (start_sec, end_sec) speech intervals."""
    samples_per_frame = max(1, int(sample_rate * frame_ms / 1000))
    bytes_per_frame = samples_per_frame * 2  # 16-bit mono PCM
    if len(pcm_bytes) < bytes_per_frame:
        return []

    energies: list[float] = []
    for pos in range(0, len(pcm_bytes) - bytes_per_frame + 1, bytes_per_frame):
        chunk = pcm_bytes[pos : pos + bytes_per_frame]
        vals = struct.unpack(f"<{samples_per_frame}h", chunk)
        rms = (sum(v * v for v in vals) / samples_per_frame) ** 0.5
        energies.append(rms)

    if not energies:
        return []
    peak = max(energies)
    if peak < 150.0:
        return []
    threshold = max(150.0, peak * 0.12)

    segments: list[tuple[float, float]] = []
    in_seg = False
    seg_start = 0.0
    frame_sec = frame_ms / 1000.0
    for idx, rms in enumerate(energies):
        t = idx * frame_sec
        if rms >= threshold and not in_seg:
            in_seg = True
            seg_start = t
        elif rms < threshold and in_seg:
            in_seg = False
            segments.append((round(seg_start, 2), round(t, 2)))
    if in_seg:
        segments.append((round(seg_start, 2), round(len(energies) * frame_sec, 2)))
    return segments


def _synthesize_chunk_words(
    text: str,
    offset_sec: float,
    duration_sec: float,
    pcm_bytes: bytes | None = None,
    sample_rate: int = 16000,
) -> list[dict[str, Any]]:
    """Distribute words across VAD speech segments (or evenly if VAD unavailable)."""
    tokens = [t for t in text.split() if t.strip()]
    if not tokens:
        return []

    segments = _detect_speech_segments(pcm_bytes, sample_rate) if pcm_bytes else []
    if not segments:
        step = max(0.05, duration_sec / len(tokens))
        return [
            {
                "word": tok,
                "start_sec": round(offset_sec + i * step, 2),
                "end_sec": round(offset_sec + (i + 1) * step, 2),
            }
            for i, tok in enumerate(tokens)
        ]

    total_speech = sum(max(0.05, end - start) for start, end in segments)
    words: list[dict[str, Any]] = []
    tok_idx = 0
    for seg_idx, (seg_start, seg_end) in enumerate(segments):
        seg_dur = max(0.05, seg_end - seg_start)
        if seg_idx == len(segments) - 1:
            count = len(tokens) - tok_idx
        else:
            count = max(0, round(len(tokens) * (seg_dur / total_speech)))
        if count <= 0:
            continue
        step = seg_dur / count
        for j in range(count):
            if tok_idx >= len(tokens):
                break
            words.append({
                "word": tokens[tok_idx],
                "start_sec": round(offset_sec + seg_start + j * step, 2),
                "end_sec": round(offset_sec + seg_start + (j + 1) * step, 2),
            })
            tok_idx += 1
    return words


def _call_sarvam_single(
    audio_path: Path,
    api_key: str,
    model: str,
    offset_sec: float = 0.0,
    chunk_duration_sec: float = 25.0,
    pcm_bytes: bytes | None = None,
    sample_rate: int = 16000,
) -> tuple[str, list[dict[str, Any]]]:
    url = "https://api.sarvam.ai/speech-to-text-translate"
    headers = {"api-subscription-key": api_key}
    with open(audio_path, "rb") as audio_file:
        files = {"file": (audio_path.name, audio_file, "audio/wav")}
        data = {"model": model, "with_timestamps": "true"}
        with httpx.Client(timeout=90.0) as client:
            resp = client.post(url, headers=headers, files=files, data=data)
    resp.raise_for_status()
    raw = resp.json()
    transcript_text = (raw.get("transcript") or "").strip()
    timestamps = raw.get("timestamps") or {}
    words_list = timestamps.get("words") or []
    starts = timestamps.get("start_time_seconds") or []
    ends = timestamps.get("end_time_seconds") or []
    if words_list:
        words = [
            {
                "word": str(w),
                "start_sec": round((float(starts[i]) if i < len(starts) else 0.0) + offset_sec, 2),
                "end_sec": round((float(ends[i]) if i < len(ends) else 0.0) + offset_sec, 2),
            }
            for i, w in enumerate(words_list)
        ]
    else:
        words = _synthesize_chunk_words(
            transcript_text,
            offset_sec,
            chunk_duration_sec,
            pcm_bytes=pcm_bytes,
            sample_rate=sample_rate,
        )
    return transcript_text, words


def _call_sarvam_stt(audio_path: Path, api_key: str, model: str, chunk_sec: int = 25) -> dict[str, Any]:
    """Transcribe via Sarvam AI, chunking WAVs > 25s to respect Sarvam's 30s sync limit."""
    with wave.open(str(audio_path), "rb") as wf:
        rate = wf.getframerate()
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        total_frames = wf.getnframes()
        frames_per_chunk = rate * chunk_sec

        if total_frames <= frames_per_chunk:
            dur = round(total_frames / max(1, rate), 2)
            pcm_all = wf.readframes(total_frames)
            text, words = _call_sarvam_single(
                audio_path,
                api_key,
                model,
                offset_sec=0.0,
                chunk_duration_sec=dur,
                pcm_bytes=pcm_all if n_channels == 1 and sampwidth == 2 else None,
                sample_rate=rate,
            )
            return {"provider": "sarvam", "model": model, "text": text, "words": words}

        texts: list[str] = []
        all_words: list[dict[str, Any]] = []
        chunk_idx = 0
        while True:
            raw_frames = wf.readframes(frames_per_chunk)
            if not raw_frames:
                break
            chunk_path = audio_path.parent / f"sarvam_chunk_{chunk_idx}.wav"
            with wave.open(str(chunk_path), "wb") as out_wf:
                out_wf.setnchannels(n_channels)
                out_wf.setsampwidth(sampwidth)
                out_wf.setframerate(rate)
                out_wf.writeframes(raw_frames)
            actual_dur = round((len(raw_frames) / max(1, n_channels * sampwidth)) / max(1, rate), 2)
            t, w = _call_sarvam_single(
                chunk_path,
                api_key,
                model,
                offset_sec=chunk_idx * float(chunk_sec),
                chunk_duration_sec=actual_dur,
                pcm_bytes=raw_frames if n_channels == 1 and sampwidth == 2 else None,
                sample_rate=rate,
            )
            if t.strip():
                texts.append(t.strip())
            all_words.extend(w)
            chunk_idx += 1

    return {
        "provider": "sarvam",
        "model": model,
        "text": " ".join(texts),
        "words": all_words,
    }


def run_transcribe(job_id: str, audio_key: str) -> dict[str, Any]:
    """Transcribe audio with SHA-256 S3 cache; never re-transcribe identical audio."""
    settings = get_settings()
    s3 = get_s3_client()
    work_dir = Path("/tmp") / f"stt_{job_id}"
    work_dir.mkdir(parents=True, exist_ok=True)
    audio_path = work_dir / "audio.wav"

    try:
        s3.download_file(settings.media_bucket, audio_key, str(audio_path))
        digest = sha256_file(audio_path)
        transcript_key = f"transcripts/{digest}.json"

        try:
            obj = s3.get_object(Bucket=settings.media_bucket, Key=transcript_key)
            cached = json.loads(obj["Body"].read().decode("utf-8"))
            return {"transcript_key": transcript_key, "cached": True, "transcript": cached}
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") not in ("NoSuchKey", "404"):
                raise

        use_sarvam_primary = settings.model_stt_primary.startswith("saaras")
        if use_sarvam_primary:
            try:
                transcript = _call_sarvam_stt(
                    audio_path, settings.sarvam_api_key, settings.model_stt_primary
                )
            except Exception:
                transcript = _call_groq_whisper(
                    audio_path, settings.groq_api_key, settings.model_stt_fallback
                )
        else:
            try:
                transcript = _call_groq_whisper(
                    audio_path, settings.groq_api_key, settings.model_stt_primary
                )
            except Exception:
                transcript = _call_sarvam_stt(
                    audio_path, settings.sarvam_api_key, settings.model_stt_fallback
                )

        s3.put_object(
            Bucket=settings.media_bucket,
            Key=transcript_key,
            Body=json.dumps(transcript).encode("utf-8"),
            ContentType="application/json",
        )
        return {"transcript_key": transcript_key, "cached": False, "transcript": transcript}
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    return run_transcribe(job_id=event["job_id"], audio_key=event["audio_key"])
