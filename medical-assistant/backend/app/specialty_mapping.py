"""Phase 6: which department a patient is pointed to for a symptom. Decided by the SERVER from the canonical symptoms phase 1 found, not by the model.

- The table uses the department names the CityHospital portal really has (Cardiology, Neurology, Dermatology, Gastroenterology, Pulmonology, Orthopedics,
  General Medicine, ENT, Urology, Ophthalmology, Gynecology, Endocrinology, Psychiatry, Pediatrics, Nephrology). A specialty the hospital has no doctor for
  is skipped and the next one is tried; the doctors always come from the live hospital data through the `find_doctors` tool, never from this table.
- It routes, it does not diagnose: the card says nothing about a disease because of it.
- A child / baby goes to Pediatrics first, a pregnant patient to Gynecology first (explicit flags only, from query_understanding).
- A symptom with no row (free text outside the list) goes to General Medicine. Toothache has no dentistry department here, so it gets no mapped doctors.
- The result replaces the model's doctor cards only when it finds at least one doctor; otherwise the model's cards (real doctors from its own tool call) stay.
"""
from __future__ import annotations

SYMPTOM_SPECIALTIES: dict[str, tuple[str, ...]] = {
    "headache": ("Neurology", "General Medicine"), "fever": ("General Medicine",), "cough": ("Pulmonology", "General Medicine"),
    "sore throat": ("ENT", "General Medicine"), "runny nose or cold": ("ENT", "General Medicine"), "stomach pain": ("Gastroenterology", "General Medicine"),
    "nausea or vomiting": ("Gastroenterology", "General Medicine"), "diarrhoea": ("Gastroenterology", "General Medicine"), "chest pain": ("Cardiology",),
    "shortness of breath": ("Pulmonology", "General Medicine"), "dizziness": ("Neurology", "General Medicine"), "weakness or tiredness": ("General Medicine",),
    "back pain": ("Orthopedics", "General Medicine"), "joint pain": ("Orthopedics", "General Medicine"), "body ache": ("General Medicine",),
    "ear pain": ("ENT", "General Medicine"), "eye problem": ("Ophthalmology",), "toothache": ("Dentistry",), "rash or itching": ("Dermatology", "General Medicine"),
    "thirst or frequent urination": ("Endocrinology", "General Medicine"), "burning urine": ("Urology", "General Medicine"), "loss of appetite": ("General Medicine",),
    "constipation": ("Gastroenterology", "General Medicine"), "swelling": ("General Medicine",), "acidity": ("Gastroenterology", "General Medicine"),
}
CONTEXT_FIRST = {"child": "Pediatrics", "baby": "Pediatrics", "pregnant": "Gynecology"}
FALLBACK = ("General Medicine",)
MAX_SPECIALTIES = 3


def specialties_for(symptoms: list[str], context: list[str] | None = None) -> list[str]:
    """Ordered, de-duplicated department names to try (at most MAX_SPECIALTIES). [] when there is nothing to route (no symptoms)."""
    if not symptoms:
        return []
    ordered = [CONTEXT_FIRST[flag] for flag in (context or []) if flag in CONTEXT_FIRST]
    for symptom in symptoms:
        ordered.extend(SYMPTOM_SPECIALTIES.get(symptom, FALLBACK))
    return list(dict.fromkeys(ordered))[:MAX_SPECIALTIES]


async def mapped_cards(find_doctors, context, specialties: list[str], limit: int = 6) -> list[dict]:
    """Doctor cards from the first specialty that has doctors (the live `find_doctors` tool run). [] when none has."""
    for specialty in specialties:
        try:
            found = await find_doctors.run(context, specialty=specialty)
        except Exception:
            continue
        cards = found.get("doctors") if isinstance(found, dict) else None
        if cards:
            return cards[:limit]
    return []


async def mapped_cards_with_specialty(find_doctors, context, specialties: list[str], limit: int = 6) -> tuple[list[dict], str | None]:
    """Like mapped_cards, plus the department the cards came from (None when no department had doctors)."""
    for specialty in specialties:
        try:
            found = await find_doctors.run(context, specialty=specialty)
        except Exception:
            continue
        cards = found.get("doctors") if isinstance(found, dict) else None
        if cards:
            return cards[:limit], specialty
    return [], None
