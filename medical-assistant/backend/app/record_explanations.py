"""Phase 7: plain-language explanations of the patient's OWN lab report and prescription. Built entirely by the server from the stored rows; the model
only frames the answer (see `tools.assemble_reply`), exactly like the phase 5 record texts.

What an explanation is allowed to say:
- Lab: each number compared with the reference range or flag PRINTED ON THE PATIENT'S REPORT (within / above / below / marked abnormal / no range recorded),
  the stored findings, impression and comments repeated as written, and a fixed closing line: not a diagnosis, the doctor explains. It never says what a
  result "means", never names a disease or cause, never gives advice beyond "ask your doctor" (and "contact your doctor today" for a critical flag).
- Prescription: the medicines, dosage, timing, duration and instructions exactly as the doctor stored them, in sentence form. It never says what a medicine is
  for, never adds side effects, interactions or doses, and sends those questions to the doctor or pharmacist.
- A report that has only an image gets the fixed image line (the model never describes an image). There is no "what this test measures" text: no trusted
  source for it is ingested yet.
Urdu / Roman Urdu wording is a DRAFT and needs a native review (same as records.py).
"""
from __future__ import annotations

import re

from app import records

TEXT = {
    "english": {
        "lab_head": "Plain-language reading of report {no} ({test}, {date}). I only compare each number with the range printed on your report.",
        "within": "{test}: {value}. Within the reference range ({ref}).", "high": "{test}: {value}. Above the reference range ({ref}).",
        "low": "{test}: {value}. Below the reference range ({ref}).", "abnormal": "{test}: {value}. Marked as outside the normal range by the lab{ref_part}.",
        "critical": "{test}: {value}. Marked as critical by the lab{ref_part}.", "noref": "{test}: {value}. No reference range is recorded, so I cannot compare it.",
        "critical_note": "A result is marked critical. Please contact your doctor today.",
        "lab_foot": "This is not a diagnosis. A result outside the range does not by itself mean there is a problem. Your doctor will explain what your results mean for you.",
        "rx_head": "Prescription {no} from {doctor}, {date} ({status}), in plain words:", "rx_item": "• {medicine}: {dosage}, {timing}.",
        "rx_days": "For {n} days.", "rx_instr": "Your doctor's instructions: {text}",
        "rx_foot": "I can only repeat what your doctor wrote. For what a medicine is for, side effects, or taking it with other medicines, please ask your doctor or pharmacist. Do not change a dose yourself.",
        "rx_none": "This prescription has no medicines recorded.", "unknown_rx": "I could not find that prescription in your file.",
    },
    "urdu": {
        "lab_head": "رپورٹ {no} ({test}، {date}) کی آسان وضاحت۔ میں ہر عدد کا موازنہ صرف آپ کی رپورٹ پر لکھی حد سے کرتا ہوں۔",
        "within": "{test}: {value}۔ حوالہ حد کے اندر ({ref})۔", "high": "{test}: {value}۔ حوالہ حد سے اوپر ({ref})۔",
        "low": "{test}: {value}۔ حوالہ حد سے نیچے ({ref})۔", "abnormal": "{test}: {value}۔ لیب نے اسے معمول کی حد سے باہر لکھا ہے{ref_part}۔",
        "critical": "{test}: {value}۔ لیب نے اسے نازک (کرٹیکل) لکھا ہے{ref_part}۔", "noref": "{test}: {value}۔ حوالہ حد درج نہیں، اس لیے موازنہ ممکن نہیں۔",
        "critical_note": "ایک نتیجہ نازک لکھا گیا ہے۔ براہِ کرم آج ہی اپنے ڈاکٹر سے رابطہ کریں۔",
        "lab_foot": "یہ تشخیص نہیں ہے۔ حد سے باہر نتیجے کا مطلب لازمی طور پر مسئلہ نہیں ہوتا۔ آپ کے نتائج کا مطلب آپ کا ڈاکٹر سمجھائے گا۔",
        "rx_head": "نسخہ {no}، {doctor}، {date} ({status}) آسان الفاظ میں:", "rx_item": "• {medicine}: {dosage}، {timing}۔",
        "rx_days": "{n} دن کے لیے۔", "rx_instr": "آپ کے ڈاکٹر کی ہدایات: {text}",
        "rx_foot": "میں صرف وہی دہرا سکتا ہوں جو آپ کے ڈاکٹر نے لکھا ہے۔ دوا کس لیے ہے، مضر اثرات، یا دوسری دواؤں کے ساتھ لینے کے بارے میں اپنے ڈاکٹر یا فارماسسٹ سے پوچھیں۔ خود سے خوراک نہ بدلیں۔",
        "rx_none": "اس نسخے میں کوئی دوا درج نہیں۔", "unknown_rx": "یہ نسخہ آپ کی فائل میں نہیں ملا۔",
    },
    "roman": {
        "lab_head": "Report {no} ({test}, {date}) ki aasan wazahat. Main har adad ko sirf aap ki report par likhi hadd se compare karta hoon.",
        "within": "{test}: {value}. Hawala hadd ke andar ({ref}).", "high": "{test}: {value}. Hawala hadd se upar ({ref}).",
        "low": "{test}: {value}. Hawala hadd se neeche ({ref}).", "abnormal": "{test}: {value}. Lab ne ise normal hadd se bahar likha hai{ref_part}.",
        "critical": "{test}: {value}. Lab ne ise critical likha hai{ref_part}.", "noref": "{test}: {value}. Hawala hadd darj nahi, is liye compare nahi ho sakta.",
        "critical_note": "Ek nateeja critical likha gaya hai. Barah-e-karam aaj hi apne doctor se rabta karein.",
        "lab_foot": "Yeh tashkhees nahi hai. Hadd se bahar nateeje ka matlab lazmi taur par masla nahi hota. Aap ke nataij ka matlab aap ka doctor samjhayega.",
        "rx_head": "Nuskha {no}, {doctor}, {date} ({status}) aasan alfaz mein:", "rx_item": "• {medicine}: {dosage}, {timing}.",
        "rx_days": "{n} din ke liye.", "rx_instr": "Aap ke doctor ki hidayat: {text}",
        "rx_foot": "Main sirf wohi dohra sakta hoon jo aap ke doctor ne likha hai. Dawa kis liye hai, nuqsanat, ya doosri dawaon ke sath lene ke bare mein apne doctor ya pharmacist se poochein. Khud se khuraak na badlein.",
        "rx_none": "Is nuskhe mein koi dawa darj nahi.", "unknown_rx": "Yeh nuskha aap ki file mein nahi mila.",
    },
}
_NUM = re.compile(r"-?\d+(?:\.\d+)?")
_HIGH, _LOW, _NORMAL, _CRIT = {"h", "high", "hh", "↑"}, {"l", "low", "ll", "↓"}, {"n", "normal"}, {"critical", "crit", "panic", "c", "hh!", "ll!"}


def words(language: str) -> dict:
    return TEXT.get(language, TEXT["english"])


def _blank(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def status_of(row: dict) -> str:
    """'within' | 'high' | 'low' | 'abnormal' | 'critical' | 'none'. The lab's own flag wins; otherwise a numeric result is compared with a numeric range
    written on the report ('12-16', '12 - 16', '< 5', '>= 3'). Anything else is 'none' (never guessed)."""
    flag = str(row.get("flag") or "").strip().lower()
    if flag in _CRIT:
        return "critical"
    if flag in _HIGH:
        return "high"
    if flag in _LOW:
        return "low"
    if flag in _NORMAL:
        return "within"
    if flag:
        return "abnormal"
    result, ref = str(row.get("result") or "").strip(), str(row.get("reference") or "").strip()
    if not re.fullmatch(_NUM.pattern, result) or not ref:
        return "none"
    value, numbers = float(result), [float(n) for n in _NUM.findall(ref)]
    if re.match(r"^\s*(?:<=?|≤)", ref) and len(numbers) == 1:
        return "within" if value <= numbers[0] else "high"
    if re.match(r"^\s*(?:>=?|≥)", ref) and len(numbers) == 1:
        return "within" if value >= numbers[0] else "low"
    if len(numbers) == 2 and numbers[0] < numbers[1] and re.search(r"\d\s*(?:-|–|to)\s*\d", ref):
        return "low" if value < numbers[0] else "high" if value > numbers[1] else "within"
    return "none"


def lab_explanation(report: dict, language: str) -> str:
    rule = records.lab_rule(report)
    base = records.lab_report_view(report, language)["text"]
    if rule != "text":
        return base                                              # image-only / nothing: the fixed lines, never an interpretation
    w, rw = words(language), records.words(language)
    lines = [w["lab_head"].format(no=report.get("report_no") or f"#{report['id']}", test=report["test_name"], date=report.get("date") or "")]
    critical = False
    for row in report.get("results") or []:
        if not isinstance(row, dict) or all(_blank(v) for v in row.values()):
            continue
        value = " ".join(str(p).strip() for p in (row.get("result"), row.get("unit")) if not _blank(p)) or "-"
        ref = str(row.get("reference") or "").strip()
        state = status_of(row)
        critical |= state == "critical"
        key = "noref" if state == "none" else state
        lines.append("• " + w[key].format(test=str(row.get("test") or "").strip(), value=value, ref=ref, ref_part=f" ({rw['ref']}: {ref})" if ref else ""))
    for key in ("findings", "impression", "comments"):
        if not _blank(report.get(key)):
            lines.append(f"{rw[key]}: {report[key].strip()}")
    if critical:
        lines.append(w["critical_note"])
    lines.append(w["lab_foot"])
    return "\n".join(lines)


def prescription_explanation(rx: dict | None, language: str) -> str:
    w, rw = words(language), records.words(language)
    if not rx:
        return w["unknown_rx"]
    lines = [w["rx_head"].format(no=rx.get("rx_no") or f"#{rx['id']}", doctor=rx["doctor_name"], date=rx.get("issued_on") or "", status=rw["rx_status"].get(rx["status"], rx["status"]))]
    items = rx.get("items") or []
    lines += [w["rx_item"].format(medicine=i["medicine"], dosage=i["dosage"], timing=i["timing"]) for i in items] or [w["rx_none"]]
    if rx.get("duration_days"):
        lines.append(w["rx_days"].format(n=rx["duration_days"]))
    if not _blank(rx.get("instructions")):
        lines.append(w["rx_instr"].format(text=rx["instructions"].strip()))
    lines.append(w["rx_foot"])
    return "\n".join(lines)
