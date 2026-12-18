-- Dadi Ka Nuskha (v1.2) — Supabase Postgres Schema (replaces DynamoDB)
-- Run this in Supabase Dashboard -> SQL Editor

create table if not exists public.recipes (
  id text primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  title text not null,
  language text not null default 'hinglish',
  status text not null default 'draft' check (status in ('draft', 'finalizing', 'ready')),
  clip_count integer not null default 0,
  steps jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create index if not exists idx_recipes_user_id on public.recipes(user_id);

create table if not exists public.clip_jobs (
  job_id text primary key,
  recipe_id text not null references public.recipes(id) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  clip_index integer not null,
  status text not null default 'uploaded'
    check (status in ('uploaded', 'transcribing', 'analyzing', 'clip_ready', 'needs_review', 'failed')),
  raw_video_key text,
  working_video_key text,
  transcript_key text,
  storyboard_key text,
  error text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (recipe_id, clip_index)
);

create index if not exists idx_clip_jobs_recipe_clip on public.clip_jobs(recipe_id, clip_index);

-- Row-Level Security (strict tenant isolation via auth.uid())
alter table public.recipes enable row level security;
alter table public.clip_jobs enable row level security;

create policy "Users manage own recipes"
  on public.recipes for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);

create policy "Users manage own clip jobs"
  on public.clip_jobs for all
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);
