"""موديول استبدال وسحب الأسئلة الاحتياطية أثناء المباراة بأمان تام دون تكرار."""
from typing import Any, Set


def _question_keys(state: Any, q: Any) -> Set[str]:
    keys: Set[str] = set()
    if not isinstance(q, dict):
        return keys
    if q.get("id"):
        keys.add(str(q["id"]))
    if q.get("question"):
        keys.add(str(q["question"]))
    qid_fn = getattr(state, "_qid", None)
    if callable(qid_fn):
        cid = qid_fn(q)
        if cid:
            keys.add(str(cid))
    return keys


def _primary_qid(state: Any, q: Any) -> str:
    qid_fn = getattr(state, "_qid", None)
    if callable(qid_fn):
        cid = qid_fn(q)
        if cid:
            return str(cid)
    return str(q.get("id") or q.get("question") or "")


def find_and_swap_question(state: Any) -> bool:
    if not getattr(state, "current_question", None):
        return False
    field = state.current_question.get("field", "")
    asked = getattr(state, "asked_q_ids", [])
    used = getattr(state, "used_ids", set()) if getattr(state, "rep_pct", 0) < 100 else set()
    queue = getattr(state, "queue", [])
    q_idx = getattr(state, "q_idx", 0)

    # المالك الحقيقي لخانة السؤال الحالي (لا يتغير عند التحويل Rebound)
    slot_team = state.active_team
    if queue and 0 <= q_idx < len(queue):
        slot_team = queue[q_idx][0]

    prohibited: Set[str] = {str(x) for x in asked} | {str(x) for x in used}
    prohibited |= _question_keys(state, state.current_question)
    for _, q in queue:
        prohibited |= _question_keys(state, q)

    def _is_available(candidate: Any) -> bool:
        keys = _question_keys(state, candidate)
        return bool(keys) and not (keys & prohibited)

    backup = None

    if state.phase == "round_1":
        for q in state.q_data.get("round_1", {}).get(field, []):
            if _is_available(q):
                backup = q
                break
        if not backup:
            for _, qs in state.q_data.get("round_1", {}).items():
                for q in qs:
                    if _is_available(q):
                        backup = q
                        break
                if backup:
                    break
    elif state.phase == "round_2":
        f = state.r2_fields.get(slot_team) or field
        for q in state.q_data.get("round_2", {}).get(f, []):
            if _is_available(q):
                backup = q
                break
    elif state.phase in ("round_3", "starter_speed", "tie_breaker"):
        p = (
            (state.q_data.get("starter_speed", []) + state.q_data.get("round_3", []))
            if state.phase == "tie_breaker"
            else state.q_data.get("round_3" if state.phase == "round_3" else "starter_speed", [])
        )
        for q in p:
            if _is_available(q):
                backup = q
                break

    if backup:
        was_rebound = bool(getattr(state, "is_rebound", False))
        state.current_question = backup
        qid = _primary_qid(state, backup)
        if qid and qid not in asked:
            asked.append(qid)
        state.active_team = slot_team
        state.is_rebound, state.options_revealed = False, False
        if was_rebound:
            if getattr(state, "rebounds", 0) > 0:
                state.rebounds -= 1
            r_reb = getattr(state, "r_rebounds", None)
            if isinstance(r_reb, dict) and r_reb.get(state.phase, 0) > 0:
                r_reb[state.phase] -= 1
        if queue and 0 <= q_idx < len(queue):
            queue[q_idx] = (slot_team, backup)
        return True
    return False
