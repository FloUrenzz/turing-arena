import unittest

from arena.data import ensure_demo_database
from arena.engine import generate
from arena.facts import FACTS_PATH, fact_reply
from arena.models import initial_state

import json


class FactChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = ensure_demo_database()
        cls.data = json.loads(FACTS_PATH.read_text(encoding="utf-8"))

    def say(self, text):
        return generate(text, initial_state(), self.db)

    def test_capitals_and_wrong_premises(self):
        for text, answer in (
                ("столица Австралии это Сидней да?", "Нет, столица Австралии Канберра"),
                ("какая столица Франции?", "Столица Франции Париж"),
                ("столица Франции Париж?", "Да, столица Франции Париж"),
                ("а столица США это Нью-Йорк", "Нет, столица США Вашингтон"),
                ("столица Японии не Киото?", "Столица Японии Токио"),
                ("чья столица Канберра", "Канберра столица Австралии"),
                ("столица Алжира", "Столица Алжира Алжир")):
            with self.subTest(text=text):
                self.assertEqual(self.say(text)["text"], answer)

    def test_kazakhstan_translation_and_changing_facts(self):
        for text, part in (
                ("кто президент Казахстана", "Токаев"), ("какая валюта в Казахстане", "тенге"),
                ("самый большой город Казахстана", "Алматы"), ("с кем граничит Казахстан", "Узбекистаном"),
                ("переведи на английский слово снег", "snow"), ("как будет спасибо на английском?", "thank you"),
                ("переведи snow", "снег"), ("переведи на английский квазар", "проверь"),
                ("кто президент США", "проверь")):
            with self.subTest(text=text):
                reply = self.say(text)
                self.assertIn(part, reply["text"])
                self.assertFalse(reply["fallback"])

    def test_every_country_is_found_by_its_genitive(self):
        for country in self.data["countries"]:
            form = country["forms"][1] if len(country["forms"]) > 1 else country["forms"][0]
            with self.subTest(form=form):
                self.assertIsNotNone(fact_reply("столица " + form))

    def test_other_requests_are_left_alone(self):
        for text in ("что посмотреть в столице Италии", "я говорю по английски",
                     "как подготовиться к экзамену по английскому", "мы гуляли по столице Франции",
                     "столица Франции и Италии", "Друг переехал в столицу, что ему подарить?",
                     "Переверни слово «столица»", "Что ты знаешь про Казахстан?"):
            with self.subTest(text=text):
                self.assertIsNone(fact_reply(text))


if __name__ == "__main__":
    unittest.main()
