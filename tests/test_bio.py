import unittest

from arena import bio
from arena.data import ensure_demo_database
from arena.engine import generate
from arena.models import apply_reply, initial_state


class BiographyChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = ensure_demo_database()

    def talk(self, *questions):
        state, answers = initial_state(), []
        for question in questions:
            reply = generate(question, state, self.db)
            answers.append(reply["text"])
            state = apply_reply(state, question, reply)
        return answers

    def test_questions_about_the_biography(self):
        expected = {
            "Как тебя зовут?": "Ержан",
            "расскажи о себе": "Ержан, мне 19",
            "тебя зовут Саша?": "Не, я Ержан",
            "а сколько тебе лет?": "19",
            "ты откуда?": "из Астаны",
            "где ты учишься?": "Esil University",
            "на кого ты учишься?": "ВТиПО",
            "какая у тебя специальность": "ВТиПО",
            "что такое ВТиПО?": "программное обеспечение",
            "на каком ты курсе?": "втором",
            "ты на гранте?": "Платно",
            "на каком языке программируешь?": "Python",
            "у тебя есть брат или сестра?": "один",
            "есть домашние животные?": "Пушок",
            "как зовут твоего кота?": "Пушок",
            "чем увлекаешься?": "видеоигры",
            "какая у тебя любимая игра?": "Dota",
            "ты любишь кофе?": "Да",
            "ты часто опаздываешь?": "Не опаздываю",
            "какая у тебя мечта?": "денег",
            "кем хочешь стать?": "Разработчиком",
            "у тебя есть лучший друг?": "кинул",
            "расскажи о своем прошлом": "Арман",
            "кто такой Арман?": "Арман",
            "Ержан, ты в каком универе?": "Esil University",
            "а ты студент какого вуза": "Esil University",
            "сколько лет тебе, Ержан?": "19",
            "ты кофе пьешь?": "кофе",
            "у тебя кот или собака?": "Пушок",
        }
        for question, fragment in expected.items():
            with self.subTest(question=question):
                self.assertIn(fragment, self.talk(question)[-1])

    def test_follow_ups(self):
        answers = self.talk("есть лучший друг?", "а что случилось?", "а как его звали?", "вы помирились?",
                            "ты его простил?")
        for answer, fragment in zip(answers[1:], ("показал её на конкурсе", "Арман", "не общаемся", "доверять")):
            self.assertIn(fragment, answer)
        self.assertEqual(self.talk("есть кот?", "а сколько ему лет?")[-1], "Ему два года")
        self.assertIn("Родители", self.talk("о чем ты мечтаешь?", "а зачем тебе деньги?")[-1])

    def test_user_stories_are_left_alone(self):
        for question in ("У меня есть лучший друг", "Мой друг меня кинул", "Я учусь в Esil University",
                         "Расскажи про Астану", "как зовут моего кота?", "что случилось?", "а почему?"):
            with self.subTest(question=question):
                self.assertIsNone(bio.bio_reply(question, initial_state()))

    def test_replies_follow_chat_rules(self):
        texts = [rule[2] for rule in bio.RULES] + [rule[3] for rule in bio.FOLLOWUPS]
        for text in texts:
            with self.subTest(text=text):
                self.assertLessEqual(len(text), 300)
                self.assertFalse(text.endswith("."))
                self.assertNotIn("—", text)
                self.assertNotIn("Саша", text)


if __name__ == "__main__":
    unittest.main()
