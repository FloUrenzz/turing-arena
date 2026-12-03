"""Простые устойчивые факты из data/facts.json: столицы, Казахстан, слова по-английски.

Отвечает только когда узнана вся реплика, чтобы не перехватывать рассказы и
вопросы с другими условиями. Об изменчивом (должности) советует проверить.
"""
from functools import lru_cache
import json
from pathlib import Path
import re

FACTS_PATH = Path(__file__).resolve().parents[1] / "data" / "facts.json"

_CAPITAL_FILLERS = set(
    "а и ну скажи подскажи знаешь ты какая какой что какое как называется город это же ведь да нет не правда "
    "верно ли разве страны у государства или кстати слушай почему является там сейчас главный назови напомни "
    "пожалуйста мне который так точно вроде получается".split())
_KZ_FILLERS = set(
    "а и ну скажи подскажи знаешь ты какая какой какие какое кто сейчас в у это же есть называется действующий "
    "нынешний республики республика страны стране назови напомни пожалуйста там кстати слушай".split())
_KZ_WORD = re.compile(r"\b(?:казахстан\w*|рк)\b")
_OFFICE = re.compile(
    r"(?:(?:а|и|ну|скажи|подскажи|слушай|кстати|знаешь) )*(?:кто (?:сейчас )?(?:нынешний )?"
    r"(?:президент|премьер(?: министр)?|мэр|аким|король|канцлер)(?: \w+){0,3})")
_NOT_ASKED_CITIES = {"ла пас", "коломбо", "малабо", "нусантара", "астана", "астане"}
_EN_MARK = re.compile(r"\b(?:по английски|на английский|на английском)(?: язык\w*)?\b")
_EN_VERB = re.compile(r"\b(?:переведи|переведите|перевести|перевод|как переводится|как будет|как сказать|"
                      r"как по английски|как на английском)\b")
_EN_NOISE = re.compile(r"\b(?:переведите|переведи|перевести|перевод|переводится|как|будет|сказать|по английски|"
                       r"на английский|на английском|на русский|по русски|что значит|язык\w*|слова|слово|фразу|"
                       r"фраза|мне|пожалуйста|а|и|ну|ты|знаешь|скажи|подскажи|можешь|что)\b")


def _plain(text):
    text = text.casefold().replace("ё", "е")
    return " ".join(re.sub(r"[^\w\s]|_", " ", text).split())


@lru_cache(maxsize=1)
def _load(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    forms = sorted(((_plain(form), country) for country in data["countries"] for form in country["forms"]),
                   key=lambda pair: -len(pair[0]))
    cities = {_plain(form): variants[0] for variants in data["other_cities"] for form in variants}
    owners = {}
    for country in data["countries"]:
        for capital in country["capital"]:
            cities[_plain(capital)] = capital
            owners.setdefault(_plain(capital), country)
    reverse = {}
    for russian, english in data["english"].items():
        for word in english:
            reverse.setdefault(word.casefold(), russian)
    english = {_plain(russian): (russian, words) for russian, words in data["english"].items()}
    return data, forms, cities, owners, english, reverse


def _take(text, phrase):
    """Вырезать фразу по границам слов; None, если её нет."""
    rest, count = re.subn(rf"(?<!\w){re.escape(phrase)}(?!\w)", " ", text, count=1)
    return " ".join(rest.split()) if count else None


def _genitive(country):
    # У несклоняемых («Чили», «Перу») записана одна форма.
    return country["forms"][:2][-1]


def _result(rule, text):
    return {"text": text, "topic": "facts:" + rule}


def _capital(text, forms, cities, owners):
    if not re.search(r"\bстолиц\w*", text):
        return None
    rest, country = text, None
    for form, candidate in forms:
        cut = _take(rest, form)
        # «Алжир» и «Тунис» это и страна, и город: второе вхождение остаётся городом.
        if cut is not None:
            if country is not None and country is not candidate:
                return None
            if country is None:
                rest, country = cut, candidate
    claimed = []
    for form in sorted(cities, key=len, reverse=True):
        cut = _take(rest, form)
        if cut is not None:
            claimed.append(form)
            rest = cut
    words = [word for word in rest.split() if not word.startswith("столиц")]
    if country is None:
        asks_owner = re.search(r"\b(?:чья|чего|какой страны|какого государства)\b", text)
        if len(claimed) != 1:
            return None
        form = claimed[0]
        extra = [word for word in words if word not in _CAPITAL_FILLERS | {"чья", "чего", "страны", "государства"}]
        if extra:
            return None
        if form in owners and asks_owner:
            owner = owners[form]
            return _result("capital_owner", owner.get("answer") or f"{cities[form]} столица {_genitive(owner)}")
        if form not in owners and not asks_owner and form not in _NOT_ASKED_CITIES and "не" not in words:
            return _result("not_capital", f"Нет, {cities[form]} не столица страны, хотя город большой")
        return None
    if len(claimed) > 1 or any(word not in _CAPITAL_FILLERS for word in words):
        return None
    right = {_plain(capital) for capital in country["capital"]}
    answer = country.get("answer") or f"Столица {_genitive(country)} {country['capital'][0]}"
    if claimed and "не" not in words:
        if claimed[0] not in right:
            answer = "Нет. " + answer if country.get("answer") else "Нет, с" + answer[1:]
        elif not country.get("answer"):
            answer = "Да, с" + answer[1:]
    return _result("capital", answer)


def _kazakhstan(text, data):
    if _KZ_WORD.search(text):
        rest = " ".join(word for word in _KZ_WORD.sub(" ", text).split() if word not in _KZ_FILLERS)
        for rule, pattern, answer in data["kazakhstan"]:
            if re.fullmatch(pattern, rest):
                return _result("kz_" + rule, answer)
    core = re.sub(r"^(?:(?:а|и|ну|скажи|подскажи|слушай|кстати|знаешь) )+", "", text)
    for rule, pattern, answer in data["general"]:
        if re.fullmatch(pattern, core):
            return _result(rule, answer)
    return None


def _translation(question, text, english, reverse):
    marked = bool(_EN_MARK.search(text))
    verb = bool(_EN_VERB.search(text))
    latin = re.fullmatch(r"(?:(?:а|и|ну) )?(?:переведи|переведите|как переводится|что значит|что означает)"
                         r"(?: (?:на русский|по русски|слово))* ([a-z]+(?: [a-z]+){0,2})(?: (?:на русский|по русски))?", text)
    if latin:
        word = latin[1]
        if word in reverse:
            return _result("from_english", f"{word.capitalize()} по-русски {reverse[word]}")
        return None
    if not marked:
        return None
    phrase = " ".join(_EN_NOISE.sub(" ", text).split())
    if phrase in english:
        russian, words = english[phrase]
        return _result("to_english", f"{russian[0].upper() + russian[1:]} по-английски {' или '.join(words)}")
    if not verb or re.search(r"\b(?:на казахский|по казахски|с английского)\b", text):
        return None
    if not phrase:
        return _result("translation_empty", "Какое слово перевести?")
    if len(phrase.split()) > 2:
        return _result("translation_long", "Целое предложение лучше проверить в переводчике. Отдельное слово подскажу")
    return _result("translation_unknown", "Этого слова у меня в словарике нет, лучше проверь в переводчике")


def fact_reply(question, path=FACTS_PATH):
    """Вернуть {text, topic} или None."""
    if not isinstance(question, str) or len(question) > 160 or "\n" in question:
        return None
    text = _plain(question)
    if not text:
        return None
    data, forms, cities, owners, english, reverse = _load(str(path))
    translated = _translation(question, text, english, reverse)
    if translated:
        return translated
    found = _capital(text, forms, cities, owners) or _kazakhstan(text, data)
    if found:
        return found
    if _OFFICE.fullmatch(text):
        return _result("office", "Должности меняются, точно не скажу. Лучше проверь в свежих новостях")
    return None
