import { getAccessToken } from "./supabase";
import type { ClipJobStatus, PanCheckResponse, RecipeDetail } from "./types";

const URLS = {
  recipes: (process.env.NEXT_PUBLIC_API_RECIPES_URL ?? "").replace(/\/$/, ""),
  upload: (process.env.NEXT_PUBLIC_API_UPLOAD_URL ?? "").replace(/\/$/, ""),
  status: (process.env.NEXT_PUBLIC_API_STATUS_URL ?? "").replace(/\/$/, ""),
  override: (process.env.NEXT_PUBLIC_API_OVERRIDE_URL ?? "").replace(/\/$/, ""),
  checkPan: (process.env.NEXT_PUBLIC_API_CHECK_PAN_URL ?? "").replace(/\/$/, ""),
};

async function authFetch<T>(url: string, init: RequestInit = {}): Promise<T> {
  const token = await getAccessToken();
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const resp = await fetch(url, { ...init, headers });
  const data = await resp.json();
  if (!resp.ok) {
    const msg = data?.error?.message || `Request failed (${resp.status})`;
    throw new Error(msg);
  }
  return data as T;
}

export async function createRecipe(title: string, language = "hinglish") {
  return authFetch<{ recipe_id: string; status: string; created_at: string }>(
    `${URLS.recipes}/recipes`,
    { method: "POST", body: JSON.stringify({ title, language }) }
  );
}

export async function requestUploadUrl(
  recipeId: string,
  payload: {
    clip_index: number;
    content_type: string;
    file_size_bytes: number;
    duration_sec: number;
    consent_accepted: boolean;
  }
) {
  return authFetch<{ job_id: string; upload_url: string; video_key: string; expires_in_sec: number }>(
    `${URLS.upload}/recipes/${encodeURIComponent(recipeId)}/upload-url`,
    { method: "POST", body: JSON.stringify(payload) }
  );
}

export async function uploadClipDirectToS3(uploadUrl: string, file: File): Promise<void> {
  const resp = await fetch(uploadUrl, {
    method: "PUT",
    headers: { "Content-Type": file.type || "video/mp4" },
    body: file,
  });
  if (!resp.ok) {
    throw new Error(`Direct S3 upload failed (${resp.status})`);
  }
}

export async function getJobStatus(jobId: string) {
  return authFetch<ClipJobStatus>(`${URLS.status}/status?job_id=${encodeURIComponent(jobId)}`);
}

export async function finalizeRecipe(recipeId: string) {
  return authFetch<{ recipe_id: string; status: string; total_steps: number }>(
    `${URLS.recipes}/recipes/${encodeURIComponent(recipeId)}/finalize`,
    { method: "POST" }
  );
}

export async function getRecipe(recipeId: string) {
  return authFetch<RecipeDetail>(`${URLS.recipes}/recipe?recipe_id=${encodeURIComponent(recipeId)}`);
}

export async function saveStepOverride(payload: {
  recipe_id: string;
  step_number: number;
  custom_action?: string;
  custom_note?: string;
}) {
  return authFetch<{ updated: boolean; step_number: number }>(`${URLS.override}/override`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function checkPan(payload: {
  recipe_id: string;
  step_number: number;
  image_base64: string;
}) {
  return authFetch<PanCheckResponse>(`${URLS.checkPan}/check-pan`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}
