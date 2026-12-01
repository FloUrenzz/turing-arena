import unittest

from arena.data import ensure_demo_database
from arena.engine import generate
from arena.models import apply_reply, initial_state


class QuotedToneChecks(unittest.TestCase):
    def ask(self, q, state=None):
        state = state or initial_state()
        reply = generate(q, state, ensure_demo_database())
        return reply, apply_reply(state, q, reply)

    def test_same_words_different_outcome(self):
        r, state = self.ask("Курьер опоздал, и Рита сказала: «Как вовремя!» Это ирония?")
        self.assertIn("ирони", r["text"])
        self.assertIn("Курьер опоздал", r["text"])
        r, _ = self.ask("А если заказ успели доставить? Те же слова звучат искренне?", state)
        self.assertIn("всерьёз", r["text"])
        r, _ = self.ask("А если доставили вовремя и успели к открытию? Как тогда понять ту же фразу?", state)
        self.assertIn("всерьёз", r["text"])
        self.assertNotEqual(self.ask("Те же слова звучат искренне?")[0]["intent"], "tone")

    def test_negation_changes_reading(self):
        r, _ = self.ask("Дождь не залил шатёр, и Глеб сказал: «Повезло!» Это ирония?")
        self.assertIn("всерьёз", r["text"])
        r, _ = self.ask("Мы промокли, и Глеб сказал: «Ну и не повезло!» Это ирония?")
        self.assertIn("всерьёз", r["text"])

    def test_one_mishap_does_not_prove_every_compliment_is_ironic(self):
        for q in ("Дождь залил шатёр, и Глеб сказал: «Прекрасный обед!» Это ирония?",
                  "Рита сказала: «Прекрасный сервис!» Это ирония?"):
            with self.subTest(q=q):
                r, _ = self.ask(q)
                self.assertIn("Не уверен", r["text"])
        r, _ = self.ask("Сколько слов в реплике «Прекрасный сервис»?")
        self.assertEqual(r["text"], "2")
