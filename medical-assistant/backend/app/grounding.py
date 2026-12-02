"""Phase 5: evidence grounding for the medical card. Runs AFTER the model, on the validated reply, with the tool results of the same turn.

What it enforces (the model is told these rules too, but the server does not rely on that):
  1. Links never come from the model: any URL / link text in a text field is removed. The only links the patient sees are in `sources`, which are built
     from the MedlinePlus chunks the tool returned (`medical_knowledge.knowledge_sources`).
  2. No medicine doses, amounts or schedules in any item (a quantity + unit such as "500 mg", "2 tablets", "every 6 hours"): the item is dropped.
  3. When the knowledge tool was offered this turn:
     - no evidence (no match, tool not called, tool failed) -> NO possible causes and NO condition name, no sources, `evidence = "none"`. The card keeps what the
       patient said, the emergency level and the tips that pass rules 1, 2 and 4: no fabricated diagnosis, no citation.
     - evidence -> every number in an item must appear in the excerpts; for an ENGLISH reply every possible cause must be supported by the excerpts (its words
       appear in them), otherwise it is dropped. For an Urdu / Roman Urdu reply a cause cannot be checked against English text, so NO model-written cause is
       shown (owner decision, 2 Dec 2026: the card shows the MedlinePlus source title and link instead). `sources` is attached, `evidence = "medlineplus"`.
  4. Percentages: any item that contains a percent sign is dropped (plan: no disease probabilities).
When the tool was not offered (feature off) the reply only gets rules 1, 2 and 4, so behaviour is unchanged for existing setups.
"""
from __future__ import annotations

import re

from app import medical_knowledge

URL = re.compile(r"(?:https?://|www\.)\S+|\[[^\]]*\]\([^)]*\)", re.I)
DOSE = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:mg|mcg|µg|g|gm|ml|iu|units?|tablets?|tabs?|capsules?|drops?|puffs?|sachets?|spoons?|teaspoons?|tsp|tbsp)\b"
                  r"|\bevery\s+\d+\s*(?:hours?|hrs?|h)\b|\b\d+\s*(?:times|x)\s*(?:a|per)\s*day\b", re.I)
PERCENT = re.compile(r"\d\s*%|\bpercent\b|\bper cent\b", re.I)
NUMBER = re.compile(r"\d+(?:[.,]\d+)?")
FIELDS = ("condition", "possible_causes", "quick_tips", "symptoms")


def strip_links(text: str) -> str:
    return re.sub(r"\s{2,}", " ", URL.sub("", text)).strip()


def evidence_text(tool_calls) -> str:
    parts = []
    for call in tool_calls:
        if call.ok and call.name == "search_medical_knowledge" and isinstance(call.result, dict):
            for match in call.result.get("matches") or []:
                parts.extend(match.get("excerpts") or [])
    return "\n".join(parts).lower()


def _numbers_supported(item: str, evidence: str) -> bool:
    return all(n.replace(",", ".") in evidence.replace(",", ".") for n in NUMBER.findall(item))


def _cause_supported(name: str, evidence: str) -> bool:
    words = [w[:-1] if w.endswith("s") else w for w in re.findall(r"[a-z]{4,}", name.lower())]
    return bool(words) and sum(1 for w in words if w in evidence) / len(words) >= 0.6


def _clean_items(items, evidence: str | None, check) -> list[str]:
    out = []
    for item in items or []:
        text = strip_links(str(item))
        if not text or DOSE.search(text) or PERCENT.search(text):
            continue
        if evidence is not None and not _numbers_supported(text, evidence):
            continue
        if check is not None and not check(text):
            continue
        out.append(text)
    return out


def _clean_evidence(items, kept_causes: list[str]) -> list[dict]:
    """The "why" line of each cause that survived, with the same link / dose / percentage rules. Never a reason for a dropped cause."""
    out = []
    for item in items or []:
        if not isinstance(item, dict) or item.get("name") not in kept_causes:
            continue
        why = strip_links(str(item.get("why") or ""))
        if why and not DOSE.search(why) and not PERCENT.search(why):
            out.append({"name": item["name"], "why": why})
    return out


def ground(reply: dict, tool_calls, tool_offered: bool, language: str) -> dict:
    """The medical reply after the grounding rules. Other reply types are returned unchanged."""
    if reply.get("type") != "medical":
        return reply
    evidence = evidence_text(tool_calls) if tool_offered else None
    has_evidence = bool(evidence)
    result = dict(reply)
    # symptoms are the patient's own words: only links / doses / percentages are removed, never checked against the evidence
    result["symptoms"] = _clean_items(reply.get("symptoms"), None, None)
    result["quick_tips"] = _clean_items(reply.get("quick_tips"), evidence if has_evidence else None, None)
    condition = _clean_items([reply.get("condition")] if reply.get("condition") else [], evidence if has_evidence else None, None)
    causes = _clean_items(reply.get("possible_causes"), evidence if has_evidence else None,
                          (lambda name: _cause_supported(name, evidence)) if has_evidence and language == "english" else None)
    reason = strip_links(str((reply.get("emergency") or {}).get("reason") or ""))
    result["emergency"] = {**(reply.get("emergency") or {}), "reason": reason}
    if tool_offered and not has_evidence:
        result.update(condition="", possible_causes=[], cause_evidence=[], evidence="none", sources=[])
        return result
    if tool_offered and language != "english":
        causes, condition = [], []           # unverifiable against English evidence: the patient gets the source, not a model-written cause or condition name
    result.update(condition=condition[0] if condition else "", possible_causes=causes, cause_evidence=_clean_evidence(reply.get("cause_evidence"), causes))
    if tool_offered:
        result.update(evidence="medlineplus", sources=medical_knowledge.knowledge_sources(tool_calls))
    return result
