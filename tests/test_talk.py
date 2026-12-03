from pathlib import Path
import unittest

from arena.data import ensure_demo_database
from arena.engine import generate
from arena.models import apply_reply, initial_state
from arena.talk import FAVORITES, JOKES, RULES, clean


ROOT = Path(__file__).resolve().parents[1]


class TalkChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = ensure_demo_database()
        cls.corpus = ROOT / "data/dialogue-combined-5350-v2.sqlite3"

    def say(self, text, state=None):
        state = state or initial_state()
        reply = generate(text, state, self.db, seed=32, corpus_path=self.corpus)
        return reply, apply_reply(state, text, reply)

    def test_situations_with_slang_and_typos(self):
        for text, topic in (
                ("волнуюсь капец", "anxious"), ("воолнуюсь жесть", "anxious"), ("мне грустно", "sad"),
                ("грусно чет", "sad"), ("я так рад", "happy"), ("всю ночь не спал", "sleepy"),
                ("потому что не выспался", "sleepy"), ("не смешно", "not_funny"), ("ты тупой что ли", "rude"),
                ("отстань", "rude_stop"), ("ладно сорян", "apology"), ("ты классный", "compliment"),
                ("доброе утро", "hello"), ("пока, увидимся", "goodbye"), ("спой песню", "sing"),
                ("станцуй", "dance"), ("посоветуй что поесть", "food"), ("как расслабиться", "rest"),
                ("прикинь я сегодня на хакатоне", "hackathon"), ("а ты за кого болеешь в футболе", "football"),
                ("что думаешь про искусственный интеллект", "ai"), ("какой твой любимый фильм", "favorite_film"),
                ("расскажи анекдот", "joke"), ("мне чет скучновато", "bored"), ("я волнуюс перед защитой", "anxious"),
                ("ты что тупишь", "rude"), ("я на хакатоне щас", "hackathon"),
                ("посоветуй что нибудь приготовить на ужин", "food")):
            with self.subTest(text=text):
                reply, _ = self.say(text)
                self.assertEqual(reply["topic"], "talk:" + topic)
                self.assertFalse(reply["fallback"])

    def test_replies_follow_chat_style(self):
        lines = [line for _, _, replies in RULES for line in replies] + list(JOKES)
        lines += [line for _, answer, reason in FAVORITES.values() for line in (answer, reason)]
        for line in lines:
            with self.subTest(line=line):
                self.assertLessEqual(len(line), 300)
                self.assertFalse(line.endswith("."))
                self.assertNotRegex(line, "[—–]")

    def test_why_follows_the_favorite_thing(self):
        for question, key in (("какой твой любимый фильм", "film"), ("какая у тебя любимая еда", "food")):
            _, state = self.say(question)
            reply, _ = self.say("почему именно он" if key == "film" else "почему", state)
            self.assertEqual(reply["text"], FAVORITES[key][2])

    def test_jokes_do_not_repeat_and_story_jokes_stay(self):
        first, state = self.say("расскажи анекдот")
        second, state = self.say("ещё один", state)
        self.assertIn(first["text"], [line.rstrip(".") for line in JOKES])
        self.assertNotEqual(first["text"], second["text"])
        _, state = self.say("расскажи неловкую историю")
        self.assertEqual(self.say("расскажи анекдот", state)[0]["intent"], "joke")

    def test_stories_and_tasks_are_not_intercepted(self):
        for text in ("Мой друг не смешно пошутил на паре", "Что ответить, если назвали тупым?",
                     "Мне грустно, что экзамен перенесли на понедельник", "Переверни слово «спасибо»",
                     "Почему после дождя иногда появляется радуга? Объясни простыми словами.",
                     "Что бы ты посоветовал человеку, который впервые приехал в Астану зимой?",
                     "Друг опоздал на встречу на полчаса и извинился. Что бы ты ему ответил?"):
            with self.subTest(text=text):
                self.assertFalse((self.say(text)[0]["topic"] or "").startswith("talk:"))

    def test_clean_keeps_the_meaning_words(self):
        self.assertEqual(clean("Блин, волнуюсь капец!!!"), "волнуюсь")
        self.assertEqual(clean("не сморкаюсь"), "не сморкаюсь")


if __name__ == "__main__":
    unittest.main()
