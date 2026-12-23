# -*- coding: UTF-8 -*-
"""اختبارات انحدار لإصلاحات تدقيق v8.0.0:
1) انتقال checkPhaseTransition عند q_idx === 8 ومؤقت tie_breaker = 10 وإصلاحات index.html.
2) عدم تكرار الأسئلة عند الدخول الأول لمرحلة tie_breaker في queue_builder.py.
3) استعادة الحالة بأمان أثناء tie_breaker وfinished وrules_intro في state_restorer.py.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(BASE_DIR, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

import match_state
import queue_builder
import state_restorer


def _build_q_data():
    return {
        "starter_speed": [
            {"id": f"st_{i}", "question": f"سؤال سرعة تمهيدي {i}", "field": "سرعة", "correct_answer": f"ج_ت_{i}"}
            for i in range(6)
        ],
        "round_1": {},
        "round_2": {},
        "round_3": [
            {"id": f"r3_{i}", "question": f"سؤال سرعة جولة ثالثة {i}", "field": "سرعة", "correct_answer": f"ج_3_{i}"}
            for i in range(20)
        ],
    }


class TestV8FrontendFixes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        index_path = os.path.join(SRC_DIR, "web", "index.html")
        with open(index_path, "r", encoding="utf-8") as fh:
            cls.html = fh.read()

    def test_phase_transition_checks_q_idx_8_not_6(self):
        self.assertIn("currentPhase === 'round_2' && currentState.q_idx === 8", self.html)
        self.assertIn("currentPhase === 'round_3' && currentState.q_idx === 8", self.html)
        self.assertIn("currentPhase === 'round_2' && (currentState.q_idx || 0) >= 8", self.html)
        self.assertIn("currentPhase === 'round_3' && (currentState.q_idx || 0) >= 8", self.html)
        self.assertNotIn("currentState.q_idx === 6", self.html)
        self.assertNotIn("(currentState.q_idx || 0) > 6", self.html)

    def test_tie_breaker_timer_is_10_seconds(self):
        self.assertIn('onclick="toggleTimer(10)">تشغيل مؤقت كسر التعادل (10 ثوانٍ)</button>', self.html)
        self.assertNotIn("toggleTimer(15)", self.html)
        self.assertIn("(phase === 'round_3' || phase === 'tie_breaker') ? 10 : 20", self.html)
        self.assertIn("(currentState.phase === 'round_3' || currentState.phase === 'tie_breaker') ? 10 : 20", self.html)

    def test_rules_finishing_resets_and_v8_texts_updated(self):
        self.assertIn("finally {\n        rulesFinishing = false;\n      }", self.html)
        self.assertIn("طلب كشف الخيارات (متبقي: 5)", self.html)
        self.assertNotIn("طلب كشف الخيارات (متبقي: 4)", self.html)
        self.assertIn("currentState.lifelines[currentState.active_team] : 5) : 5", self.html)
        self.assertNotIn("سؤال أصلي", self.html)

    def test_ctrl_letters_do_not_collide_with_digit_shortcuts(self):
        for digit in range(1, 7):
            self.assertIn(f"(!inInput && !e.ctrlKey && !e.altKey && isDigit{digit})", self.html)
        self.assertIn("(!inInput && !e.ctrlKey && !e.altKey && (key === 'h' || key === 'H' || key === 'ا'))", self.html)


class TestV8TieBreakerQueueAndRestore(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._env = mock.patch.dict(os.environ, {"APPDATA": self._tmp.name})
        self._env.start()

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_first_tie_breaker_question_excludes_asked_and_used_ids(self):
        q_data = _build_q_data()
        # استهلاك كل أسئلة starter_speed (0..4) + وضع st_5 في used_ids + استهلاك r3_0..r3_15
        used_ids = {"st_5", "r3_16"}
        st = match_state.MatchState("الفريق أ", "الفريق ب", q_data=q_data, used_ids=used_ids, rep_pct=0)
        st.phase = "round_3"
        st.scores = {"الفريق أ": 15, "الفريق ب": 15}
        st.starter_idx = 5
        st.asked_q_ids = [f"st_{i}" for i in range(5)] + [f"r3_{i}" for i in range(16)]

        queue_builder.advance_match_phase(st)

        self.assertEqual(st.phase, "tie_breaker")
        self.assertIsNotNone(st.current_question)
        chosen_id = st.current_question["id"]
        # يجب ألا يكون من الأسئلة المطروحة سابقاً ولا من used_ids
        self.assertNotIn(chosen_id, {f"st_{i}" for i in range(5)} | {f"r3_{i}" for i in range(16)})
        self.assertNotIn(chosen_id, used_ids)
        self.assertEqual(chosen_id, "r3_17")
        self.assertIn(chosen_id, st.asked_q_ids)

    def test_restore_tie_breaker_does_not_advance_phase_or_mutate_question(self):
        q_data = _build_q_data()
        st = match_state.MatchState("الفريق أ", "الفريق ب", q_data=q_data)
        st.phase = "round_3"
        st.queue = queue_builder.build_r3_queue(q_data, "الفريق أ", "الفريق ب")
        st.q_idx = len(st.queue)  # 16 (نهاية طابور الفقرة الثالثة)
        st.scores = {"الفريق أ": 12, "الفريق ب": 12}
        st.asked_q_ids = [q["id"] for _, q in st.queue] + ["st_0"]
        queue_builder.advance_match_phase(st)

        self.assertEqual(st.phase, "tie_breaker")
        expected_q = dict(st.current_question)
        expected_starter_idx = st.starter_idx

        # حتى لو طُبّق خصم كسر التعادل قبل الحفظ، الاستعادة لا يجوز أن تنقل لـ finished
        st.scores["الفريق أ"] = 11
        saved = st.to_dict()

        restored = state_restorer.restore_match_state(saved, q_data)
        self.assertEqual(restored.phase, "tie_breaker")
        self.assertEqual(restored.starter_idx, expected_starter_idx)
        self.assertEqual(restored.current_question, expected_q)
        self.assertEqual(restored.scores, {"الفريق أ": 11, "الفريق ب": 12})

    def test_restore_finished_and_rules_intro_preserve_saved_question(self):
        q_data = _build_q_data()
        r3_queue = queue_builder.build_r3_queue(q_data, "أ", "ب")

        for phase, q_text in (
            ("finished", "انتهت المباراة بفوز فريق أ! مبارك للفائز."),
            ("rules_intro", "جاري تقديم القواعد الصوتية لمسابقة ثقف نفسك - الموسم الثاني."),
        ):
            saved = {
                "team_a": "أ",
                "team_b": "ب",
                "phase": phase,
                "scores": {"أ": 10, "ب": 10},
                "starting_team": "أ",
                "active_team": "أ",
                "q_idx": len(r3_queue),
                "queue": r3_queue,
                "starter_idx": 2,
                "current_question": {"question": q_text, "field": "خاص", "correct_answer": ""},
            }
            restored = state_restorer.restore_match_state(saved, q_data)
            self.assertEqual(restored.phase, phase)
            self.assertEqual(restored.starter_idx, 2)
            self.assertEqual(restored.current_question["question"], q_text)


if __name__ == "__main__":
    unittest.main()
