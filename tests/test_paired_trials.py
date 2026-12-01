import unittest

from arena.data import ensure_demo_database
from arena.engine import generate
from arena.models import apply_reply, initial_state


class PairedTrialChecks(unittest.TestCase):
    prompt = ("Первый снимок сделали без фильтра в холле, а второй с фильтром в студии. "
              "Можно считать причиной фильтр?")

    def ask(self, q, state=None):
        state = state or initial_state()
        reply = generate(q, state, ensure_demo_database())
        return reply, apply_reply(state, q, reply)

    def test_reverse_toggle_and_same_site(self):
        reply, _ = self.ask(self.prompt)
        self.assertEqual(reply["intent"], "experiment")
        for part in ("в холле", "в студии", "с фильтром", "без фильтра", "в одном месте"):
            self.assertIn(part, reply["text"])
        reply, _ = self.ask(self.prompt.replace("в студии", "в холле"))
        self.assertIn("Если остальное тоже одинаково", reply["text"])

    def test_redesign_stays_tied_to_previous_factor(self):
        _, state = self.ask(self.prompt)
        q = "А если теперь повторить оба снимка в саду, меняя только фильтр, так лучше?"
        self.assertIn("в саду", self.ask(q, state)[0]["text"])
        for alternate in (q.replace("фильтр", "объектив"), q.replace("повторить", "выбросить")):
            self.assertNotEqual(self.ask(alternate, state)[0]["intent"], "experiment")
        self.assertNotEqual(self.ask(q)[0]["intent"], "experiment")

    def test_mismatched_or_unobserved_conditions_do_not_prove_a_cause(self):
        for q in (self.prompt.replace("без фильтра", "без объектива"),
                  self.prompt.replace("причиной фильтр", "причиной выдержку"),
                  self.prompt.replace("без фильтра", "с фильтром")):
            with self.subTest(q=q):
                self.assertNotEqual(self.ask(q)[0]["intent"], "experiment")
        self.assertIn("Одной из проб нет", self.ask(self.prompt.replace("сделали", "не сделали"))[0]["text"])

    def test_repeat_in_reverse_order(self):
        _, state = self.ask(self.prompt)
        r, _ = self.ask("Почему сперва с фильтром? Если батарея садится, как изменить порядок во второй серии?", state)
        self.assertIn("с любого", r["text"])
        self.assertIn("сначала без фильтра, потом с фильтром", r["text"])
        self.assertNotEqual(self.ask("Почему сперва с переходником?", state)[0]["intent"], "experiment")
