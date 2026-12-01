import unittest

from arena.data import ensure_demo_database
from arena.engine import generate
from arena.models import apply_reply, initial_state


class ChangeDialogueChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = ensure_demo_database()

    def test_buyer_quotes_discrepancy_instead_of_price(self):
        q = "Покупка стоит 900 тенге. Кассир дал мне лишние 70 тенге сдачи. Что сказать кассиру?"
        reply = generate(q, initial_state(), self.db)
        self.assertEqual(reply["topic"], "change:buyer:extra")
        self.assertIn("70 тенге", reply["text"])
        self.assertNotIn("900", reply["text"])
        next_turn = generate("А одной фразой?", apply_reply(initial_state(), q, reply), self.db)
        self.assertEqual(next_turn["topic"], reply["topic"])
        self.assertLess(len(next_turn["text"]), len(reply["text"]))

    def test_short_change_by_speaker_role(self):
        q = "Мне на кассе недодали 35 рублей сдачи. Что сказать?"
        reply = generate(q, initial_state(), self.db)
        self.assertEqual(reply["topic"], "change:buyer:short")
        self.assertIn("35 рублей", reply["text"])
        q = "Ты за кассой и недодал покупателю сдачу. Что скажешь?"
        reply = generate(q, initial_state(), self.db)
        self.assertEqual(reply["topic"], "change:seller:short")
        self.assertIn("верну", reply["text"])
        q = "Я работаю за кассой и недодал покупателю сдачу. Как это вежливо сказать?"
        self.assertEqual(generate(q, initial_state(), self.db)["topic"], "change:seller:short")

    def test_meaning_and_scope(self):
        cases = ("Кассир не дал тебе лишней сдачи. Что скажешь?",
                 "Кассир выдал брату лишнюю сдачу. Что мне сказать брату?",
                 "Преподаватель дал тебе лишние сутки до сдачи проекта. Что скажешь?",
                 "Покупатель сказал «кассир дал тебе лишнюю сдачу». Что скажешь про пунктуацию?",
                 "Мне недодали сдачу или дали лишнюю, еще не знаю. Что сказать?")
        for q in cases:
            with self.subTest(question=q):
                self.assertFalse((generate(q, initial_state(), self.db)["topic"] or "").startswith("change:"))
