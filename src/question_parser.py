"""موديول تحليل واستخراج بنك الأسئلة من النصوص المهيكلة مع دعم المعلومات الإضافية والتوليد التلقائي للمعرفات."""
import re
from typing import Dict, List, Any, Tuple

_Q_PREFIXES = ("سؤال:", "س:", "س/", "*سؤال", "احتياطي:", "احتياطي ")
_ANS_PREFIXES = ("الإجابة الصحيحة:", "الاجابة الصحيحة:", "الإجابة:", "الاجابة:", "إجابة:", "اجابة:", "ج:", "ج/", "الجواب:", "جواب:", "الحل:", "حل:")
_EXTRA_PREFIXES = ("معلومة إضافية:", "معلومة اضافية:", "معلومة:", "توضيح:", "ملاحظة:")
_CHOICE_RE = re.compile(r"^\*?\s*([أإآابجدهـ]|1|2|3|4)[\.\-\)\:]\s*")


def _qid(q_text: str, field: str = "") -> str:
    try:
        from .bank_storage import compute_question_id
    except ImportError:
        from bank_storage import compute_question_id
    return compute_question_id(q_text, field)


def _is_section_or_field_line(line: str) -> bool:
    if line.startswith(("[", "مجال:", "مجال ")):
        return True
    if any(kw in line for kw in ("الفقرة الأولى", "الفقرة 1", "الفقرة الثانية", "الفقرة 2", "اختر مجالك", "الفقرة الثالثة", "الفقرة 3", "فقرة تحديد", "تحديد الفريق البادئ")):
        return True
    return False


def _is_question_start(line: str) -> bool:
    return any(line.startswith(p) for p in _Q_PREFIXES) or bool(re.match(r"^\d+[\.-]\s*", line))


def _strip_question_prefix(line: str) -> str:
    cleaned = re.sub(r"^(?:احتياطي\s*:?\s*)?(?:سؤال:|س:|س/|\d+[\.-]|\*)?\s*", "", line).strip()
    return cleaned


def _consume_extra_info(lines: List[str], idx: int) -> Tuple[str, int]:
    """يستخرج المعلومة الإضافية (سطراً أو عدة أسطر) بعد الإجابة عند وجود بادئة معلومة:/توضيح:."""
    if idx >= len(lines):
        return "", idx
    first = lines[idx]
    matched_prefix = next((p for p in _EXTRA_PREFIXES if first.startswith(p)), None)
    if not matched_prefix:
        return "", idx

    parts = [first[len(matched_prefix):].strip()]
    idx += 1
    while idx < len(lines):
        nxt = lines[idx]
        if _is_section_or_field_line(nxt) or _is_question_start(nxt):
            break
        if any(nxt.startswith(p) for p in _ANS_PREFIXES):
            break
        if idx + 1 < len(lines):
            after = lines[idx + 1]
            if any(after.startswith(p) for p in _ANS_PREFIXES) or after.startswith("*") or (nxt.endswith(("؟", "?")) and _CHOICE_RE.match(after)):
                break
        sub_prefix = next((p for p in _EXTRA_PREFIXES if nxt.startswith(p)), None)
        parts.append(nxt[len(sub_prefix):].strip() if sub_prefix else nxt)
        idx += 1

    return " ".join(p for p in parts if p).strip(), idx


def parse_questions_content(raw_text: str) -> Dict[str, Any]:
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    data = {"starter_speed": [], "round_1": {}, "round_2": {}, "round_3": []}
    current_round, current_field = "starter_speed", "تحديد البادئ"
    idx = 0
    while idx < len(lines):
        line = lines[idx]
        is_q = _is_question_start(line)
        if not is_q:
            if any(kw in line for kw in ("البادئ", "تحديد الفريق", "التمهيدية", "سرعة البداية")):
                current_round, current_field = "starter_speed", "تحديد البادئ"
                idx += 1
                continue
            if "الفقرة الأولى" in line or "الفقرة 1" in line:
                current_round, current_field = "round_1", "عام"
                idx += 1
                continue
            if "الفقرة الثانية" in line or "الفقرة 2" in line or "اختر مجالك" in line:
                current_round, current_field = "round_2", "عام"
                idx += 1
                continue
            if line.startswith(("[", "مجال:", "مجال ")):
                clean_field = re.sub(r"^\[?\s*(?:مجال\s*:\s*)?", "", line).rstrip("]\r\n\t ").strip()
                current_field = clean_field or "عام"
                idx += 1
                continue
            if "الفقرة الثالثة" in line or "الفقرة 3" in line or "سرعة" in line:
                current_round, current_field = "round_3", "سرعة"
                idx += 1
                continue
            has_q = line.endswith(("؟", "?"))
            nxt_ans = False
            if idx + 1 < len(lines):
                nxt = lines[idx + 1]
                nxt_ans = any(nxt.startswith(p) for p in _ANS_PREFIXES) or nxt.startswith("*") or bool(re.match(r"^[أ-ي0-9]+[\.\-\)\:]\s*", nxt))
            if not has_q and not nxt_ans:
                idx += 1
                continue

        if current_round == "round_1":
            q_obj, idx = _parse_round_1_question(lines, idx, current_field)
            if q_obj:
                data["round_1"].setdefault(current_field, []).append(q_obj)
        else:
            q_obj, idx = _parse_direct_question(lines, idx, current_field)
            if current_round == "round_2":
                data["round_2"].setdefault(current_field, []).append(q_obj)
            elif current_round == "round_3":
                data["round_3"].append(q_obj)
            else:
                if len(q_obj["question"]) > 3:
                    data["starter_speed"].append(q_obj)
    return data


def _parse_direct_question(lines: List[str], idx: int, field: str):
    q_text = _strip_question_prefix(lines[idx])
    idx += 1
    answer = ""
    if idx < len(lines):
        next_line = lines[idx]
        matched_ans = next((p for p in _ANS_PREFIXES if next_line.startswith(p)), None)
        if matched_ans:
            answer = next_line[len(matched_ans):].strip()
            idx += 1
        elif next_line.startswith("*"):
            answer = next_line.lstrip("*").strip()
            idx += 1
    extra_info, idx = _consume_extra_info(lines, idx)
    q_obj = {"id": _qid(q_text, field), "question": q_text, "field": field, "correct_answer": answer}
    if extra_info:
        q_obj["extra_info"] = extra_info
    return q_obj, idx


def _match_choice_index(ans_text: str, choices: List[str]) -> int:
    """يطابق نص الإجابة الصريح بعد الخيارات مع أقرب خيار (حرف أو نص)."""
    if not ans_text or not choices:
        return -1
    letter_map = {"أ": 0, "ا": 0, "إ": 0, "آ": 0, "ب": 1, "ج": 2, "د": 3}
    m = re.match(r"^([أاإآبجد])(?:[\)\.\-\:\s]|$)", ans_text)
    if m and m.group(1) in letter_map and letter_map[m.group(1)] < len(choices):
        return letter_map[m.group(1)]
    norm_ans = re.sub(r"^[أاإآبجد][\)\.\-\:]\s*", "", ans_text).strip().strip(".")
    for i, ch in enumerate(choices):
        norm_ch = ch.strip().strip(".")
        if norm_ch and (norm_ch == norm_ans or norm_ch in norm_ans or norm_ans in norm_ch):
            return i
    return -1


def _parse_round_1_question(lines: List[str], idx: int, field: str):
    q_text = _strip_question_prefix(lines[idx])
    idx += 1
    choices, correct_idx, starred = [], 0, False
    while idx < len(lines) and len(choices) < 4:
        c_line = lines[idx]
        if _is_section_or_field_line(c_line):
            break
        is_correct = "*" in c_line
        clean_choice = re.sub(r"^([أ-ي0-9]+[\.\-\)\:]|\*)\s*", "", c_line.replace("*", "")).strip()
        if is_correct:
            correct_idx = len(choices)
            starred = True
        choices.append(clean_choice)
        idx += 1

    if idx < len(lines):
        ans_line = lines[idx]
        matched_ans = next((p for p in _ANS_PREFIXES if ans_line.startswith(p)), None)
        if matched_ans:
            ans_text = ans_line[len(matched_ans):].strip()
            if not starred:
                found = _match_choice_index(ans_text, choices)
                if found >= 0:
                    correct_idx = found
            idx += 1

    extra_info, idx = _consume_extra_info(lines, idx)
    correct_ans = choices[correct_idx] if choices and correct_idx < len(choices) else ""
    q_obj = {
        "id": _qid(q_text, field),
        "question": q_text,
        "field": field,
        "choices": choices,
        "correct_index": correct_idx,
        "correct_answer": correct_ans,
    }
    if extra_info:
        q_obj["extra_info"] = extra_info
    return q_obj, idx
