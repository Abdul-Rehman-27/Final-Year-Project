from __future__ import annotations

import asyncio

FORMATS = {
    "problem_based": "Problem-based list. One entry per problem: 'Diagnosis - Treatment - Status'. Start with the doctor-recorded current diagnoses, then add other problems clearly documented in the records. Finish with a one-line 'Other relevant history' entry.",
    "timeline": "Chronological timeline, oldest first. One line per dated event: 'YYYY-MM-DD - what happened'. Put undated facts at the end under 'Undated'.",
    "narrative": "Short narrative: one paragraph of at most 120 words that a busy doctor can read in 20 seconds. Mention the current diagnoses first.",
    "sections": "Bullet points under these headings: Current diagnoses, Past medical history, Medications, Allergies, Recent results, Recent visits. Use '- ' bullets and write 'Not documented' under an empty heading.",
}
MAX_SOURCE_CHARS = 24000
SYSTEM = ("You write a medical history summary for a doctor from the patient's records and the diagnoses the doctor has recorded. "
          "Use only facts present in them; never infer or add a diagnosis; say 'Not documented' for anything missing. "
          "Doctor-recorded diagnoses are the current diagnoses. Plain text only: no markdown symbols except '- ' bullets. English.")


async def _default_llm(messages, llm_options):
    from app.llm import chat
    return await chat(messages, max_tokens=1500, **(llm_options or {}))


async def summarize_history(records: dict, diagnoses: list[dict], fmt: str, llm=None, llm_options: dict | None = None, timeout: float = 120) -> dict:
    """One summary of the patient's whole history in the chosen format. Nothing is stored here."""
    if fmt not in FORMATS: raise ValueError(f"format must be one of {tuple(FORMATS)}")
    from app.summarizer.markdown import records_to_markdown
    source, _sources, _warnings = records_to_markdown(records)
    truncated = len(source) > MAX_SOURCE_CHARS
    dx = "\n".join(f"- {d['name']} (status: {d.get('status') or 'active'}" + (f", since {d['noted_on']}" if d.get("noted_on") else "") + (f", note: {d['note']}" if d.get("note") else "") + ")" for d in diagnoses) or "None recorded by the doctor."
    user = f"Format: {FORMATS[fmt]}\n\nDoctor-recorded diagnoses:\n{dx}\n\nPatient records:\n{source[:MAX_SOURCE_CHARS]}"
    if not source.strip() and not diagnoses: raise ValueError("no records or diagnoses to summarize")
    reply = await asyncio.wait_for((llm or _default_llm)([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}], llm_options), timeout)
    text = reply if isinstance(reply, str) else (reply.get("text") or reply.get("content") or "")
    if not text.strip(): raise ValueError("empty summary")
    return {"format": fmt, "text": text.strip(), "truncated": truncated}
