"""اختبارات آلية لميزة المعلومات الإضافية عن الإجابة (v7.0.0)."""
import os
import sys
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from question_parser import parse_questions_content


class TestExtraInfoV7(unittest.TestCase):
    def test_parse_extra_info_in_all_rounds_single_and_multiline(self):
        sample = """
فقرة تحديد الفريق البادئ
سؤال: هل يجوز للرجل أن يذبح خاله للأضحية؟
الإجابة: نعم
معلومة: الخال في اللغة العربية هو البعير الضخم.

سؤال: ما الشيء الذي يدخل الماء ولا يبتل؟
الإجابة: الضوء

الفقرة الأولى
[اللغة]
سؤال: ما مرتبة اللغة العربية عالمياً؟
أ: الثالثة
ب: الرابعة
*ج: الخامسة
د: السادسة
معلومة: تحتل اللغة العربية المرتبة الخامسة عالمياً.
ويبلغ عدد المتحدثين بها نحو 370 مليوناً.

سؤال: ما معنى افرنقعوا؟
أ) اجتمعوا
ب) تعالوا
*ج) انصرفوا
د) اشتبكوا

[الأدب]
سؤال: فيما يضرب المثل على أهلها جنت براقش؟
أ) التسرع
ب) الشؤم وجلب الهلاك للأهل دون قصد
ج) الكرم
د) الشجاعة
الإجابة الصحيحة: ب) الشؤم وجلب الهلاك للأهل دون قصد
توضيح: مثل جاهلي قديم عن كلبة كشف نباحها مكان أهلها.

الفقرة الثانية
[التاريخ]
سؤال: متى فُتحت القسطنطينية؟
الإجابة: 1453م
معلومة إضافية: فُتحت على يد السلطان محمد الفاتح.

الفقرة الثالثة
سؤال: كم عدد أيام السنة الكبيسة؟
الإجابة: 366 يوماً
"""
        parsed = parse_questions_content(sample)

        # Starter speed: Q1 has extra_info, Q2 does not
        self.assertEqual(len(parsed["starter_speed"]), 2)
        self.assertIn("البعير الضخم", parsed["starter_speed"][0].get("extra_info", ""))
        self.assertNotIn("extra_info", parsed["starter_speed"][1])

        # Round 1: multiline extra_info & trailing الإجابة الصحيحة + توضيح
        lang_qs = parsed["round_1"]["اللغة"]
        self.assertEqual(len(lang_qs), 2)
        self.assertEqual(lang_qs[0]["correct_answer"], "الخامسة")
        self.assertIn("370 مليوناً", lang_qs[0].get("extra_info", ""))
        self.assertNotIn("extra_info", lang_qs[1])

        lit_qs = parsed["round_1"]["الأدب"]
        self.assertEqual(len(lit_qs), 1)
        self.assertEqual(lit_qs[0]["correct_index"], 1)
        self.assertIn("كلبة كشف نباحها", lit_qs[0].get("extra_info", ""))

        # Round 2: معلومة إضافية
        hist_qs = parsed["round_2"]["التاريخ"]
        self.assertEqual(len(hist_qs), 1)
        self.assertIn("محمد الفاتح", hist_qs[0].get("extra_info", ""))

        # Round 3: no extra_info
        self.assertEqual(len(parsed["round_3"]), 1)
        self.assertNotIn("extra_info", parsed["round_3"][0])

    def test_parser_edge_cases_single_letter_reserve_and_no_swallow(self):
        sample = """
الفقرة الأولى
[الجغرافيا]
احتياطي: ما عاصمة فرنسا؟
أ) الرباط
ب) باريس
ج) روما
د) مدريد
الإجابة: ب
معلومة: تلقّب بمدينة النور.

الفقرة الثانية
[علوم وسرعة الضوء]
سؤال: ما سرعة الضوء تقريباً؟
الإجابة: 300 ألف كم/ث
معلومة: في الفراغ.
اذكر عاصمة مصر
الإجابة: القاهرة
"""
        parsed = parse_questions_content(sample)
        g = parsed["round_1"]["الجغرافيا"][0]
        self.assertEqual(g["question"], "ما عاصمة فرنسا؟")
        self.assertEqual(g["correct_index"], 1)
        self.assertEqual(g["correct_answer"], "باريس")
        self.assertEqual(g["extra_info"], "تلقّب بمدينة النور.")

        r2 = parsed["round_2"]["علوم وسرعة الضوء"]
        self.assertEqual(len(r2), 2)
        self.assertEqual(r2[0]["extra_info"], "في الفراغ.")
        self.assertEqual(r2[1]["question"], "اذكر عاصمة مصر")
        self.assertEqual(r2[1]["correct_answer"], "القاهرة")

    def test_web_ui_has_conditional_extra_info_button_and_shortcuts(self):
        with open(os.path.join(SRC, "web", "index.html"), "r", encoding="utf-8") as f:
            html = f.read()
        for marker in (
            'id="extra-info-wrap"',
            'id="btn-extra-info"',
            'announceExtraInfo()',
            'lastCtrl2Time',
            'توجد معلومة إضافية',
            'لا توجد معلومات إضافية لهذا السؤال.',
            "code === 'KeyI'",
        ):
            self.assertIn(marker, html)
        self.assertNotIn('<footer class="shortcuts-help">', html)
        self.assertIn('id="shortcuts-modal"', html)
        self.assertIn("code === 'F1'", html)
        self.assertLess(html.index('id="options-area"'), html.index('id="answer-container"'))
        self.assertIn('id="btn-starter-rules"', html)

    def test_open_rules_button_logic_in_starter_speed(self):
        from match_state import MatchState
        from action_dispatcher import dispatch_web_action
        q_data = {
            "starter_speed": [
                {"id": "s1", "question": "س1", "field": "سرعة", "correct_answer": "ج1"},
                {"id": "s2", "question": "س2", "field": "سرعة", "correct_answer": "ج2"},
            ],
            "round_1": {"عام": [{"id": "r1", "question": "ر1", "field": "عام", "choices": ["1", "2", "3", "4"], "correct_index": 0, "correct_answer": "1"}]},
            "round_2": {},
            "round_3": [],
        }
        # 1. Open rules, finish/skip rules -> returns cleanly to starter_speed (no ghost undo)
        st = MatchState("أ", "ب", q_data=q_data, play_rules=False)
        sd = st.to_dict()
        dispatch_web_action(st, "open_rules", {}, sd)
        self.assertEqual(st.phase, "rules_intro")
        dispatch_web_action(st, "finish_rules", {}, sd)
        self.assertEqual(st.phase, "starter_speed")
        self.assertEqual(st.starter_idx, 0)
        self.assertFalse(sd["can_undo"])

        # 2. Answer starter speed (correct -> round_1) hides/blocks open_rules, undo restores it completely
        dispatch_web_action(st, "set_starter", {"team": "أ"}, sd)
        self.assertEqual(st.phase, "round_1")
        dispatch_web_action(st, "open_rules", {}, sd)
        self.assertEqual(st.phase, "round_1")
        dispatch_web_action(st, "undo", {}, sd)
        self.assertEqual(st.phase, "starter_speed")
        self.assertEqual(st.starter_idx, 0)
        self.assertEqual(st.history, [])
        dispatch_web_action(st, "open_rules", {}, sd)
        self.assertEqual(st.phase, "rules_intro")
        dispatch_web_action(st, "finish_rules", {}, sd)

        # 3. After wrong/next_starter on first starter question: open_rules is blocked; undo restores it
        st2 = MatchState("أ", "ب", q_data=q_data, play_rules=False)
        sd2 = st2.to_dict()
        dispatch_web_action(st2, "next_starter", {}, sd2)
        self.assertEqual(st2.starter_idx, 1)
        dispatch_web_action(st2, "open_rules", {}, sd2)
        self.assertEqual(st2.phase, "starter_speed")
        dispatch_web_action(st2, "undo", {}, sd2)
        self.assertEqual(st2.phase, "starter_speed")
        self.assertEqual(st2.starter_idx, 0)
        dispatch_web_action(st2, "open_rules", {}, sd2)
        self.assertEqual(st2.phase, "rules_intro")


if __name__ == "__main__":
    unittest.main()
