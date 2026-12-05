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
            for i in range(8)
        ],
        "إسلاميات": [
            {
                "id": f"r2_islamic_{i}",
                "question": f"سؤال إسلاميات رقم {i + 1}؟",
                "field": "إسلاميات",
                "correct_answer": f"ج إسلاميات {i + 1}",
            }
            for i in range(8)
        ],
    }

    round_3 = [
        {
            "id": f"r3_{i}",
            "question": f"سؤال سرعة فقرة 3 رقم {i + 1}؟",
            "field": "سرعة",
            "correct_answer": f"ج3_{i + 1}",
        }
        for i in range(15)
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

    def test_dec03_bug1_undo_on_rebound_preserves_all_24_r1_questions(self):
        """محاكاة دقيقة لسؤال 18 في مباراة 3 ديسمبر:
        خطأ أول (تحويل) -> خطأ ثانٍ بالسهو -> Ctrl+0 (تراجع) -> Ctrl+5 (صح للمنافس)
        مع ضمان عدم إسقاط أي سؤال ولعب الـ 24 سؤالاً كاملة."""
        st = match_state.MatchState("سيلفر بوليت", "الفرسان", q_data=_full_match_q_data())
        s_dict = st.to_dict()
        action_dispatcher.dispatch_web_action(st, "set_starter", {"team": "سيلفر بوليت"}, s_dict)
        self.assertEqual(st.phase, "round_1")
        self.assertEqual(len(st.queue), 24)

        played_ids = []
        # لعب الأسئلة 1..17 (q_idx 0..16)
        for _ in range(17):
            played_ids.append(st.current_question["id"])
            action_dispatcher.dispatch_web_action(st, "correct", {"team": st.active_team}, s_dict)

        # نحن الآن عند السؤال 18 (q_idx = 17)، دور الفرسان
        self.assertEqual(st.q_idx, 17)
        q18_id = st.current_question["id"]
        q19_id = st.queue[18][1]["id"]
        owner_q18 = st.active_team
        rebound_team = "سيلفر بوليت" if owner_q18 == "الفرسان" else "الفرسان"
        score_rebound_before = st.scores[rebound_team]
        r_score_rebound_before = st.r_scores["round_1"][rebound_team]

        # 1. طلب الخيارات ثم إجابة خاطئة -> تحويل للمنافس
        action_dispatcher.dispatch_web_action(st, "lifeline", {"team": owner_q18}, s_dict)
        self.assertTrue(st.options_revealed)
        action_dispatcher.dispatch_web_action(st, "wrong", {}, s_dict)
        self.assertTrue(st.is_rebound)
        self.assertEqual(st.active_team, rebound_team)
        self.assertEqual(st.q_idx, 17)
        rebounds_after_pass = st.rebounds

        # 2. ضغطة خطأ بالسهو على التحويل -> انتقال إلى q_idx = 18 (Q19)
        action_dispatcher.dispatch_web_action(st, "wrong", {}, s_dict)
        self.assertEqual(st.q_idx, 18)
        self.assertEqual(st.current_question["id"], q19_id)
        self.assertFalse(st.is_rebound)

        # 3. تراجع Ctrl+0 -> عودة دقيقة إلى حالة التحويل النشط للسؤال 18
        action_dispatcher.dispatch_web_action(st, "undo", {}, s_dict)
        self.assertEqual(st.q_idx, 17)
        self.assertEqual(st.current_question["id"], q18_id)
        self.assertEqual(st.active_team, rebound_team)
        self.assertTrue(st.is_rebound)
        self.assertTrue(st.options_revealed)
        self.assertEqual(st.rebounds, rebounds_after_pass)
        self.assertEqual(len(st.queue), 24)
        self.assertEqual(st.scores[rebound_team], score_rebound_before)

        # 4. تصحيح Ctrl+5 (حتى لو أرسلت الواجهة اسم الفريق القديم بالخطأ)
        played_ids.append(st.current_question["id"])
        action_dispatcher.dispatch_web_action(st, "correct", {"team": owner_q18}, s_dict)
        self.assertEqual(st.scores[rebound_team], score_rebound_before + 1)
        self.assertEqual(st.r_scores["round_1"][rebound_team], r_score_rebound_before + 1)
        self.assertEqual(st.q_idx, 18)
        self.assertEqual(st.current_question["id"], q19_id)
        self.assertFalse(st.is_rebound)

        # 5. استكمال الأسئلة المتبقية (19..24) — يجب أن تكون 6 أسئلة بالضبط ليصبح المجموع 24
        while st.phase == "round_1":
            played_ids.append(st.current_question["id"])
            action_dispatcher.dispatch_web_action(st, "correct", {"team": st.active_team}, s_dict)

        self.assertEqual(st.phase, "round_2_selection")
        self.assertEqual(len(played_ids), 24)
        self.assertEqual(len(set(played_ids)), 24)

    def test_undo_directly_from_rebound_restores_original_team_and_rebound_counters(self):
        """التراجع مباشرةً بعد التحويل الأول يعيد الدور للفريق الأصلي ويُلغي زيادة عداد التحويلات."""
        st = match_state.MatchState("سيلفر بوليت", "الفرسان", q_data=_full_match_q_data())
        s_dict = st.to_dict()
        action_dispatcher.dispatch_web_action(st, "set_starter", {"team": "الفرسان"}, s_dict)

        q0_id = st.current_question["id"]
        self.assertEqual(st.active_team, "الفرسان")
        self.assertEqual(st.rebounds, 0)

        action_dispatcher.dispatch_web_action(st, "wrong", {}, s_dict)
        self.assertTrue(st.is_rebound)
        self.assertEqual(st.active_team, "سيلفر بوليت")
        self.assertEqual(st.rebounds, 1)
        self.assertEqual(st.r_rebounds["round_1"], 1)

        action_dispatcher.dispatch_web_action(st, "undo", {}, s_dict)
        self.assertFalse(st.is_rebound)
        self.assertEqual(st.active_team, "الفرسان")
        self.assertEqual(st.q_idx, 0)
        self.assertEqual(st.current_question["id"], q0_id)
        self.assertEqual(st.rebounds, 0)
        self.assertEqual(st.r_rebounds["round_1"], 0)

    def test_dec03_bug2_round2_undo_then_replace_stays_in_slot_owner_field(self):
        """محاكاة دقيقة لثغرة الفقرة الثانية في مباراة 3 ديسمبر:
        فريق سيلفر بوليت (قدرات ذهنية) يخطئ -> تحويل للفرسان (إسلاميات) -> يخطئ -> تراجع Ctrl+0 -> استبدال.
        يجب أن يبقى السؤال البديل من مجال 'قدرات ذهنية' (سيلفر بوليت) ولا يقفز أبداً إلى 'إسلاميات'."""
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
        self.assertEqual(len(st.queue), 12)
        self.assertEqual(st.active_team, "سيلفر بوليت")
        self.assertEqual(st.current_question["field"], "قدرات ذهنية")
        q1_orig_id = st.current_question["id"]

        # 1. خطأ سيلفر بوليت -> تحويل للفرسان
        action_dispatcher.dispatch_web_action(st, "wrong", {}, s_dict)
        self.assertTrue(st.is_rebound)
        self.assertEqual(st.active_team, "الفرسان")
        self.assertEqual(st.q_idx, 0)

        # 2. خطأ الفرسان -> انتقال للسؤال الثاني
        action_dispatcher.dispatch_web_action(st, "wrong", {}, s_dict)
        self.assertEqual(st.q_idx, 1)
        self.assertFalse(st.is_rebound)

        # 3. تراجع Ctrl+0 -> العودة لحالة التحويل عند q_idx = 0
        action_dispatcher.dispatch_web_action(st, "undo", {}, s_dict)
        self.assertEqual(st.q_idx, 0)
        self.assertTrue(st.is_rebound)
        self.assertEqual(st.active_team, "الفرسان")

        # 4. استبدال السؤال -> يجب أن يسحب سؤالاً من 'قدرات ذهنية' ويعيد الدور إلى 'سيلفر بوليت'
        action_dispatcher.dispatch_web_action(st, "replace_question", {}, s_dict)
        self.assertEqual(st.q_idx, 0)
        self.assertFalse(st.is_rebound)
        self.assertEqual(st.active_team, "سيلفر بوليت")
        self.assertEqual(st.current_question["field"], "قدرات ذهنية")
        self.assertNotEqual(st.current_question["id"], q1_orig_id)
        self.assertEqual(st.queue[0][0], "سيلفر بوليت")
        self.assertEqual(st.queue[0][1]["field"], "قدرات ذهنية")
        self.assertEqual(st.rebounds, 0)
        self.assertEqual(st.r_rebounds["round_2"], 0)

        # التحقق من سلامة كامل طابور الفقرة الثانية: 6 قدرات ذهنية لسيلفر بوليت + 6 إسلاميات للفرسان
        for i in range(6):
            self.assertEqual(st.queue[i][0], "سيلفر بوليت")
            self.assertEqual(st.queue[i][1]["field"], "قدرات ذهنية")
        for i in range(6, 12):
            self.assertEqual(st.queue[i][0], "الفرسان")
            self.assertEqual(st.queue[i][1]["field"], "إسلاميات")

        # التحقق من لعب الـ 12 سؤالاً كاملة دون سقوط أي سؤال
        r2_played = []
        while st.phase == "round_2":
            r2_played.append((st.active_team, st.current_question["field"], st.current_question["id"]))
            action_dispatcher.dispatch_web_action(st, "correct", {"team": st.active_team}, s_dict)

        self.assertEqual(st.phase, "round_3")
        self.assertEqual(len(r2_played), 12)
        self.assertEqual(sum(1 for t, f, _ in r2_played if t == "سيلفر بوليت" and f == "قدرات ذهنية"), 6)
        self.assertEqual(sum(1 for t, f, _ in r2_played if t == "الفرسان" and f == "إسلاميات"), 6)

    def test_replace_question_during_rebound_in_round1_round2_opp_and_round3(self):
        """الاستبدال أثناء التحويل في الفقرات الثلاث يعيد الدور لمالك الخانة الأصلي ولا يسرق دوره."""
        st = match_state.MatchState("سيلفر بوليت", "الفرسان", q_data=_full_match_q_data())
        s_dict = st.to_dict()
        action_dispatcher.dispatch_web_action(st, "set_starter", {"team": "سيلفر بوليت"}, s_dict)

        # الفقرة 1: تحويل ثم استبدال
        r1_orig_field = st.current_question["field"]
        r1_orig_id = st.current_question["id"]
        action_dispatcher.dispatch_web_action(st, "wrong", {}, s_dict)
        self.assertTrue(st.is_rebound)
        self.assertEqual(st.active_team, "الفرسان")
        action_dispatcher.dispatch_web_action(st, "replace_question", {}, s_dict)
        self.assertFalse(st.is_rebound)
        self.assertEqual(st.active_team, "سيلفر بوليت")
        self.assertEqual(st.queue[0][0], "سيلفر بوليت")
        self.assertEqual(st.current_question["field"], r1_orig_field)
        self.assertNotEqual(st.current_question["id"], r1_orig_id)

        # الفقرة 2 (دور الفريق الثاني الفرسان عند q_idx = 6): تحويل ثم استبدال
        st.phase = "round_2_selection"
        action_dispatcher.dispatch_web_action(
            st, "choose_fields",
            {"field_starter": "قدرات ذهنية", "field_opp": "إسلاميات"},
            s_dict,
        )
        for _ in range(6):
            action_dispatcher.dispatch_web_action(st, "correct", {}, s_dict)
        self.assertEqual(st.q_idx, 6)
        self.assertEqual(st.active_team, "الفرسان")
        self.assertEqual(st.current_question["field"], "إسلاميات")
        action_dispatcher.dispatch_web_action(st, "wrong", {}, s_dict)
        self.assertTrue(st.is_rebound)
        self.assertEqual(st.active_team, "سيلفر بوليت")
        action_dispatcher.dispatch_web_action(st, "replace_question", {}, s_dict)
        self.assertFalse(st.is_rebound)
        self.assertEqual(st.active_team, "الفرسان")
        self.assertEqual(st.current_question["field"], "إسلاميات")
        self.assertEqual(st.queue[6][0], "الفرسان")

        # الفقرة 3: تحويل ثم استبدال
        for _ in range(6):
            action_dispatcher.dispatch_web_action(st, "correct", {}, s_dict)
        self.assertEqual(st.phase, "round_3")
        r3_orig_id = st.current_question["id"]
        action_dispatcher.dispatch_web_action(st, "wrong", {}, s_dict)
        self.assertTrue(st.is_rebound)
        self.assertEqual(st.active_team, "الفرسان")
        action_dispatcher.dispatch_web_action(st, "replace_question", {}, s_dict)
        self.assertFalse(st.is_rebound)
        self.assertEqual(st.active_team, "سيلفر بوليت")
        self.assertEqual(st.queue[0][0], "سيلفر بوليت")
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
        self.assertEqual(len(restored.queue), 12)
        self.assertEqual(restored.queue[0][0], "سيلفر بوليت")
        self.assertEqual(restored.queue[0][1]["id"], replaced_id)
        self.assertEqual(restored.current_question["id"], replaced_id)


if __name__ == "__main__":
    unittest.main()
