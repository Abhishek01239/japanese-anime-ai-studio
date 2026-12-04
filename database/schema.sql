-- Japanese Anime AI Studio - Supabase schema
-- Run in the Supabase SQL editor (or psql) once per project.
-- Large binaries live in Storage buckets; tables hold metadata only.

create extension if not exists pgcrypto;

create table if not exists episodes (
  id uuid primary key default gen_random_uuid(),
  episode_key text unique not null,
  title text,
  genre text,
  status text not null default 'in_progress',
  story jsonb,
  config jsonb,
  final_video_uri text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists series (
  series_id text primary key,
  title text,
  genre text,
  planned_episodes int not null check (planned_episodes between 10 and 12),
  status text not null default 'active',
  state jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

alter table episodes add column if not exists series_id text;
alter table episodes add column if not exists episode_number int;
alter table episodes add column if not exists planned_episodes int;

create table if not exists characters (
  id uuid primary key default gen_random_uuid(),
  slug text unique not null,
  name text not null,
  identity_hash text not null,
  profile jsonb not null,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists character_versions (
  id uuid primary key default gen_random_uuid(),
  character_id uuid not null references characters(id) on delete cascade,
  version int not null,
  profile jsonb not null,
  created_at timestamptz not null default now(),
  unique (character_id, version)
);

create table if not exists character_outfits (
  id uuid primary key default gen_random_uuid(),
  character_id uuid not null references characters(id) on delete cascade,
  slug text not null,
  name text not null,
  palette jsonb,
  created_at timestamptz not null default now(),
  unique (character_id, slug)
);

create table if not exists scenes (
  id uuid primary key default gen_random_uuid(),
  episode_id uuid not null references episodes(id) on delete cascade,
  scene_number int not null,
  location text,
  description text,
  status text not null default 'pending',
  scene_data jsonb,
  video_uri text,
  unique (episode_id, scene_number)
);

create table if not exists storyboards (
  id uuid primary key default gen_random_uuid(),
  episode_id uuid not null references episodes(id) on delete cascade,
  scene_number int not null,
  shots jsonb not null,
  unique (episode_id, scene_number)
);

create table if not exists generated_assets (
  id uuid primary key default gen_random_uuid(),
  episode_id uuid references episodes(id) on delete set null,
  bucket text not null,
  path text not null,
  uri text,
  sha256 text,
  size_bytes bigint,
  source text,
  metadata jsonb,
  created_at timestamptz not null default now(),
  unique (bucket, path)
);

create table if not exists audio_assets (
  id uuid primary key default gen_random_uuid(),
  episode_id uuid references episodes(id) on delete cascade,
  scene_number int,
  kind text not null,           -- dialogue | music | sfx | mix
  uri text,
  duration_seconds numeric,
  metadata jsonb
);

create table if not exists animation_jobs (
  id uuid primary key default gen_random_uuid(),
  episode_id uuid references episodes(id) on delete cascade,
  scene_number int,
  backend text,                 -- cpu | blender | opentoonz
  status text not null default 'pending',
  frames_completed int not null default 0,
  frames_total int not null default 0,
  retries int not null default 0,
  updated_at timestamptz not null default now()
);

create table if not exists render_jobs (
  id uuid primary key default gen_random_uuid(),
  episode_id uuid references episodes(id) on delete cascade,
  status text not null default 'pending',
  output_uri text,
  retries int not null default 0,
  updated_at timestamptz not null default now()
);

create table if not exists production_checkpoints (
  id uuid primary key default gen_random_uuid(),
  episode_key text unique not null,
  stage text,
  status text not null default 'in_progress',
  checkpoint jsonb not null,
  dispatch_count int not null default 0,
  updated_at timestamptz not null default now()
);

create table if not exists workflow_runs (
  id uuid primary key default gen_random_uuid(),
  episode_key text,
  github_run_id text,
  status text,
  started_at timestamptz not null default now(),
  finished_at timestamptz
);

create index if not exists idx_scenes_episode on scenes(episode_id);
create index if not exists idx_assets_episode on generated_assets(episode_id);
create index if not exists idx_checkpoints_status on production_checkpoints(status);
create index if not exists idx_episodes_status on episodes(status);

-- Storage buckets (private; access via service role from CI only)
insert into storage.buckets (id, name, public) values
  ('characters','characters',false),
  ('backgrounds','backgrounds',false),
  ('scenes','scenes',false),
  ('audio','audio',false),
  ('animation','animation',false),
  ('final_videos','final_videos',false),
  ('series','series',false)
on conflict (id) do nothing;

-- Row Level Security: enabled with no public policies.
-- Only the service-role key (used server-side in GitHub Actions) can access.
alter table episodes enable row level security;
alter table series enable row level security;
alter table characters enable row level security;
alter table character_versions enable row level security;
alter table character_outfits enable row level security;
alter table scenes enable row level security;
alter table storyboards enable row level security;
alter table generated_assets enable row level security;
alter table audio_assets enable row level security;
alter table animation_jobs enable row level security;
alter table render_jobs enable row level security;
alter table production_checkpoints enable row level security;
alter table workflow_runs enable row level security;
