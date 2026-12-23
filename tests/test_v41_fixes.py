# -*- coding: UTF-8 -*-
"""اختبارات إصلاحات v4.1: التراجع في السؤال المحوّل، تراجع+استبدال في الفقرة الثانية، ومسارات السرعة وكسر التعادل."""
import os
import sys
import tempfile
import unittest
from unittest import mock

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(BASE_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import action_dispatcher
import match_state
import state_restorer


def _full_match_q_data():
    """بنك أسئلة كامل يحاكي مباراة 3 ديسمبر: 12 مجالاً في الفقرة 1 (3 أسئلة لكل مجال)،
    ومجالان في الفقرة 2 (8 أسئلة لكل مجال)، و15 سؤالاً في الفقرة 3، و4 أسئلة سرعة."""
    r1_fields = [
        "إسلاميات", "لغة عربية", "أدب", "فنون", "حيوان", "نبات",
        "تاريخ", "سيرة", "جغرافيا", "تقنية", "ألغاز", "رياضة",
        "علوم", "صحة", "كتب", "فلسفة",
    ]
    round_1 = {}
    for f_idx, field in enumerate(r1_fields):
        round_1[field] = [
            {
                "id": f"r1_{f_idx}_{j}",
                "question": f"سؤال {field} رقم {j + 1}؟",
                "field": field,
                "choices": ["أ", "ب", "ج", "د"],
                "correct_index": 0,
                "correct_answer": "أ",
            }
            for j in range(3)
        ]

    round_2 = {
        "قدرات ذهنية": [
            {
                "id": f"r2_mental_{i}",
                "question": f"سؤال قدرات ذهنية رقم {i + 1}؟",
                "field": "قدرات ذهنية",
                "correct_answer": f"ج قدرات {i + 1}",
            }
            for i in range(10)
        ],
        "إسلاميات": [
            {
                "id": f"r2_islamic_{i}",
                "question": f"سؤال إسلاميات رقم {i + 1}؟",
                "field": "إسلاميات",
                "correct_answer": f"ج إسلاميات {i + 1}",
            }
            for i in range(10)
        ],
    }

    round_3 = [
        {
            "id": f"r3_{i}",
            "question": f"سؤال سرعة فقرة 3 رقم {i + 1}؟",
            "field": "سرعة",
            "correct_answer": f"ج3_{i + 1}",
        }
        for i in range(20)
    ]

    starter_speed = [
        {
            "id": f"st_{i}",
            "question": f"سؤال سرعة تمهيدي رقم {i + 1}؟",
            "field": "سرعة",
            "correct_answer": f"ج تمهيدي {i + 1}",
        }
        for i in range(4)
    ]

    return {
        "starter_speed": starter_speed,
        "round_1": round_1,
        "round_2": round_2,
        "round_3": round_3,
    }


class TestV41Fixes(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._env = mock.patch.dict(os.environ, {"APPDATA": self._tmp.name})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_v8_wrong_advances_directly_and_undo_preserves_all_32_r1_questions(self):
        """قواعد v8.0: الإجابة الخاطئة تنتقل مباشرة دون تحويل، والتراجع يستعيد السؤال والوسيلة بدقة عبر 32 سؤالاً."""
        st = match_state.MatchState("سيلفر بوليت", "الفرسان", q_data=_full_match_q_data())
        s_dict = st.to_dict()
        action_dispatcher.dispatch_web_action(st, "set_starter", {"team": "سيلفر بوليت"}, s_dict)
        self.assertEqual(st.phase, "round_1")
        self.assertEqual(len(st.queue), 32)

        played_ids = []
        for _ in range(17):
            played_ids.append(st.current_question["id"])
            action_dispatcher.dispatch_web_action(st, "correct", {"team": st.active_team}, s_dict)

        self.assertEqual(st.q_idx, 17)
        q18_id = st.current_question["id"]
        q19_id = st.queue[18][1]["id"]
        owner_q18 = st.active_team
        score_before = st.scores[owner_q18]

        # طلب الخيارات ثم خطأ -> انتقال مباشر للسؤال التالي (بدون تحويل)
        action_dispatcher.dispatch_web_action(st, "lifeline", {"team": owner_q18}, s_dict)
        self.assertTrue(st.options_revealed)
        action_dispatcher.dispatch_web_action(st, "wrong", {}, s_dict)
        self.assertFalse(st.is_rebound)
        self.assertEqual(st.rebounds, 0)
        self.assertEqual(st.q_idx, 18)
        self.assertEqual(st.current_question["id"], q19_id)

        # تراجع Ctrl+0 -> عودة دقيقة للسؤال 18 مع إبقاء الخيارات مكشوفة
        action_dispatcher.dispatch_web_action(st, "undo", {}, s_dict)
        self.assertEqual(st.q_idx, 17)
        self.assertEqual(st.current_question["id"], q18_id)
        self.assertEqual(st.active_team, owner_q18)
        self.assertTrue(st.options_revealed)
        self.assertEqual(len(st.queue), 32)

        # تصحيح Ctrl+5 -> احتساب النقطة لمالك السؤال 18 والانتقال لـ Q19
        played_ids.append(st.current_question["id"])
        action_dispatcher.dispatch_web_action(st, "correct", {"team": owner_q18}, s_dict)
        self.assertEqual(st.scores[owner_q18], score_before + 1)
        self.assertEqual(st.q_idx, 18)

        while st.phase == "round_1":
            played_ids.append(st.current_question["id"])
            action_dispatcher.dispatch_web_action(st, "correct", {"team": st.active_team}, s_dict)

        self.assertEqual(st.phase, "round_2_selection")
        self.assertEqual(len(played_ids), 32)
        self.assertEqual(len(set(played_ids)), 32)

    def test_undo_after_wrong_restores_original_team_without_rebound(self):
        """التراجع بعد إجابة خاطئة يعيد الدور والسؤال للفريق الأصلي دون أي تحويل."""
        st = match_state.MatchState("سيلفر بوليت", "الفرسان", q_data=_full_match_q_data())
        s_dict = st.to_dict()
        action_dispatcher.dispatch_web_action(st, "set_starter", {"team": "الفرسان"}, s_dict)

        q0_id = st.current_question["id"]
        self.assertEqual(st.active_team, "الفرسان")
        action_dispatcher.dispatch_web_action(st, "wrong", {}, s_dict)
        self.assertFalse(st.is_rebound)
        self.assertEqual(st.q_idx, 1)
        self.assertEqual(st.rebounds, 0)

        action_dispatcher.dispatch_web_action(st, "undo", {}, s_dict)
        self.assertFalse(st.is_rebound)
        self.assertEqual(st.active_team, "الفرسان")
        self.assertEqual(st.q_idx, 0)
        self.assertEqual(st.current_question["id"], q0_id)

    def test_dec03_bug2_round2_undo_then_replace_stays_in_slot_owner_field(self):
        """الفقرة الثانية (16 سؤالاً = 8 لكل فريق): التراجع والاستبدال يبقيان في مجال الفريق الأصلي."""
        st = match_state.MatchState("سيلفر بوليت", "الفرسان", q_data=_full_match_q_data())
        s_dict = st.to_dict()
        st.starting_team = "سيلفر بوليت"
        st.phase = "round_2_selection"

        action_dispatcher.dispatch_web_action(
            st, "choose_fields",
            {"field_starter": "قدرات ذهنية", "field_opp": "إسلاميات"},
            s_dict,
        )
        self.assertEqual(st.phase, "round_2")
        self.assertEqual(len(st.queue), 16)
        self.assertEqual(st.active_team, "سيلفر بوليت")
        self.assertEqual(st.current_question["field"], "قدرات ذهنية")
        q1_orig_id = st.current_question["id"]

        action_dispatcher.dispatch_web_action(st, "wrong", {}, s_dict)
        self.assertEqual(st.q_idx, 1)
        self.assertFalse(st.is_rebound)

        action_dispatcher.dispatch_web_action(st, "undo", {}, s_dict)
        self.assertEqual(st.q_idx, 0)
        self.assertEqual(st.active_team, "سيلفر بوليت")

        action_dispatcher.dispatch_web_action(st, "replace_question", {}, s_dict)
        self.assertEqual(st.q_idx, 0)
        self.assertEqual(st.active_team, "سيلفر بوليت")
        self.assertEqual(st.current_question["field"], "قدرات ذهنية")
        self.assertNotEqual(st.current_question["id"], q1_orig_id)

        for i in range(8):
            self.assertEqual(st.queue[i][0], "سيلفر بوليت")
            self.assertEqual(st.queue[i][1]["field"], "قدرات ذهنية")
        for i in range(8, 16):
            self.assertEqual(st.queue[i][0], "الفرسان")
            self.assertEqual(st.queue[i][1]["field"], "إسلاميات")

        r2_played = []
        while st.phase == "round_2":
            r2_played.append((st.active_team, st.current_question["field"], st.current_question["id"]))
            action_dispatcher.dispatch_web_action(st, "correct", {"team": st.active_team}, s_dict)

        self.assertEqual(st.phase, "round_3")
        self.assertEqual(len(r2_played), 16)
        self.assertEqual(sum(1 for t, f, _ in r2_played if t == "سيلفر بوليت" and f == "قدرات ذهنية"), 8)
        self.assertEqual(sum(1 for t, f, _ in r2_played if t == "الفرسان" and f == "إسلاميات"), 8)

    def test_replace_question_in_round1_round2_opp_and_round3(self):
        """الاستبدال في الفقرات الثلاث يحافظ على مالك الخانة ومجاله."""
        st = match_state.MatchState("سيلفر بوليت", "الفرسان", q_data=_full_match_q_data())
        s_dict = st.to_dict()
        action_dispatcher.dispatch_web_action(st, "set_starter", {"team": "سيلفر بوليت"}, s_dict)

        r1_orig_field = st.current_question["field"]
        r1_orig_id = st.current_question["id"]
        action_dispatcher.dispatch_web_action(st, "replace_question", {}, s_dict)
        self.assertEqual(st.active_team, "سيلفر بوليت")
        self.assertEqual(st.current_question["field"], r1_orig_field)
        self.assertNotEqual(st.current_question["id"], r1_orig_id)

        st.phase = "round_2_selection"
        action_dispatcher.dispatch_web_action(
            st, "choose_fields",
            {"field_starter": "قدرات ذهنية", "field_opp": "إسلاميات"},
            s_dict,
        )
        for _ in range(8):
            action_dispatcher.dispatch_web_action(st, "correct", {}, s_dict)
        self.assertEqual(st.q_idx, 8)
        self.assertEqual(st.active_team, "الفرسان")
        self.assertEqual(st.current_question["field"], "إسلاميات")
        action_dispatcher.dispatch_web_action(st, "replace_question", {}, s_dict)
        self.assertEqual(st.active_team, "الفرسان")
        self.assertEqual(st.current_question["field"], "إسلاميات")

        for _ in range(8):
            action_dispatcher.dispatch_web_action(st, "correct", {}, s_dict)
        self.assertEqual(st.phase, "round_3")
        r3_orig_id = st.current_question["id"]
        action_dispatcher.dispatch_web_action(st, "replace_question", {}, s_dict)
        self.assertEqual(st.active_team, "سيلفر بوليت")
        self.assertNotEqual(st.current_question["id"], r3_orig_id)

    def test_starter_speed_and_tiebreaker_team_selection_for_ctrl5_modal(self):
        """التحقق من دعم مساري starter_speed وtie_breaker لاختيار الفريق الفائز من مربع حوار Ctrl+5."""
        st = match_state.MatchState("سيلفر بوليت", "الفرسان", q_data=_full_match_q_data())
        s_dict = st.to_dict()
        self.assertEqual(st.phase, "starter_speed")

        # استبدال سؤال السرعة التمهيدي
        first_starter_id = st.current_question["id"]
        action_dispatcher.dispatch_web_action(st, "replace_question", {}, s_dict)
        self.assertNotEqual(st.current_question["id"], first_starter_id)

        # اختيار الفريق الثاني كبادئ عبر set_starter
        action_dispatcher.dispatch_web_action(st, "set_starter", {"team": "الفرسان"}, s_dict)
        self.assertEqual(st.phase, "round_1")
        self.assertEqual(st.starting_team, "الفرسان")
        self.assertEqual(st.active_team, "الفرسان")
        self.assertEqual(st.scores, {"سيلفر بوليت": 0, "الفرسان": 0})

        # التراجع يعيدنا إلى starter_speed، واختيار الفريق عبر correct في starter_speed لا يضيف نقطة خاطئة
        action_dispatcher.dispatch_web_action(st, "undo", {}, s_dict)
        self.assertEqual(st.phase, "starter_speed")
        action_dispatcher.dispatch_web_action(st, "correct", {"team": "سيلفر بوليت"}, s_dict)
        self.assertEqual(st.phase, "round_1")
        self.assertEqual(st.starting_team, "سيلفر بوليت")
        self.assertEqual(st.scores, {"سيلفر بوليت": 0, "الفرسان": 0})

        # كسر التعادل tie_breaker: اختيار الفائز عبر correct ثم التراجع عنه
        st.phase = "tie_breaker"
        st.scores = {"سيلفر بوليت": 15, "الفرسان": 15}
        st.current_question = st.q_data["starter_speed"][0]
        action_dispatcher.dispatch_web_action(st, "correct", {"team": "الفرسان"}, s_dict)
        self.assertEqual(st.phase, "finished")
        self.assertEqual(st.scores["الفرسان"], 16)
        self.assertEqual(st.scores["سيلفر بوليت"], 15)

        action_dispatcher.dispatch_web_action(st, "undo", {}, s_dict)
        self.assertEqual(st.phase, "tie_breaker")
        self.assertEqual(st.scores, {"سيلفر بوليت": 15, "الفرسان": 15})

    def test_state_restorer_preserves_replaced_queue_and_history(self):
        """استعادة المباراة تحافظ على الطابور بعد الاستبدال دون إعادة بنائه وفقدان السؤال البديل."""
        q_data = _full_match_q_data()
        st = match_state.MatchState("سيلفر بوليت", "الفرسان", q_data=q_data)
        s_dict = st.to_dict()
        st.starting_team = "سيلفر بوليت"
        st.phase = "round_2_selection"
        action_dispatcher.dispatch_web_action(
            st, "choose_fields",
            {"field_starter": "قدرات ذهنية", "field_opp": "إسلاميات"},
            s_dict,
        )
        action_dispatcher.dispatch_web_action(st, "replace_question", {}, s_dict)
        replaced_id = st.current_question["id"]

        restored = state_restorer.restore_match_state(s_dict, q_data)
        self.assertEqual(restored.phase, "round_2")
        self.assertEqual(len(restored.queue), 16)
        self.assertEqual(restored.queue[0][0], "سيلفر بوليت")
        self.assertEqual(restored.queue[0][1]["id"], replaced_id)
        self.assertEqual(restored.current_question["id"], replaced_id)


if __name__ == "__main__":
    unittest.main()
