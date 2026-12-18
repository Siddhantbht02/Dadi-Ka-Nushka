"""Unit tests for Supabase JWT auth, upload-url validation, and Check with Dadi."""

import base64
from io import BytesIO
import json
from unittest.mock import MagicMock
import jwt
from PIL import Image
import pytest

from functions.api_check_pan import app as check_pan_app
from functions.api_upload_url import app as upload_app
from shared.config import get_settings
from shared.http import ApiError, verify_supabase_jwt
from shared.schemas import SAFETY_NOTE


def _make_token(sub: str = "user-123", secret: str = "test-secret-key-at-least-32-bytes!!") -> str:
    return jwt.encode({"sub": sub, "aud": "authenticated"}, secret, algorithm="HS256")


def test_verify_supabase_jwt(monkeypatch):
    secret = "test-secret-key-at-least-32-bytes!!"
    monkeypatch.setenv("SUPABASE_JWT_SECRET", secret)
    get_settings.cache_clear()

    token = _make_token("user-abc", secret)
    assert verify_supabase_jwt({"headers": {"Authorization": f"Bearer {token}"}}) == "user-abc"

    with pytest.raises(ApiError) as exc:
        verify_supabase_jwt({"headers": {}})
    assert exc.value.code == "UNAUTHORIZED"


def test_upload_url_enforces_consent_and_size(monkeypatch):
    secret = "test-secret-key-at-least-32-bytes!!"
    monkeypatch.setenv("SUPABASE_JWT_SECRET", secret)
    monkeypatch.setenv("MEDIA_BUCKET", "test-bucket")
    get_settings.cache_clear()
    token = _make_token("user-1", secret)

    resp = upload_app.lambda_handler(
        {
            "headers": {"Authorization": f"Bearer {token}"},
            "requestContext": {"http": {"path": "/recipes/r1/upload-url"}},
            "body": json.dumps({
                "clip_index": 1,
                "content_type": "video/mp4",
                "file_size_bytes": 1000,
                "duration_sec": 30,
                "consent_accepted": False,
            }),
        },
        None,
    )
    assert resp["statusCode"] == 400
    assert json.loads(resp["body"])["error"]["code"] == "CONSENT_REQUIRED"

    resp_big = upload_app.lambda_handler(
        {
            "headers": {"Authorization": f"Bearer {token}"},
            "requestContext": {"http": {"path": "/recipes/r1/upload-url"}},
            "body": json.dumps({
                "clip_index": 1,
                "content_type": "video/mp4",
                "file_size_bytes": 209_715_201,
                "duration_sec": 30,
                "consent_accepted": True,
            }),
        },
        None,
    )
    assert resp_big["statusCode"] == 400
    assert json.loads(resp_big["body"])["error"]["code"] == "FILE_TOO_LARGE"


def test_resize_pan_image_and_check_pan(monkeypatch):
    secret = "test-secret-key-at-least-32-bytes!!"
    monkeypatch.setenv("SUPABASE_JWT_SECRET", secret)
    monkeypatch.setenv("MEDIA_BUCKET", "test-bucket")
    get_settings.cache_clear()
    token = _make_token("user-1", secret)

    buf = BytesIO()
    Image.new("RGB", (2048, 1536), color=(200, 100, 50)).save(buf, format="JPEG")
    resized = check_pan_app.resize_pan_image(buf.getvalue(), max_dim=1024)
    with Image.open(BytesIO(resized)) as out_img:
        assert max(out_img.size) <= 1024

    fake_db = MagicMock()
    fake_db.get_recipe.return_value = {
        "id": "r1",
        "steps": [{
            "step_number": 1,
            "translated_action": "Saute carrots until glossy.",
            "reference_frame_key": "frames/r1/clip1_step1_target.jpg",
        }],
    }
    monkeypatch.setattr(check_pan_app, "SupabaseDB", lambda: fake_db)

    fake_s3 = MagicMock()
    fake_s3.get_object.return_value = {"Body": BytesIO(resized)}
    monkeypatch.setattr(check_pan_app, "get_s3_client", lambda: fake_s3)
    monkeypatch.setattr(
        check_pan_app,
        "_call_check_pan_vlm",
        lambda **kw: json.dumps({
            "verdict": "not_ready",
            "advisory": True,
            "reason": "Visible moisture remains.",
            "next_action": "Saute 3 more minutes.",
            "safety_note": SAFETY_NOTE,
        }),
    )

    resp = check_pan_app.lambda_handler(
        {
            "headers": {"Authorization": f"Bearer {token}"},
            "body": json.dumps({
                "recipe_id": "r1",
                "step_number": 1,
                "image_base64": base64.b64encode(resized).decode("ascii"),
            }),
        },
        None,
    )
    assert resp["statusCode"] == 200
    body = json.loads(resp["body"])
    assert body["verdict"] == "not_ready"
    assert body["advisory"] is True
    assert body["safety_note"] == SAFETY_NOTE
    fake_s3.put_object.assert_called_once()
