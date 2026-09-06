# AI analysis

**Not implemented in Phase 1.** No LLM calls are made. No AI columns exist on Phase 1 tables.

Contract for later phases:

- Central `app/services/ai/` gateway. Call sites never import the OpenAI SDK.
- Prompts live in `backend/ai/prompts/` with explicit versions (`comment_classifier_v1.txt`, …).
- Every AI row stores `model`, `prompt_version`, `source_hash`, `confidence`, `generated_at`.
- Outputs are `ai_classification` or `ai_hypothesis`, never mixed into source fact columns.
- Dedup via `hash(payload + prompt_version + model)` before calling.
- `ai_usage` ledger: tokens in/out, estimated cost, job id.

Phase 1 UI copy must not look like AI (“framework”, “hook type”) unless the field is absent and labeled “not yet analyzed”.
