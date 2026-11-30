from __future__ import annotations

import asyncio
import hashlib
import json
import time
from pydantic import ConfigDict, create_model

from app.core import settings
from app.llm import chat
from app.summarizer.markdown import records_to_markdown

MISSING = "Not documented in the provided records"
SUMMARY_FIELDS = ["patient_overview", "chief_complaint", "medical_history", "surgical_history", "medications", "allergies", "family_history", "social_history", "vitals_and_results", "assessment_and_plan"]
SummaryFields = create_model("SummaryFields", __config__=ConfigDict(extra="forbid"), **{key: (str, ...) for key in SUMMARY_FIELDS})
INSTRUCTION = "Summarize only facts stated in the source. Never infer missing facts. Return only JSON with exactly these fields: " + ", ".join(SUMMARY_FIELDS) + ". Use '" + MISSING + "' for absent facts."


# Longest any single model call in the summary path may run. Each call is also capped by the time left before the deadline.
CALL_LIMIT_SECONDS = 120
# If less than this is left, stop with the timeout error instead of starting another call that cannot finish.
MIN_USEFUL_SECONDS = 10


class SummaryTimeout(Exception):
    """The summary hit SUMMARIZER_DEADLINE_SECONDS (or no useful time was left). The API maps this to 504."""


async def _call(messages, deadline_at, llm_options=None):
    """One bounded model call: never longer than CALL_LIMIT_SECONDS and never past the overall deadline. Calls are never made without a timeout."""
    left = deadline_at - time.monotonic()
    if left < MIN_USEFUL_SECONDS: raise SummaryTimeout("not enough time left for another model call")
    try:
        return await asyncio.wait_for(chat(messages, max_tokens=1500, json_mode=True, **(llm_options or {})), timeout=min(CALL_LIMIT_SECONDS, left))
    except asyncio.TimeoutError as exc:
        raise SummaryTimeout("model call timed out") from exc


def validate_fields(raw):
    if isinstance(raw, str): raw = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
    return SummaryFields.model_validate(raw).model_dump()


async def summarize_records(records: dict, deadline_seconds: float | None = None, llm_options: dict | None = None):
    limit = settings.SUMMARIZER_DEADLINE_SECONDS if deadline_seconds is None else deadline_seconds
    deadline_at = time.monotonic() + limit
    try:
        async with asyncio.timeout(limit):      # the whole chunk-and-merge work, so no model call outlives the portal's wait
            return await _summarize(records, deadline_at, llm_options)
    except TimeoutError as exc:
        raise SummaryTimeout("summary deadline reached") from exc


async def _summarize(records: dict, deadline_at: float, llm_options: dict | None = None):
    markdown, sources, warnings = records_to_markdown(records)
    if not markdown.strip(): raise ValueError("No readable patient records were found.")
    truncated = len(markdown) > settings.SUMMARIZER_MAX_CONTEXT_CHARS
    if truncated:
        # Keep section boundaries; each chunk is grounded independently before the final merge.
        chunks, current = [], ""
        for section in markdown.split("\n## "):
            candidate = current + "\n## " + section
            if len(candidate) > settings.SUMMARIZER_MAX_CONTEXT_CHARS and current: chunks.append(current); current = "## " + section
            else: current = candidate
        chunks.append(current)
        partials = []
        for chunk in chunks:
            result = await _call([{"role":"system","content":INSTRUCTION}, {"role":"user","content":chunk}], deadline_at, llm_options)
            partials.append(result["text"])
        source = "\n".join(partials)
    else: source = markdown
    result = await _call([{"role":"system","content":INSTRUCTION}, {"role":"user","content":source}], deadline_at, llm_options)
    try: fields = validate_fields(result["text"])
    except Exception:
        repair = await _call([{"role":"system","content":INSTRUCTION + " Repair invalid JSON."}, {"role":"user","content":result.get("text", "")}], deadline_at, llm_options)
        fields = validate_fields(repair["text"]); result = repair
    return {"fields": fields, "markdown": markdown, "sources": sources, "warnings": warnings, "truncated": truncated, "provider": result.get("provider"), "model": result.get("model"), "usage": result.get("usage", {}), "generated_at": int(time.time())}


def markdown_hash(markdown): return hashlib.sha256(markdown.encode()).hexdigest()
