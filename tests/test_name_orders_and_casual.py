from pathlib import Path
import unittest

from arena.casual import REPLIES, casual_reply, classify
from arena.data import ensure_demo_database
from arena.engine import generate
from arena.introductions import parse_introduction
from arena.models import apply_reply, initial_state


ROOT = Path(__file__).resolve().parents[1]


class Dialogue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = ensure_demo_database()
        cls.corpus = ROOT / "data/dialogue-combined-5350-v2.sqlite3"

    def say(self, text, state):
        reply = generate(text, state, self.db, corpus_path=self.corpus)
        return reply, apply_reply(state, text, reply)


class NameWordOrderChecks(Dialogue):
    def test_every_word_order_is_remembered_and_recalled(self):
        # Invented spellings: the parser must not depend on a list of names.
        for name in ("Дана", "Эллиор", "Өркен"):
            for phrase in ("меня {} зовут", "{} меня зовут", "меня зовут {}", "зовут меня {}",
                           "я {}", "моё имя {}", "привет, меня {} зовут",
                           "Кстати меня {} зовут если что"):
                text = phrase.format(name)
                with self.subTest(text=text):
                    reply, state = self.say(text, initial_state())
                    self.assertEqual(state["user_name"], name)
                    self.assertIn(name, reply["text"])
                    for question in ("так как меня зовут", "а моё имя?"):
                        self.assertEqual(self.say(question, state)[0]["text"], f"Кнш, {name} же")

    def test_corrections_replace_the_name(self):
        _, state = self.say("меня зовут Дина", initial_state())
        for text, name in (("Нет, меня Вера зовут", "Вера"), ("не Вера, а Алия", "Алия"),
                           ("Да нет, меня зовут Аружан", "Аружан"),
                           ("Неправильно, меня зовут Тимур", "Тимур"),
                           ("я же сказал, меня зовут Ерлан", "Ерлан"),
                           ("Нет же, меня Мадина зовут", "Мадина"),
                           ("меня не Мадина зовут, а Сабина", "Сабина")):
            with self.subTest(text=text):
                _, state = self.say(text, state)
                self.assertEqual(state["user_name"], name)
                self.assertEqual(self.say("так как меня зовут", state)[0]["text"], f"Кнш, {name} же")

    def test_ordinary_words_are_not_names(self):
        _, state = self.say("меня зовут Дана", initial_state())
        for text in ("я устал", "меня все зовут гулять", "Все меня зовут гулять",
                     "меня зовут на день рождения", "меня друзья зовут", "меня зовут друзья",
                     "меня мама зовут", "меня гулять зовут", "меня в кино зовут",
                     "меня опять зовут играть", "меня Саша зовут гулять", "меня замуж зовут",
                     "меня зовут иначе", "нет, меня зовут по-другому", "моё имя какое",
                     "как меня все зовут", "меня Дина зовут?", "не Петя, а Вася", "я пошутил", "Я говорил, какой цвет люблю?",
                     "я купил, а он не работает"):
            with self.subTest(text=text):
                self.assertIsNone(parse_introduction(text, "Дана"))
                self.assertEqual(self.say(text, state)[1]["user_name"], "Дана")


class CasualReserveChecks(Dialogue):
    def test_reply_kind_follows_the_turn(self):
        for text, kind in (("Сколько весит синий кит", "question"), ("Ты летал на дирижабле?", "question"),
                           ("Спой что-нибудь", "request"), ("Я вчера красил забор", "about_self"),
                           ("Ура, мне подарили велосипед", "good_news"),
                           ("Я выиграл, представляешь?", "good_news"),
                           ("У меня сломался чайник", "bad_news"), ("Не получилось записаться", "bad_news"),
                           ("Фиолетовый вторник", "unclear"), ("да", "short_answer"),
                           ("Не хочу больше жить", "crisis")):
            with self.subTest(text=text):
                self.assertEqual(classify(text), kind)

    def test_variants_do_not_repeat_in_a_row_and_stay_fallback(self):
        state, texts = initial_state(), []
        for _ in range(6):
            reply, state = self.say("Фиолетовый вторник", state)
            self.assertTrue(reply["fallback"])
            self.assertIsNone(state["last_topic"])
            texts.append(reply["text"])
        self.assertTrue(all(a != b for a, b in zip(texts, texts[1:])), texts)
        self.assertEqual(len(set(texts)), len(REPLIES["unclear"]))

    def test_every_line_follows_the_answer_style(self):
        for kind, lines in REPLIES.items():
            for line in lines:
                with self.subTest(kind=kind, line=line):
                    self.assertLessEqual(len(line), 300)
                    self.assertFalse(line.endswith("."))
                    self.assertNotRegex(line, "[—–]|--")
        self.assertEqual(casual_reply("Спой", initial_state())[1], REPLIES["request"][0])


if __name__ == "__main__":
    unittest.main()
