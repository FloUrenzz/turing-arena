import unittest
from copy import deepcopy
from unittest.mock import patch

from arena.data import ensure_demo_database
from arena.engine import generate
from arena.models import apply_reply, initial_state


class ComposedTurnsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = ensure_demo_database()

    def ask(self, text, state=None):
        return generate(text, state or initial_state(), self.db, seed=2)

    def test_two_independent_answers_in_order(self):
        self.assertEqual(self.ask("Как тебя зовут? И сколько будет девять плюс восемь?")["text"], "Ержан. 17")
        self.assertEqual(self.ask("Сколько будет три плюс два? А как тебя зовут?")["text"], "5. Ержан")

    def test_text_count_and_math_have_distinguishable_numbers(self):
        self.assertEqual(self.ask("Сколько букв в слове «окно»? И сколько будет 8 плюс 3?")["text"],
                         "Букв 4. А в примере получается 11")
        self.assertEqual(self.ask("Сколько будет 8 плюс 3? Сколько слов в строке «иду пешком»?")["text"],
                         "11. Слов 2")

    def test_second_question_can_refer_to_first_without_extra_history(self):
        q = "Ты любишь музыку? А почему?"
        state = initial_state()
        before = deepcopy(state)
        reply = self.ask(q, state)
        self.assertIn("музык", reply["text"])
        self.assertIn("отвлечься", reply["text"])
        self.assertEqual(before, state)
        self.assertEqual(len(apply_reply(state, q, reply)["history"]), 1)

    def test_quoted_question_is_one_text_operation(self):
        result = self.ask("Сколько слов в строке «Как тебя зовут? Где ты?»")
        self.assertEqual(result["text"], "5")
        self.assertEqual(result["intent"], "text")

    def test_reports_which_question_is_unanswered(self):
        result = self.ask("Сколько будет дважды два? Как флюмбается флюмб?")
        self.assertIn("второй", result["text"])

    def test_two_indivisible_long_replies_request_one_question(self):
        long_reply = {**self.ask("Как тебя зовут?"), "text": "🎵" * 100}
        with patch("arena.engine._answer_one", return_value=long_reply):
            result = self.ask("Как тебя зовут? Сколько будет дважды два?")
        self.assertEqual(result["intent"], "clarification")
        self.assertLessEqual(len(result["text"].encode("utf-16-le")) // 2, 300)

    def test_reciprocal_preference_and_memory_are_separate(self):
        state = initial_state()
        for q, cid, value in [("Мне нравится музыка. А тебе?", "music", 1),
                              ("Я люблю кофе, а ты?", "coffee", 1),
                              ("Я не люблю прогулку. А ты?", "walk", -1)]:
            reply = self.ask(q, state)
            self.assertEqual(reply["updates"]["user_preferences"], {cid: value})
            self.assertEqual(reply["facts"], ["likes_" + cid])
            state = apply_reply(state, q, reply)
        self.assertEqual(self.ask("Что мы оба любим?", state)["text"], "Мы оба любим музыку и кофе")

    def test_combined_smalltalk_keeps_its_dedicated_reply(self):
        self.assertEqual(self.ask("Что делаешь? Как день прошёл?")["text"],
                         "Да ничё особенного. День прошёл нормально. А у тебя?")

    def test_quoted_slot_does_not_hide_the_next_task(self):
        self.assertEqual(self.ask("Назови первую букву слова «июль»? Как тебя зовут?")["text"], "и. Ержан")
        self.assertIn("2", self.ask("Как тебя зовут? Сколько слов в строке «как? куда?»")["text"])

    def test_explicit_recall_uses_actual_preceding_message(self):
        state = apply_reply(initial_state(), "Как тебя зовут?", self.ask("Как тебя зовут?"))
        r = self.ask("Сколько будет 23 минус 4? Что ты ответил на моё предыдущее сообщение?", state)
        self.assertEqual(r["text"], "19. Ержан")

    def test_preference_scope_and_corrections(self):
        for q in ("Я люблю читать рассказы про кофе.", "Я люблю песню «Дождь»."):
            self.assertFalse(self.ask(q)["updates"])
        q = "Я люблю музыку, а мой брат любит дождь."
        self.assertEqual(self.ask(q)["updates"], {"user_preferences": {"music": 1}})
        state = apply_reply(initial_state(), q, self.ask(q))
        q = "Я больше не люблю музыку."
        state = apply_reply(state, q, self.ask(q, state))
        self.assertIn("не любишь музыку", self.ask("Что я не люблю?", state)["text"])
        self.assertNotIn("музык", self.ask("Что мы оба любим?", state)["text"])
