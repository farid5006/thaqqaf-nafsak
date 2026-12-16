"""موديول معالجة وتنفيذ أوامر واجهة الويب على حالة المباراة مع حفظ الحالة النشطة."""
from typing import Any, Dict
try:
    from . import bank_storage
except ImportError:
    import bank_storage

def dispatch_web_action(state, action: str, body: Dict[str, Any], state_dict: Dict[str, Any]):
    if action == "undo":
        state.undo_last_action()
    elif action == "finish_rules":
        if state.phase == "rules_intro":
            state.finish_rules_intro()
    elif action == "open_rules":
        if state.phase == "starter_speed" and state.starter_idx == 0 and not state.history:
            state.open_rules_intro()
    elif state.phase in ("rules_intro", "round_2_selection", "finished") and action in ("correct", "wrong", "lifeline", "replace_question", "next", "skip", "set_starter", "next_starter"):
        state_dict.clear(); state_dict.update(state.to_dict()); return
    elif action == "set_starter":
        if state.phase == "starter_speed":
            team = body.get("team") or state.team_a
            if team not in (state.team_a, state.team_b):
                team = state.team_a
            state.push_undo()
            state.set_starting_team(team)
    elif action == "next_starter":
        if state.phase == "starter_speed":
            state.push_undo()
            state.next_starter_question()
    elif action == "choose_fields":
        if state.phase == "round_2_selection":
            f_st, f_opp = body.get("field_starter", ""), body.get("field_opp", "")
            counts = state.to_dict().get("r2_field_counts", {})
            if f_st == f_opp and counts.get(f_st, 0) < 12: return
            state.push_undo()
            state.start_round_2_with_fields(f_st, f_opp)
    elif action == "penalty":
        if state.phase not in ("rules_intro", "finished"):
            state.push_undo()
            state.apply_penalty(body.get("team", ""))
    elif action == "correct":
        state.push_undo()
        if state.phase == "starter_speed":
            team = body.get("team") or state.team_a
            if team not in (state.team_a, state.team_b):
                team = state.team_a
            state.set_starting_team(team)
        elif state.phase == "tie_breaker":
            team = body.get("team") or state.active_team
            if team not in (state.team_a, state.team_b):
                team = state.active_team
            state.advance_turn(team, is_correct=True)
        else:
            state.advance_turn(state.active_team, is_correct=True)
    elif action == "wrong":
        state.push_undo()
        if state.phase == "starter_speed":
            state.next_starter_question()
        elif state.phase in ("round_1", "round_2", "round_3") and not state.is_rebound:
            state.pass_question_to_opponent()
        else:
            state.advance_turn(state.active_team, is_correct=False)
    elif action == "lifeline":
        t = state.active_team
        if state.phase == "round_1" and state.lifelines.get(t, 0) > 0 and not state.is_rebound and not state.options_revealed:
            state.push_undo()
            state.lifelines[t] -= 1
            state.options_revealed = True
    elif action == "replace_question":
        state.push_undo()
        if not state.replace_question() and state._undo_stack:
            state._undo_stack.pop()
    elif action in ("next", "skip"):
        state.push_undo()
        state.advance_turn(state.active_team, is_correct=False)

    state_dict.clear()
    state_dict.update(state.to_dict())

    if state.phase == "finished":
        bank_storage.clear_active_match()
    else:
        bank_storage.save_active_match(state_dict)
