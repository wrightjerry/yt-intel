# Phase 8B — Script + Packaging

Date: 2026-09-24  
Status: **approved** (design walkthrough + implement)  
Parent: Phase 8A complete  
LLM: OpenAI **gpt-4.1**  
Scope: Narration beats + title options + thumbnail concepts. **No** TTS, Remotion, image gen, or upload.

## Goal

Turn an `approved_for_script` production project into an editable, claim-grounded script package:

```text
approved_for_script
        ↓
Generate Script (job: generate_script)
        ↓
ProductionScriptRevision (beats + titles + thumbs)
        ↓
Human edit / select title+thumb
        ↓
Approve Script → script_approved → unlocks 8C later
```

## Locked decisions

| Decision | Choice |
|---|---|
| Deliverable | Script + titles + thumb concepts |
| Claim grounding | Facts from script_usable claims only; framing/transitions allowed without claim_ids |
| Gate to 8C | Human **Approve Script** |
| Structure | Beat-level lines with approx_seconds + claim_ids |
| Architecture | Versioned `ProductionScriptRevision` (Approach 2) |
| Model | gpt-4.1 via existing OpenAI client |

## Data model

### `production_projects` additions
- `active_script_revision_id` (nullable FK)
- `script_status`: pending | generating | ready | approved | failed

### Status values
- Project `status`: scripting | script_ready | script_approved (plus existing 8A statuses)
- `current_stage`: `8b` when scripting begins

### `production_script_revisions`
- workspace_id, project_id, revision_number
- status: draft | approved | superseded
- beats_json, title_options_json, thumbnail_concepts_json
- selected_title_index, selected_thumb_index
- word_count, approx_duration_seconds
- prompt_versions_json, model, error

### Beat shape
```json
{
  "id": "b1",
  "chapter_id": "c1",
  "chapter_title": "...",
  "narration": "...",
  "approx_seconds": 18,
  "claim_ids": ["..."],
  "beat_role": "hook|setup|evidence|turn|payoff|transition"
}
```

## API

```text
POST   /api/production/projects/{id}/script
GET    /api/production/projects/{id}/script
GET    /api/production/projects/{id}/script/revisions
PATCH  /api/production/projects/{id}/script
POST   /api/production/projects/{id}/script/approve
```

Job: `generate_script`, input_ref = project_id.

## UI

`/production/[id]`: unlock 8B after approved_for_script; Script / Titles / Thumbnails tabs; Generate Script + Approve Script; poll while generating.

## Acceptance

1. Generate from approved_for_script → revision with beats, ≥3 titles, ≥2 thumbs  
2. Fact beats cite only script_usable claim IDs on the project  
3. Workspace isolation  
4. PATCH edits + selects  
5. Approve Script pins revision + script_approved  
6. Missing OPENAI_API_KEY → 400  
7. No 8C–8E code

## Non-goals

ElevenLabs, image gen, Remotion/FFmpeg, captions, YouTube upload, description/tags, Celery.
