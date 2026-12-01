import unittest

from arena.data import ensure_demo_database
from arena.engine import generate
from arena.models import apply_reply, initial_state


class PerspectiveChecks(unittest.TestCase):
    question = ("Лев положил значок под кресло и вышел. Нина переложила значок в карман. "
                "Куда Лев посмотрит сначала?")

    def ask(self, q, state=None):
        state = state or initial_state()
        reply = generate(q, state, ensure_demo_database())
        return reply, apply_reply(state, q, reply)

    def test_two_people_and_two_locations(self):
        r, state = self.ask(self.question)
        self.assertIn("под кресло", r["text"])
        r, state = self.ask("А где значок сейчас?", state)
        self.assertIn("в карман", r["text"])
        r, _ = self.ask("Куда Нина заглянет сначала?", state)
        self.assertIn("в карман", r["text"])
        r, _ = self.ask("Под кресло — ясно. Куда заглянет та, которая сама переложила значок?", state)
        self.assertIn("в карман", r["text"])
        r, _ = self.ask("Куда заглянет тот, кто сам переложил кошелёк?", state)
        self.assertNotEqual(r["intent"], "perspective")

    def test_observation_changes_belief_only_for_the_named_viewer(self):
        _, state = self.ask(self.question)
        for q, wanted in [
            ("Лев видел, как Нина переложила значок. Куда он посмотрит теперь?", "в карман"),
            ("Лев не видел, как Нина переложила значок. Куда он посмотрит теперь?", "под кресло"),
        ]:
            with self.subTest(q=q):
                r, later = self.ask(q, state)
                self.assertIn(wanted, r["text"])
                self.assertIn(wanted, self.ask("Где Лев будет искать значок?", later)[0]["text"])
        for q in ("Нина видела перестановку. Куда она заглянет теперь?",
                  "Лев видел, как Нина переложила зонт. Куда он посмотрит теперь?"):
            self.assertNotEqual(self.ask(q, state)[0]["intent"], "perspective")

    def test_unknown_observer_changed_item_and_topic_switch(self):
        r, _ = self.ask(self.question.replace(" и вышел", ""))
        self.assertIn("знает про перестановку?", r["text"])
        for q in (self.question.replace("переложила значок", "переложила компас"),
                  self.question.replace("Нина переложила", "Нина не переложила")):
            self.assertNotEqual(self.ask(q)[0]["intent"], "perspective")
        _, state = self.ask(self.question)
        _, state = self.ask("Как тебя зовут?", state)
        self.assertNotEqual(self.ask("А где значок сейчас?", state)[0]["intent"], "perspective")

    def test_reported_removal_invalidates_last_location(self):
        q = self.question.split("Куда")[0] + "Потом Нина забрала значок. Где значок сейчас?"
        reply, _ = self.ask(q)
        self.assertIn("Нина забрала значок", reply["text"])
        self.assertNotIn("в карман", reply["text"])
