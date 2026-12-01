import shutil
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from arena.data import ensure_demo_database
from arena.engine import generate
from arena.models import apply_reply, initial_state


def normalized(text):
    return text.casefold().replace("ё", "е").rstrip(".!?")


class GroundedChoicesTests(unittest.TestCase):
    def test_pronoun_reason_requires_a_matching_recent_preference(self):
        q = "Любишь музыку?"
        state = apply_reply(initial_state(), q, self.ask(q))
        reply = generate("Что именно в ней тебе нравится?", state, self.demo)
        self.assertEqual(reply["facts"], ["likes_music"])
        self.assertIn("отвлечься", reply["text"])
        self.assertNotIn("likes_music", generate("Что именно в нём тебе нравится?", state, self.demo)["facts"])
        q = "Как тебя зовут?"
        state = apply_reply(state, q, generate(q, state, self.demo))
        self.assertNotIn("likes_music", generate("За что ты её любишь?", state, self.demo)["facts"])

    @classmethod
    def setUpClass(cls):
        cls.demo = ensure_demo_database()

    def ask(self, question, db=None):
        return generate(question, initial_state(), db or self.demo, seed=42)

    def assert_choice(self, reply, topic, fact, noun, reason=None):
        self.assertEqual(reply["topic"], topic, reply["text"])
        self.assertIn(fact, reply["facts"])
        self.assertRegex(normalized(reply["text"]), rf"\b{noun}\b")
        if reason is not None:
            self.assertIn(normalized(reason), normalized(reply["text"]))

    def test_preferred_drink_with_reason(self):
        with closing(sqlite3.connect(self.demo.as_uri() + "?mode=ro", uri=True)) as db:
            reason, = db.execute("SELECT reason FROM facts WHERE id='likes_tea'").fetchone()
        reply = self.ask("Что выберешь: кофе или чай и почему?")
        self.assert_choice(reply, "tea", "likes_tea", "чай", reason)

    def test_less_preferred_drink(self):
        reply = self.ask("Что тебе меньше нравится: чай или кофе?")
        self.assert_choice(reply, "coffee", "likes_coffee", "кофе")

    def test_timed_setting_and_action_options_preserve_both_objects(self):
        reply = self.ask("До семинара осталось десять минут. Между кофе и чаем что предпочтёшь и почему?")
        self.assert_choice(reply, "tea", "likes_tea", "чай", "С ним уютнее сидеть вечером.")
        reply = self.ask("Назову два варианта: выпить чай или открыть книгу. Какой из них берёшь?")
        self.assertIn("выпью чай", reply["text"].lower())
        for unsupported in ("Открыть чай или открыть книгу. Какой берёшь?",
                            "Чай запрещён. Если выбирать между кофе и чаем, что предпочтёшь?"):
            self.assertNotIn("likes_tea", self.ask(unsupported)["facts"])

    def test_comparison_uses_both_definitions(self):
        reply = self.ask("Чем чай отличается от кофе?")
        for ingredient in ("чайных листьев", "кофейных зерен"):
            with self.subTest(ingredient=ingredient):
                self.assertIn(ingredient, normalized(reply["text"]))

    def test_unrelated_or_unresolved_choices(self):
        for question in ("Что дороже: чай или кофе?",
                         "Что выберешь: чай с укропом или кофе?",
                         "Что мой брат выберет: чай или кофе?"):
            with self.subTest(question=question):
                reply = self.ask(question)
                self.assertFalse({"likes_tea", "likes_coffee"}.intersection(reply["facts"]), reply)

    def test_choice_tracks_database_ratings_reasons_and_accusative(self):
        question = "Что выберешь: свирелька или калимба и почему?"
        with TemporaryDirectory() as folder:
            path = Path(folder) / "choices.sqlite3"
            shutil.copyfile(self.demo, path)
            with closing(sqlite3.connect(path)) as db:
                db.executemany("INSERT INTO concepts(id, lemma, acc) VALUES (?, ?, ?)", [
                    ("pipe", "свирелька", "свирельку"), ("piano", "калимба", "калимбу"),
                ])
                db.executemany("INSERT INTO forms(form, concept) VALUES (?, ?)", [
                    ("свирелька", "pipe"), ("свирельку", "pipe"),
                    ("калимба", "piano"), ("калимбу", "piano"),
                ])
                db.executemany(
                    "INSERT INTO facts(id, subject, predicate, object, value, reason) "
                    "VALUES (?, 'self', 'likes', ?, ?, ?)",
                    [("f_pipe", "pipe", 1, "Мне нравится светлый тембр."),
                     ("f_piano", "piano", 3, "Люблю негромкий звон.")],
                )
                db.commit()
                with self.subTest(winner="piano"):
                    self.assert_choice(self.ask(question, path), "piano", "f_piano",
                                       "калимбу", "Люблю негромкий звон.")

                db.execute("UPDATE facts SET value=5, reason=? WHERE id='f_pipe'",
                           ("Ее легко брать в дорогу.",))
                db.commit()
                with self.subTest(winner="pipe"):
                    self.assert_choice(self.ask(question, path), "pipe", "f_pipe",
                                       "свирельку", "Ее легко брать в дорогу.")
