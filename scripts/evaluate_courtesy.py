"""Check that polite question openings retain a known jury answer."""
from contextlib import closing
from pathlib import Path
import random
import re
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arena.corpus import Corpus
from arena.engine import generate
from arena.models import initial_state


def main():
    data = ROOT / "data"
    corpus = Corpus(data / "dialogue-combined-5350-v2.sqlite3")
    corpus.prepare_approximate()
    openings = ("Подскажи, пожалуйста, ", "Скажи, ", "Ты не подскажешь, ",
                "Можно спросить, ", "Вот что мне интересно: ", "Слушай, объясни, ")
    uri = (data / "dialogue-jury.sqlite3").as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        prompts = [q for q, in connection.execute("SELECT prompt FROM scenarios ORDER BY id")
                   if re.match(r"(Почему|Что|Как|Где|Зачем|Чем|Когда) ", q)]
    random.Random(2327).shuffle(prompts)
    def ask(question):
        return generate(question, initial_state(), data / "demo.sqlite3", seed=0, corpus_snapshot=corpus)

    checked = matched = 0
    for prompt in prompts:
        reference = ask(prompt)
        if reference["intent"] != "corpus":
            continue
        variant = openings[checked % len(openings)] + prompt[:1].lower() + prompt[1:]
        if ask(variant)["text"] == reference["text"]:
            matched += 1
        else:
            print(variant)
        checked += 1
        if checked == 90:
            break
    print(f"Сохранён исходный ответ: {matched}/{checked}")
    return 0 if matched == checked == 90 else 1


if __name__ == "__main__":
    sys.exit(main())
