# Phase 8C Voice — Implementation Plan

> Spec: `docs/superpowers/specs/2026-09-25-phase8c-voice-design.md`

**Goal:** Generate per-beat ElevenLabs audio for approved scripts; Approve Voice gate.

**Architecture:** `generate_voice` job; local MP3 storage; voice_runs + audio_assets tables.

**Tech Stack:** FastAPI, ElevenLabs TTS API, local filesystem

## Tasks

- [ ] Config + ElevenLabs client + models/migration 021
- [ ] Voice pipeline + worker
- [ ] API + audio stream
- [ ] Frontend 8C UI
- [ ] Tests + verify
