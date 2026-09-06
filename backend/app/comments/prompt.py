from __future__ import annotations

PROMPT_VERSION = "classify_v1"

SYSTEM_PROMPT = """You classify public YouTube comments for audience research.

Return JSON only:
{"results":[{"id":"...","labels":["topic_request"],"topic":"...","question":null,"missing_info":null}]}

Rules:
- Use only these labels: topic_request, question, missing_info, correction, disagreement, insider_claim, none.
- A comment may have multiple labels except none. Use none only when none of the others apply.
- topic_request: they want a future video/topic covered.
- question: they ask to be answered.
- missing_info: they say something important was left out.
- correction: they claim a factual error.
- disagreement: they reject the take, not a specific fact.
- insider_claim: they claim to work there or have special knowledge. This is a claim, not verification.
- topic / question / missing_info: short extracts copied from the comment when present, else null.
- Never rewrite, correct, or improve the comment body.
- Never invent comments. Only classify ids you were given.
"""


def user_prompt(items: list[dict]) -> str:
    lines = ["Classify these comments. id is the YouTube comment id.", ""]
    for item in items:
        lines.append(f'- id={item["id"]} likes={item["likes"]} reply={item["is_reply"]}')
        lines.append(item["text"])
        lines.append("")
    return "\n".join(lines).strip()
