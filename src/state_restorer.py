"""موديول استعادة وبناء حالة المباراة المحفوظة بدقة لمواصلة اللعب."""
import copy
from typing import Any, Dict

def restore_match_state(act_m: Dict[str, Any], q_data: Dict[str, Any], used_ids=None):
    try: from .match_state import MatchState; from .queue_builder import build_r1_queue, build_r2_queue, build_r3_queue
    except ImportError: from match_state import MatchState; from queue_builder import build_r1_queue, build_r2_queue, build_r3_queue

    t1, t2 = act_m.get("team_a", "الفريق الأول"), act_m.get("team_b", "الفريق الثاني")
    st = MatchState(t1, t2, q_data=q_data, match_id=act_m.get("match_id"), used_ids=used_ids, tournament=act_m.get("tournament", ""), rep_pct=act_m.get("rep_pct", 0))
    st.phase = act_m.get("phase", "round_1")
    st.scores = dict(act_m.get("scores", st.scores))
    st.lifelines = dict(act_m.get("lifelines", st.lifelines))
    st.starting_team = act_m.get("starting_team", st.team_a)
    st.r2_fields = dict(act_m.get("r2_fields", st.r2_fields))
    st.q_idx = act_m.get("q_idx", 0)
    if act_m.get("starter_idx") is not None:
        st.starter_idx = int(act_m["starter_idx"])
    opp = st.team_b if st.starting_team == st.team_a else st.team_a

    saved_queue = act_m.get("queue")
    if isinstance(saved_queue, list) and saved_queue:
        st.queue = [(item[0], copy.deepcopy(item[1])) for item in saved_queue if isinstance(item, (list, tuple)) and len(item) == 2]
    elif st.phase == "round_1":
        st.queue = build_r1_queue(st.q_data, st.starting_team, opp, st.used_ids, st.rep_pct)
    elif st.phase == "round_2":
        f1, f2 = st.r2_fields.get(st.starting_team, ""), st.r2_fields.get(opp, "")
        st.queue = build_r2_queue(st.q_data, st.starting_team, opp, f1, f2, st.used_ids, st.rep_pct)
    elif st.phase == "round_3":
        st.queue = build_r3_queue(st.q_data, st.starting_team, opp, st.used_ids, st.rep_pct)

    if st.phase not in ("tie_breaker", "finished", "rules_intro"):
        st.load_current_from_queue()
    st.active_team = act_m.get("active_team", st.active_team)
    st.is_rebound = act_m.get("is_rebound", False)
    st.options_revealed = act_m.get("options_revealed", False)
    st.rebounds = int(act_m.get("rebounds", 0))
    if act_m.get("r_scores"): st.r_scores = copy.deepcopy(act_m["r_scores"])
    if act_m.get("r_rebounds"): st.r_rebounds = dict(act_m["r_rebounds"])
    if act_m.get("asked_q_ids"): st.asked_q_ids = list(act_m["asked_q_ids"])
    if act_m.get("history"): st.history = copy.deepcopy(act_m["history"])
    if act_m.get("current_question"): st.current_question = copy.deepcopy(act_m["current_question"])
    if act_m.get("previous_question"): st.previous_question = copy.deepcopy(act_m["previous_question"])
    st.rules_completed = bool(act_m.get("rules_completed", False))
    return st
