"""Прогон набора подвохов через движок бота.

Для каждого примера из examples ответ должен прийти из правила edge:<id>.
Для каждого reject_example бот не должен выбрать ту же ситуацию.

python -X utf8 scripts/evaluate_edge_cases.py [--cases PATH] [--verbose]
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from arena.corpus import Corpus  # noqa: E402
from arena.data import ensure_demo_database  # noqa: E402
from arena.engine import generate  # noqa: E402
from arena.models import initial_state  # noqa: E402


def chosen_case(reply, accept=()):
    for line in reply.get("trace", []):
        if line.startswith("edge="):
            return line[len("edge="):]
    # Ситуации, которые закрывают прежние правила движка (имя, география).
    return "accepted" if reply.get("topic") in accept else None


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=ROOT / "data" / "edge_cases.json")
    parser.add_argument("--corpus", type=Path, default=ROOT / "data" / "dialogue-combined-5350-v2.sqlite3")
    parser.add_argument("--no-corpus", action="store_true")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args(argv)
    cases = json.loads(args.cases.read_text(encoding="utf-8"))["cases"]
    db = ensure_demo_database()
    corpus = None
    if not args.no_corpus and args.corpus.is_file():
        corpus = Corpus(args.corpus)
        corpus.prepare_approximate()
    hits = wrong = missed = 0
    reject_ok = reject_bad = other = 0
    problems = []
    for case in cases:
        for text in case["examples"]:
            reply = generate(text, initial_state(), str(db), corpus_snapshot=corpus)
            got = chosen_case(reply, case.get("accept_topics", ()))
            if got == case["id"] or got == "accepted" or got in case.get("accept_ids", ()):
                hits += 1
            elif got is None:
                missed += 1
                problems.append(("MISS", case["id"], text, reply["text"]))
            else:
                wrong += 1
                problems.append(("WRONG:" + got, case["id"], text, reply["text"]))
        for text in case.get("reject_examples", []):
            reply = generate(text, initial_state(), str(db), corpus_snapshot=corpus)
            got = chosen_case(reply)
            if got == case["id"] or got in case.get("accept_ids", ()):
                reject_bad += 1
                problems.append(("FALSE+", case["id"], text, reply["text"]))
            else:
                reject_ok += 1
                if got is not None:
                    other += 1
                    problems.append(("other-edge:" + got, case["id"], text, reply["text"]))
                elif args.verbose:
                    problems.append(("reject-ok", case["id"], text, reply["text"]))
    total = hits + wrong + missed
    for kind, case_id, text, answer in problems:
        print(f"[{kind}] {case_id}: {text}\n    -> {answer}")
    print(f"\nСитуаций: {len(cases)}")
    print(f"Примеры: {hits}/{total} верно, {wrong} не та ситуация, {missed} не распознано")
    print(f"Контрпримеры: {reject_ok}/{reject_ok + reject_bad} без ложного срабатывания, {reject_bad} ложных; "
          f"другую edge-ситуацию получили {other}")
    return 0 if wrong == missed == reject_bad == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
