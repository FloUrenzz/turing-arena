import unittest

from arena.data import ensure_demo_database
from arena.engine import generate
from arena.lexicon import Lexicon
from arena.models import apply_reply, initial_state


class AudienceRound(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = ensure_demo_database()

    def setUp(self):
        self.state = initial_state()

    def ask(self, text):
        reply = generate(text, self.state, self.db, seed=11)
        self.state = apply_reply(self.state, text, reply)
        return reply

    def test_joke_switch_and_return_to_speakers_words(self):
        self.ask("Расскажи про неловкий случай в кино.")
        a = self.ask("Придумай короткую шутку на эту тему.")
        b = self.ask("Ещё одну!")
        self.assertEqual((a["intent"], b["intent"]), ("joke", "joke"))
        self.assertEqual(a["topic"], b["topic"])
        self.assertNotEqual(a["text"], b["text"])
        self.assertEqual(self.ask("Теперь сменим тему: чай или кофе?")["topic"], "tea")
        self.assertEqual(self.ask("А у входа ты ему что ответил?")["text"], "«И вам!»")
        self.assertIn("приятного просмотра", self.ask("А он тебе там что пожелал?")["text"])
        self.assertIn("не называл", self.ask("А его имя ты там упоминал?")["text"])

    def test_quote_must_come_from_the_delivered_answer(self):
        self.ask("У тебя бывали неловкие случаи в автобусе?")
        turn = self.state["history"][0]
        turn["text"] = turn["text"].replace("«Зачёт»", "«Проезжай»")
        self.ask("Кстати, сколько букв в слове «капуста»?")
        self.assertEqual(self.ask("Что в первой истории сказал водитель?")["text"], "«Проезжай»")
        self.state["history"][0]["text"] = "Я вышел на остановке"
        missed = self.ask("Напомни, что именно сказал водитель в первом ответе?")
        self.assertIn("не вспомню", missed["text"])

    def test_choose_first_or_named_story_after_a_second_one(self):
        self.ask("Расскажи про неловкость на созвоне.")
        self.ask("Вспомни ещё один конфуз, теперь в кино.")
        self.ask("Другой вопрос: сколько будет пять плюс два?")
        self.assertEqual(self.ask("Какая надпись была в первой истории?")["text"], "«Включи звук»")
        self.assertEqual(self.ask("Вернёмся к кинозалу. Какую фразу ты там сказал?")["text"], "«И вам!»")
        self.assertEqual(self.ask("Кто поднял листок в той истории?")["text"], "Настя")

    def test_avoid_false_memories_and_topic_leaks(self):
        self.ask("Поделись неловкой историей про микрофон.")
        self.assertIn("не рассказывал", self.ask("Какого цвета был тот листок?")["text"])
        self.assertNotEqual(self.ask("Как работает микрофон?")["intent"], "anecdote_detail")
        self.assertEqual(self.ask("Помнишь, кто написал «Муму»?")["text"], "Иван Тургенев")
        self.assertEqual(self.ask("Кто автор пьесы «Ревизор»?")["text"], "Николай Гоголь")
        self.assertIn("не вспомню", self.ask("Кто написал «Лунный термос»?")["text"])
        self.assertNotEqual(self.ask("Что написано на памятнике?")["intent"], "anecdote_detail")
        self.assertEqual(self.ask("Ладно, к географии. Байкал всё-таки озеро или море?")["intent"], "geography")
        self.assertNotEqual(self.ask("Кто изобрёл микрофон?")["intent"], "anecdote_detail")
        self.assertNotEqual(self.ask("Не пошути, а объясни, что такое ирония")["intent"], "joke")
        self.assertEqual(self.ask("Назови последнюю букву в слове «пошути».")["text"], "и")
        self.assertNotEqual(self.ask("У тебя есть совет, что делать, если другу неловко?")["intent"], "anecdote")
        self.assertNotEqual(self.ask("Теперь пошути про автобус")["topic"], "anecdote_call")

    def test_data_fragments_are_audible_and_fit_in_the_stage_limit(self):
        episodes = [r for r in Lexicon(self.db).knowledge.values() if r["topic"] == "awkward_story"]
        self.assertGreaterEqual(len(episodes), 3)
        for record in episodes:
            told = " ".join(record["clauses"])
            for fragment in record["attributes"]["details"].values():
                self.assertIn(fragment.casefold(), told.casefold())
            for text in [told, *record["attributes"]["jokes"]]:
                self.assertLessEqual(len(text.encode("utf-16-le")) // 2, 300)
