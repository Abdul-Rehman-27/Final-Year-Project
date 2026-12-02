"""Phase 5: the patient's own records in the chat (lab and radiology reports, prescriptions, allergies).

Everything the patient reads about a record is built HERE from the connector's rows, never from model text:
- a lab report is shown with its report number; the three lab rules decide what is shown (same rules as the doctor page);
- a prescription is shown with its prescription number, medicines exactly as stored;
- allergies come from the current (not deleted) rows; "no known allergies" is worded as a doctor's confirmation, never as "you have no
  allergies"; history and deletion reasons are never read (the connector does not select them).
The model only frames the answer. The server swaps in these texts (see `tools.assemble_reply`).

Urdu and Roman Urdu wording is a DRAFT and needs a native review (listed in BACKEND_HANDOFF.md).
"""
from __future__ import annotations

TEXT = {
    "english": {
        "lab_title": "Report {no}: {test} ({date})",
        "search_title": "Records that may match what you asked:",
        "search_none": "I could not find a report or prescription in your file that matches that. I can list your reports or your prescriptions if you like.",
        "lab_list_title": "Your ready reports:",
        "lab_book_title": "Your booked tests:", "lab_book_none": "You have no booked or pending lab tests.",
        "lab_book_awaiting": "awaiting scheduling by the lab", "lab_book_on": "{date} at {time}",
        "lab_list_none": "You have no ready lab or radiology reports yet.",
        "image_only": "The written result is not available here. The report image is available.",
        "nothing": "There is nothing to show for this report yet. Please check again later or ask the hospital.",
        "unknown_report": "I could not find that report among your ready reports.",
        "findings": "Findings", "impression": "Impression", "comments": "Comments", "result": "Results", "ref": "reference",
        "view_image": "View report image",
        "rx_title": "Prescription {no} — {doctor}, {date} ({status})",
        "rx_list_none": "No prescriptions are recorded in your file.",
        "rx_status": {"active": "active", "completed": "completed", "cancelled": "cancelled"},
        "rx_days": "{n} days", "rx_instructions": "Instructions",
        "al_rows": "Allergies recorded in your file:",
        "al_none": "No known allergies, recorded by {who} on {date}.",
        "al_unrecorded": "No allergies are recorded in your file yet. Please tell your doctor about any allergy you have.",
        "severity": {"mild": "mild", "moderate": "moderate", "severe": "severe"},
        "who_fallback": "your doctor",
    },
    "urdu": {
        "lab_title": "رپورٹ {no}: {test} ({date})",
        "search_title": "آپ کی بات سے ممکنہ طور پر ملتے جلتے ریکارڈ:",
        "search_none": "آپ کی فائل میں اس سے ملتی کوئی رپورٹ یا نسخہ نہیں ملا۔ اگر آپ چاہیں تو میں آپ کی رپورٹس یا نسخوں کی فہرست دکھا سکتا ہوں۔",
        "lab_list_title": "آپ کی تیار رپورٹس:",
        "lab_book_title": "آپ کے بک کیے گئے ٹیسٹ:", "lab_book_none": "آپ کا کوئی بک یا زیرِ التوا لیب ٹیسٹ نہیں ہے۔",
        "lab_book_awaiting": "لیب کی طرف سے وقت مقرر ہونا باقی ہے", "lab_book_on": "{date} کو {time} بجے",
        "lab_list_none": "آپ کی ابھی کوئی تیار لیب یا ریڈیالوجی رپورٹ نہیں ہے۔",
        "image_only": "تحریری نتیجہ یہاں دستیاب نہیں۔ رپورٹ کی تصویر دستیاب ہے۔",
        "nothing": "اس رپورٹ میں ابھی دکھانے کے لیے کچھ نہیں۔ براہِ کرم بعد میں دوبارہ دیکھیں یا ہسپتال سے پوچھیں۔",
        "unknown_report": "یہ رپورٹ آپ کی تیار رپورٹس میں نہیں ملی۔",
        "findings": "مشاہدات", "impression": "نتیجہ", "comments": "تبصرے", "result": "نتائج", "ref": "حوالہ",
        "view_image": "رپورٹ کی تصویر دیکھیں",
        "rx_title": "نسخہ {no} — {doctor}، {date} ({status})",
        "rx_list_none": "آپ کی فائل میں کوئی نسخہ درج نہیں۔",
        "rx_status": {"active": "جاری", "completed": "مکمل", "cancelled": "منسوخ"},
        "rx_days": "{n} دن", "rx_instructions": "ہدایات",
        "al_rows": "آپ کی فائل میں درج الرجیاں:",
        "al_none": "کوئی معلوم الرجی نہیں، {who} نے {date} کو درج کیا۔",
        "al_unrecorded": "آپ کی فائل میں ابھی کوئی الرجی درج نہیں۔ اگر آپ کو کوئی الرجی ہے تو براہِ کرم اپنے ڈاکٹر کو بتائیں۔",
        "severity": {"mild": "ہلکی", "moderate": "درمیانی", "severe": "شدید"},
        "who_fallback": "آپ کے ڈاکٹر",
    },
    "roman": {
        "lab_title": "Report {no}: {test} ({date})",
        "search_title": "Aap ki baat se mumkina taur par milte julte records:",
        "search_none": "Aap ki file mein is se milti koi report ya nuskha nahi mila. Agar aap chahein to main aap ki reports ya nuskhon ki list dikha sakta hoon.",
        "lab_list_title": "Aap ki tayyar reports:",
        "lab_book_title": "Aap ke book kiye gaye tests:", "lab_book_none": "Aap ka koi book ya pending lab test nahi hai.",
        "lab_book_awaiting": "lab ki taraf se waqt muqarrar hona baqi hai", "lab_book_on": "{date} ko {time} baje",
        "lab_list_none": "Aap ki abhi koi tayyar lab ya radiology report nahi hai.",
        "image_only": "Likha hua nateeja yahan available nahi. Report ki tasveer available hai.",
        "nothing": "Is report mein abhi dikhane ke liye kuch nahi. Barah-e-karam baad mein dobara dekhein ya hospital se poochein.",
        "unknown_report": "Yeh report aap ki tayyar reports mein nahi mili.",
        "findings": "Mushahidaat", "impression": "Nateeja", "comments": "Tabsare", "result": "Nataij", "ref": "hawala",
        "view_image": "Report ki tasveer dekhein",
        "rx_title": "Nuskha {no} — {doctor}, {date} ({status})",
        "rx_list_none": "Aap ki file mein koi nuskha darj nahi.",
        "rx_status": {"active": "jaari", "completed": "mukammal", "cancelled": "mansookh"},
        "rx_days": "{n} din", "rx_instructions": "Hidayaat",
        "al_rows": "Aap ki file mein darj allergies:",
        "al_none": "Koi maloom allergy nahi, {who} ne {date} ko darj kiya.",
        "al_unrecorded": "Aap ki file mein abhi koi allergy darj nahi. Agar aap ko koi allergy hai to barah-e-karam apne doctor ko batayein.",
        "severity": {"mild": "halki", "moderate": "darmiyani", "severe": "shadeed"},
        "who_fallback": "aap ke doctor",
    },
}


def words(language: str) -> dict:
    return TEXT.get(language) or TEXT["english"]


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def has_text(report: dict) -> bool:
    """Same definition as the doctor page (`allergyRules.js` hasText): findings, impression, comments or any non-blank result cell."""
    if not (_blank(report.get("findings")) and _blank(report.get("impression")) and _blank(report.get("comments"))):
        return True
    return any(isinstance(row, dict) and any(not _blank(value) for value in row.values()) for row in report.get("results") or [])


def lab_rule(report: dict) -> str:
    """The three lab rules. 'text': show the stored text with the report number. 'image_only': fixed line, then the button (the model never
    describes the image). 'nothing': nothing to show yet."""
    if has_text(report):
        return "text"
    if report.get("has_image"):
        return "image_only"
    return "nothing"


def _result_line(row: dict, w: dict) -> str:
    value = " ".join(str(part).strip() for part in (row.get("result"), row.get("unit")) if not _blank(part))
    line = f"• {str(row.get('test') or '').strip()}: {value}".rstrip(": ")
    if not _blank(row.get("reference")):
        line += f" ({w['ref']}: {str(row['reference']).strip()})"
    if not _blank(row.get("flag")) and str(row["flag"]).strip().lower() not in ("normal", "n"):
        line += f" [{str(row['flag']).strip()}]"
    return line


def lab_report_view(report: dict, language: str) -> dict:
    """{rule, text, card} for one report. `card` carries only what the chat card needs; no file ids, no file bytes."""
    w = words(language)
    rule = lab_rule(report)
    lines = [w["lab_title"].format(no=report.get("report_no") or f"#{report['id']}", test=report["test_name"], date=report.get("date") or "")]
    if rule == "text":
        rows = [_result_line(r, w) for r in report.get("results") or [] if isinstance(r, dict) and any(not _blank(v) for v in r.values())]
        if rows:
            lines += [f"{w['result']}:"] + rows
        for key in ("findings", "impression", "comments"):
            if not _blank(report.get(key)):
                lines.append(f"{w[key]}: {report[key].strip()}")
    elif rule == "image_only":
        lines.append(w["image_only"])
    else:
        lines.append(w["nothing"])
    card = {"report_id": report["id"], "report_no": report.get("report_no") or "", "test_name": report["test_name"], "kind": report["kind"], "date": report.get("date") or "",
            "has_image": bool(report.get("has_image")), "rule": rule, "view_image_label": w["view_image"]}
    return {"rule": rule, "text": "\n".join(lines), "card": card}


def lab_list_text(reports: list[dict], language: str) -> str:
    w = words(language)
    if not reports:
        return w["lab_list_none"]
    return "\n".join([w["lab_list_title"]] + [f"• {r.get('report_no') or '#' + str(r['id'])}: {r['test_name']} ({r.get('date') or ''})" for r in reports])


def lab_bookings_text(items: list[dict], language: str) -> str:
    """Booked / pending tests, from the stored rows only: name, number, and when the lab scheduled it (or that it still awaits scheduling). No results."""
    w = words(language)
    if not items:
        return w["lab_book_none"]
    lines = [w["lab_book_title"]]
    for item in items:
        when = w["lab_book_on"].format(date=item["date"], time=item["time"]) if item.get("date") else w["lab_book_awaiting"]
        lines.append(f"• {item['test_name']} ({item.get('report_no') or '#' + str(item['id'])}): {when}")
    return "\n".join(lines)


def prescriptions_text(items: list[dict], language: str) -> str:
    """Every prescription is cited by its number. Medicines, doses and timing are repeated exactly as stored; nothing is added or worked out."""
    w = words(language)
    if not items:
        return w["rx_list_none"]
    blocks = []
    for rx in items:
        head = w["rx_title"].format(no=rx.get("rx_no") or f"#{rx['id']}", doctor=rx["doctor_name"], date=rx.get("issued_on") or "", status=w["rx_status"].get(rx["status"], rx["status"]))
        lines = [head] + [f"• {i['medicine']} — {i['dosage']}, {i['timing']}" for i in rx.get("items") or []]
        if rx.get("duration_days"):
            lines.append(w["rx_days"].format(n=rx["duration_days"]))
        if not _blank(rx.get("instructions")):
            lines.append(f"{w['rx_instructions']}: {rx['instructions'].strip()}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def allergy_state(data: dict) -> str:
    if data.get("items"):
        return "rows"
    return "none_confirmed" if data.get("no_known_allergies") else "not_recorded"


def allergies_text(data: dict, language: str) -> str:
    """Never says 'you have no allergies'. Current rows, or 'no known allergies, recorded by Dr X', or 'not recorded'. History and deletion reasons are not in `data`."""
    w = words(language)
    state = allergy_state(data)
    if state == "rows":
        rows = []
        for item in data["items"]:
            extra = [part for part in (w["severity"].get(item.get("severity") or "", ""), item.get("reaction") or "") if part]
            rows.append(f"• {item['substance']}" + (f" — {', '.join(extra)}" if extra else ""))
        return "\n".join([w["al_rows"]] + rows)
    if state == "none_confirmed":
        return w["al_none"].format(who=data.get("confirmed_by_name") or w["who_fallback"], date=data.get("confirmed_at") or "")
    return w["al_unrecorded"]
