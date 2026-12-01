import random
import shutil
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from arena.data import ensure_demo_database
from arena.engine import generate
from arena.lexicon import Lexicon
from arena.models import initial_state
from arena.sentences import make_sentence


class SentenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = ensure_demo_database()

    def test_every_requested_role_is_realized_in_one_sentence(self):
        q = "Придумай предложение со словами «дождь», «книга» и «кошка»."
        texts = {generate(q, initial_state(), self.db, seed=i)["text"] for i in range(8)}
        self.assertGreater(len(texts), 1)
        for text in texts:
            self.assertRegex(text, r"за окном дождь\b")
            self.assertRegex(text, r"\bкнигу\b")
            self.assertRegex(text, r"\bкошку\b")
            self.assertNotRegex(text, r"[.!?]")
            self.assertLessEqual(len(text.encode("utf-16-le")) // 2, 300)

    def test_feminine_phrase_request_keeps_its_word_slots(self):
        for form in ("короткую фразу", "одну фразу", "обычную фразу"):
            reply = generate(f"Напиши {form} из слов «книга» и «вода»", initial_state(), self.db)
            self.assertEqual(reply["intent"], "text")
            self.assertIn("книгу", reply["text"])
            self.assertIn("воду", reply["text"])

    def test_unknown_modified_and_duplicate_slots_are_not_silently_dropped(self):
        lexicon = Lexicon(self.db)
        for words in ("кошка и флумик", "чай без кофеина и собака", "чай и чай"):
            self.assertIsNone(make_sentence("Составь фразу из слов " + words, lexicon, random.Random(2)))

    def test_seasons_are_alternatives(self):
        text = generate("Напиши предложение со словами зима и лето", initial_state(), self.db)["text"]
        self.assertIn("зима или лето", text)

    def test_new_database_word_uses_group_and_stored_accusative(self):
        with tempfile.TemporaryDirectory() as folder:
            db = Path(folder) / "extra.sqlite3"
            shutil.copyfile(self.db, db)
            with closing(sqlite3.connect(db)) as conn:
                conn.execute("INSERT INTO concepts(id, lemma, acc) VALUES ('ferret', 'ласка', 'ласку')")
                conn.execute("INSERT INTO groups(concept, category) VALUES ('ferret', 'animal')")
                conn.commit()
            text = generate("Составь фразу из слов: ласка и вода", initial_state(), db)["text"]
            self.assertRegex(text, r"погладить ласку|покормить ласку")
            self.assertIn("воду", text)
