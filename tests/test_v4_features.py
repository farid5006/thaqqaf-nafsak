# -*- coding: UTF-8 -*-
"""اختبارات ميزات الإصدار الرابع (v4.0.0): Ctrl+0 التراجع، Ctrl+9 إجابة السؤال السابق سمعياً، وإفراغ حقول أسماء الفرق."""
import os
import sys
import tempfile
import unittest
from unittest import mock

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(BASE_DIR, "src")
ADDON_PLUGIN_DIR = os.path.join(BASE_DIR, "addon", "globalPlugins", "thaqqaf_nafsak")
for _p in (SRC_DIR, ADDON_PLUGIN_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import action_dispatcher
import match_launcher
import match_state
import state_restorer


def _sample_q_data():
    return {
        "starter_speed": [
            {"id": "s1", "question": "سؤال سرعة 1؟", "field": "سرعة", "correct_answer": "ج سرعة 1"},
            {"id": "s2", "question": "سؤال سرعة 2؟", "field": "سرعة", "correct_answer": "ج سرعة 2"},
        ],
        "round_1": {
            "علوم": [
                {"id": "r1_1", "question": "س1؟", "field": "علوم", "choices": ["أ1", "ب1", "ج1", "د1"], "correct_index": 0, "correct_answer": "أ1"},
                {"id": "r1_2", "question": "س2؟", "field": "علوم", "choices": ["أ2", "ب2", "ج2", "د2"], "correct_index": 1, "correct_answer": "ب2"},
            ]
        },
        "round_2": {},
        "round_3": [],
    }


class TestV4Features(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._env = mock.patch.dict(os.environ, {"APPDATA": self._tmp.name})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_undo_reverts_accidental_correct_point_and_restores_previous_question(self):
        st = match_state.MatchState("الأحباء", "النور", q_data=_sample_q_data())
        st.set_starting_team("الأحباء")
        s_dict = st.to_dict()
        q1_id = st.current_question["id"]
        self.assertFalse(s_dict["can_undo"])

        # Accidental Ctrl+5 (correct)
        action_dispatcher.dispatch_web_action(st, "correct", {"team": "الأحباء"}, s_dict)
        self.assertEqual(st.scores["الأحباء"], 1)
        self.assertEqual(st.r_scores["round_1"]["الأحباء"], 1)
        self.assertNotEqual(st.current_question["id"], q1_id)
        self.assertTrue(s_dict["can_undo"])

        # Ctrl+0 (undo)
        action_dispatcher.dispatch_web_action(st, "undo", {}, s_dict)
        self.assertEqual(st.scores["الأحباء"], 0)
        self.assertEqual(st.r_scores["round_1"]["الأحباء"], 0)
        self.assertEqual(st.current_question["id"], q1_id)
        self.assertEqual(st.active_team, "الأحباء")
        self.assertFalse(st.is_rebound)
        self.assertFalse(s_dict["can_undo"])

    def test_previous_question_recorded_after_double_wrong_for_ctrl9(self):
        st = match_state.MatchState("الأحباء", "النور", q_data=_sample_q_data())
        st.set_starting_team("الأحباء")
        s_dict = st.to_dict()
        q1 = dict(st.current_question)

        # First wrong -> rebound (same question still active, previous_question still None or starter)
        action_dispatcher.dispatch_web_action(st, "wrong", {}, s_dict)
        self.assertTrue(st.is_rebound)
        self.assertEqual(st.current_question["id"], q1["id"])

        # Second wrong -> advances to next question and saves q1 as previous_question
        action_dispatcher.dispatch_web_action(st, "wrong", {}, s_dict)
        self.assertFalse(st.is_rebound)
        self.assertNotEqual(st.current_question["id"], q1["id"])
        self.assertEqual(s_dict["previous_question"]["id"], q1["id"])
        self.assertEqual(s_dict["previous_question"]["correct_answer"], q1["correct_answer"])

        # Restorer preserves previous_question too
        restored = state_restorer.restore_match_state(s_dict, _sample_q_data())
        self.assertEqual(restored.previous_question["id"], q1["id"])

    def test_empty_team_names_rejected_and_defaults_are_empty(self):
        with open(os.path.join(ADDON_PLUGIN_DIR, "gui_dialogs.py"), "r", encoding="utf-8") as f:
            gui_src = f.read()
        self.assertIn('default_t1: str = "", default_t2: str = ""', gui_src)
        self.assertIn('t1.SetName("اسم الفريق الأول")', gui_src)
        self.assertIn('t2.SetName("اسم الفريق الثاني")', gui_src)
        self.assertNotIn('value=default_t1 or "الفريق الأول"', gui_src)
        self.assertNotIn('value=default_t2 or "الفريق الثاني"', gui_src)

        # match_launcher rejects empty team name even if prompt_new_match returns empty strings
        gui_mock = mock.MagicMock()
        gui_mock.prompt_new_match.side_effect = [
            ("", "النور", "dummy.txt", True, 0),
            ("", "", "", False, 0),
        ]
        bank_mock = mock.MagicMock()
        bank_mock.get_last_file_path.return_value = ""
        res = match_launcher.launch_new_match(
            None, None, None, gui_mock, None, None, None, bank_mock, match_state, None
        )
        self.assertIsNone(res)
        gui_mock.show_error_alert.assert_called_once()
        # Verify initial call passed empty strings for default_t1 and default_t2
        first_kwargs = gui_mock.prompt_new_match.call_args_list[0].kwargs
        self.assertEqual(first_kwargs["default_t1"], "")
        self.assertEqual(first_kwargs["default_t2"], "")

    def test_web_ui_has_ctrl0_and_ctrl9_shortcuts_and_audio_only_previous_answer(self):
        with open(os.path.join(SRC_DIR, "web", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()
        self.assertIn("function announcePreviousAnswer()", html)
        self.assertIn("async function undoLastAction()", html)
        self.assertIn("isCtrl9", html)
        self.assertIn("isCtrl0", html)
        self.assertIn("action: 'undo'", html)
        self.assertIn('id="btn-prev-answer"', html)
        self.assertIn('id="btn-undo"', html)


if __name__ == "__main__":
    unittest.main()
