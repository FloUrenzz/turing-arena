"""Многоходовые диалоги: короткие продолжения опираются на прошлый ход."""
from pathlib import Path
import re
import unittest

from arena.data import ensure_demo_database
from arena.engine import generate
from arena.followup import ANSWERS, CLARIFY, GENERIC, classify
from arena.models import apply_reply, initial_state


ROOT = Path(__file__).resolve().parents[1]


class FollowupDialogues(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = ensure_demo_database()
        cls.corpus = ROOT / "data/dialogue-combined-5350-v2.sqlite3"

    def chat(self, *questions):
        state, replies = initial_state(), []
        for question in questions:
            reply = generate(question, state, self.db, seed=32, corpus_path=self.corpus)
            state = apply_reply(state, question, reply)
            replies.append(reply)
        return replies

    def test_arithmetic_chain_in_one_chat(self):
        replies = self.chat("сколько будет сто двадцать пять на восемь", "а если разделить это на 4",
                            "а теперь умножь на 3", "прибавь ещё 10", "это сколько в процентах")
        self.assertEqual([reply["text"] for reply in replies[:4]], ["1000", "250", "750", "760"])
        self.assertIn("76%", replies[4]["text"])
        self.assertTrue(all(reply["intent"] == "math" and not reply["fallback"] for reply in replies))

    def test_arithmetic_chain_survives_a_question_in_between(self):
        replies = self.chat("сколько будет 2+2", "а почему?", "а если умножить на 5?", "раздели пополам",
                            "сколько процентов от 40")
        self.assertEqual([replies[2]["text"], replies[3]["text"]], ["20", "10"])
        self.assertIn("25%", replies[4]["text"])
        self.assertNotIn("Напиши числа", replies[1]["text"])

    def test_arithmetic_followup_needs_a_previous_result(self):
        reply = self.chat("прибавь ещё 10")[0]
        self.assertTrue(reply["fallback"])
        reply = self.chat("посоветуй что поесть", "прибавь ещё 10")[1]
        self.assertNotIn("10", reply["text"].replace("например", ""))

    def test_reserve_text_is_not_a_result(self):
        replies = self.chat("умножь", "это сколько в процентах")
        self.assertNotIn("%", replies[1]["text"])

    def test_food_followups_use_the_topic(self):
        replies = self.chat("посоветуй что поесть", "а где это купить", "а почему?", "а ты?", "а как?",
                            "серьёзно?", "и что дальше?")
        food = ANSWERS["talk:food"]
        self.assertEqual([reply["text"] for reply in replies[1:]],
                         [food[kind] for kind in ("where", "why", "you", "how", "really", "next")])
        self.assertIn("не подскажу", replies[1]["text"])
        self.assertTrue(all(reply["topic"] == "talk:food" for reply in replies[1:]))

    def test_no_support_means_an_honest_question(self):
        for question in ("серьёзно?", "а ты?", "и что дальше?", "а как?"):
            with self.subTest(question=question):
                reply = self.chat("ываыва ыва", question)[1]
                self.assertIn(reply["text"], [line.rstrip(".") for line in CLARIFY[classify(question)]])
        reply = self.chat("расскажи анекдот", "а где это купить?")[1]
        self.assertEqual(reply["intent"], "followup_clarify")

    def test_first_turn_keeps_the_previous_behaviour(self):
        reply = self.chat("а почему?")[0]
        self.assertEqual(reply["text"], "Ты про что именно?")

    def test_what_if_reuses_the_previous_question(self):
        replies = self.chat("Друг опоздал и не извинился. Что ему сказать?", "а если он извинился?", "а почему?")
        self.assertEqual(replies[0]["topic"], "late_no_apology")
        self.assertEqual(replies[1]["topic"], "late_apology")
        self.assertEqual(replies[2]["text"], ANSWERS["late_apology"]["why"])

    def test_what_if_without_support_asks(self):
        reply = self.chat("ываыва ыва", "а если завтра?")[1]
        self.assertEqual(reply["intent"], "followup_clarify")

    def test_rainbow_followups(self):
        replies = self.chat("Почему появляется радуга?", "а почему?", "серьёзно?", "и что дальше?", "а ты?")
        self.assertEqual(replies[1]["topic"], "rainbow")
        self.assertEqual([reply["text"] for reply in replies[2:]],
                         [ANSWERS["rainbow"][kind] for kind in ("really", "next", "you")])

    def test_controls_still_work(self):
        replies = self.chat("Почему появляется радуга?", "Что надеть в Астане зимой?",
                            "Друг опоздал и не извинился. Что ему сказать?", "а если летом?")
        self.assertEqual([reply["topic"] for reply in replies[:3]], ["rainbow", "astana_winter", "late_no_apology"])

    def test_recall_from_this_chat(self):
        replies = self.chat("я люблю чай", "посоветуй что поесть", "а почему?", "помнишь, что я говорил про еду?",
                            "помнишь, что я говорил про чай?", "что я говорил про футбол?")
        self.assertEqual(replies[3]["text"], "Помню, ты говорил: «посоветуй что поесть»")
        self.assertEqual(replies[4]["text"], "Помню, ты говорил: «я люблю чай»")
        self.assertIn("Не помню", replies[5]["text"])

    def test_existing_followups_are_not_taken_over(self):
        replies = self.chat("какой у тебя любимый цвет", "а почему?")
        self.assertEqual(replies[1]["topic"], "talk:favorite_color")
        replies = self.chat("как дела?", "а ты?")
        self.assertTrue(replies[1]["topic"].startswith("smalltalk:"))
        replies = self.chat("меня зовут Нуркен", "а ты?")
        self.assertEqual(replies[1]["intent"], "identity")

    def test_no_word_for_word_repeat_in_a_row(self):
        replies = self.chat("сколько будет 2+2", "серьёзно?", "серьёзно?", "серьёзно?")
        texts = [reply["text"] for reply in replies[1:]]
        self.assertEqual(len(texts), len(set(texts)))

    def test_lines_follow_chat_style(self):
        lines = [line for table in ANSWERS.values() for line in table.values()]
        lines += [line for group in (GENERIC, CLARIFY) for options in group.values() for line in options]
        for line in lines:
            with self.subTest(line=line):
                self.assertLessEqual(len(line), 300)
                self.assertNotRegex(line, r"[—–]|\.$")
                self.assertIsNone(re.search(r"[\U0001F300-\U0001FAFF]", line))


if __name__ == "__main__":
    unittest.main()
