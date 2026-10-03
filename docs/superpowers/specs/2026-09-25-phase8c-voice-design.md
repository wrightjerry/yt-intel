# Phase 8C — Voice (Audio Only)

Date: 2026-09-25  
Status: **approved** — implement 8C audio-only  
Parent: 8A + 8B complete  
TTS: **ElevenLabs** `eleven_multilingual_v2` + one platform `voice_id`  
Scope: Per-beat narration audio + timeline. **No** images, Remotion, FFmpeg, or upload.

## Goal

```text
script_approved + active script revision
        ↓
Generate Voice (job: generate_voice)
        ↓
Per-beat MP3 on local disk + production_audio_assets
        ↓
Timeline / playback in UI
        ↓
Approve Voice → voice_approved → unlocks 8D later
```

## Locked decisions

| Decision | Choice |
|---|---|
| Slice | Audio only |
| Provider | ElevenLabs only |
| Model | `eleven_multilingual_v2` |
| Voice | One global `ELEVENLABS_VOICE_ID` |
| Storage | Local disk under backend `storage/production/` |
| Architecture | Voice run + per-beat audio rows |
| Gate | Human Approve Voice |
| Text | OpenAI gpt-4.1 stays for 8A/8B only |

## Data model

### `production_projects` additions
- `voice_status`: pending | generating | ready | approved | failed
- `active_voice_run_id` (nullable)

### Status
- `voicing` | `voice_ready` | `voice_approved`
- `current_stage` → `8c` when generating

### `production_voice_runs`
- workspace_id, project_id, script_revision_id
- status: draft | approved | superseded
- voice_id, model, prompt/settings json
- timeline_json (ordered beats with start_ms, duration_ms, asset_id)
- total_duration_ms, error

### `production_audio_assets`
- workspace_id, project_id, voice_run_id, beat_id
- file_path (relative), content_type, byte_size
- duration_ms, elevenlabs_request_id
- sort_order

## API

```text
POST /api/production/projects/{id}/voice
GET  /api/production/projects/{id}/voice
POST /api/production/projects/{id}/voice/approve
GET  /api/production/projects/{id}/voice/audio/{asset_id}   # stream mp3
```

## UI

Unlock 8C when `script_approved`. Tabs: Voice (playlist + per-beat players). Buttons: Generate Voice, Approve Voice.

## Credentials

- `ELEVENLABS_API_KEY`
- `ELEVENLABS_VOICE_ID` (required, one platform voice)
- `ELEVENLABS_MODEL` default `eleven_multilingual_v2`

## Acceptance

1. Generate Voice only from script_approved + active revision  
2. One asset per beat; timeline covers full narration  
3. Workspace isolation on runs/assets  
4. Audio stream endpoint works for owner workspace  
5. Approve Voice pins run + voice_approved  
6. Missing API key / voice_id → clear 400  
7. No Remotion/image/upload code  

## Non-goals

Image gen, Remotion, FFmpeg, captions burn-in, multi-voice, S3/R2, YouTube upload.
