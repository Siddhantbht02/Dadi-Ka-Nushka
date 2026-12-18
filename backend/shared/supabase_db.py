"""Lightweight Supabase PostgREST client using httpx (Lambda-zip friendly)."""

from typing import Any, Optional
import httpx

from shared.config import get_settings


class SupabaseDB:
    """Thin wrapper over Supabase PostgREST using the service role key."""

    def __init__(self) -> None:
        settings = get_settings()
        self.base_url = f"{settings.supabase_url}/rest/v1"
        self.headers = {
            "apikey": settings.supabase_service_role_key,
            "Authorization": f"Bearer {settings.supabase_service_role_key}",
            "Content-Type": "application/json",
            "Prefer": "return=representation",
        }

    def _request(
        self,
        method: str,
        path: str,
        params: Optional[dict[str, str]] = None,
        json_body: Any = None,
    ) -> Any:
        with httpx.Client(timeout=15.0) as client:
            resp = client.request(
                method,
                f"{self.base_url}/{path.lstrip('/')}",
                headers=self.headers,
                params=params,
                json=json_body,
            )
            resp.raise_for_status()
            return resp.json() if resp.text else None

    # -- Recipes --

    def create_recipe(self, row: dict[str, Any]) -> dict[str, Any]:
        rows = self._request("POST", "recipes", json_body=row)
        return rows[0]

    def get_recipe(self, recipe_id: str, user_id: Optional[str] = None) -> Optional[dict[str, Any]]:
        params = {"id": f"eq.{recipe_id}", "select": "*"}
        if user_id:
            params["user_id"] = f"eq.{user_id}"
        rows = self._request("GET", "recipes", params=params)
        return rows[0] if rows else None

    def update_recipe(self, recipe_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        rows = self._request(
            "PATCH",
            "recipes",
            params={"id": f"eq.{recipe_id}"},
            json_body=patch,
        )
        return rows[0]

    # -- Clip Jobs --

    def create_clip_job(self, row: dict[str, Any]) -> dict[str, Any]:
        rows = self._request("POST", "clip_jobs", json_body=row)
        return rows[0]

    def get_clip_job(self, job_id: str, user_id: Optional[str] = None) -> Optional[dict[str, Any]]:
        params = {"job_id": f"eq.{job_id}", "select": "*"}
        if user_id:
            params["user_id"] = f"eq.{user_id}"
        rows = self._request("GET", "clip_jobs", params=params)
        return rows[0] if rows else None

    def get_clip_job_by_raw_key(self, raw_video_key: str) -> Optional[dict[str, Any]]:
        rows = self._request(
            "GET",
            "clip_jobs",
            params={"raw_video_key": f"eq.{raw_video_key}", "select": "*"},
        )
        return rows[0] if rows else None

    def list_clip_jobs_for_recipe(self, recipe_id: str) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "clip_jobs",
            params={
                "recipe_id": f"eq.{recipe_id}",
                "order": "clip_index.asc",
                "select": "*",
            },
        )

    def update_clip_job(self, job_id: str, patch: dict[str, Any]) -> dict[str, Any]:
        rows = self._request(
            "PATCH",
            "clip_jobs",
            params={"job_id": f"eq.{job_id}"},
            json_body=patch,
        )
        return rows[0]
