"""S3 and CloudFront helpers."""

import hashlib
from pathlib import Path
import boto3

from shared.config import get_settings


def get_s3_client():
    return boto3.client("s3")


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def cloudfront_url(s3_key: str) -> str:
    """Resolve an S3 object key to its CloudFront URL (or s3:// fallback if unset)."""
    settings = get_settings()
    if settings.cloudfront_domain:
        return f"https://{settings.cloudfront_domain}/{s3_key.lstrip('/')}"
    return f"s3://{settings.media_bucket}/{s3_key.lstrip('/')}"
