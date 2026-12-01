"""Compare two described trials without attributing an effect to a confounded factor."""
from dataclasses import dataclass
import re

from .lexicon import normalize


_WORD = r"[а-я-]+"
_PLACE = rf"(?:у|на|в|во|около) {_WORD}(?: {_WORD})?"
_SWITCH = rf"(?P<mode>со?|без) (?P<object>{_WORD})"
_CONDITIONS = (
    re.compile(rf"(?P<place>{_PLACE}) {_SWITCH}"),
    re.compile(rf"{_SWITCH} (?P<place>{_PLACE})"),
)
_TRIALS = re.compile(
    r"\b(?:один|одну|одно|первый|первая|первое|первую) (?P<a>[^,.!?;]{2,100})"
    r"\s*[,;]\s*(?:а )?(?:второй|вторую|вторая|второе|другой|другую|другое)\s+"
    r"(?:[-–—]\s*)?(?P<b>[^,.!?;]{2,100})[.!?]")
_FACTOR = re.compile(rf"(?:приписать (?:разницу|результат|эффект)|считать причиной|из-за|дело в|причина в)"
                     rf" (?:именно )?({_WORD})\s*[?!.]*$")
_REPEAT = r"(?:снять|сделать|записать|проверить|провести|измерить|поставить|повторить)"
_PAIR = rf"(?:оба|обе) {_WORD}"
_REDESIGN = re.compile(rf"(?:а )?если (?:теперь )?(?:{_PAIR} {_REPEAT}|{_REPEAT} {_PAIR}) (?P<place>{_PLACE}), "
                       rf"(?:меняя|изменяя) только (?P<object>{_WORD}),? (?:что это даст|так лучше|можно сравнивать)\??")
_START = re.compile(rf"почему (?:именно )?(?:сначала|сперва) {_SWITCH}\??")
_ORDER = re.compile(r"(?:а )?(?:если (?:к концу серии |постепенно )?(?:темнеет|светлеет|"
                    r"батарея садится|аккумулятор разряжается|растет шум), )?"
                    r"(?:как (?:поменять|изменить|чередовать) порядок|в каком порядке (?:снять|записать|повторить))"
                    r"(?: во второй (?:паре|серии)| вторую пару| пробы)?\??")


def _noun_base(word):
    # Require matching inflected nouns in all three positions, including the
    # proposed cause. A shared topic alone doesn't identify the tested factor.
    for ending in ("ами", "ями", "ой", "ей", "ом", "ем", "ах", "ях", "ов", "ев", "ы", "и", "у", "ю", "а", "е", "я"):
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            return word[:-len(ending)]
    return word


def _condition(phrase):
    phrase = re.sub(r"^(?:(?:[а-я-]+ )?(?:сняли|снимали|записали|записывали|проверили|провели|"
                    r"измерили|поставили|сделали) |(?:кадр|снимок|дубль|опыт|запись|пробу|тест) )",
                    "", phrase.strip())
    for pattern in _CONDITIONS:
        match = pattern.fullmatch(phrase)
        if match:
            return match
    return None


@dataclass
class Trials:
    first_place: str
    second_place: str
    enabled: str
    disabled: str
    factor: str
    complete: bool


def _trials(text):
    trials = _TRIALS.search(text)
    if not trials:
        return None
    factor = _FACTOR.search(text[trials.end():])
    if factor is None or not text.rstrip().endswith("?"):
        return None
    phrases = [trials[group] for group in ("a", "b")]
    skipped = re.compile(r"\bне (?=сняли|снимали|записали|записывали|проверили|провели|измерили|поставили|сделали)")
    complete = not any(skipped.search(phrase) for phrase in phrases)
    left, right = (_condition(skipped.sub("", phrase)) for phrase in phrases)
    if left is None or right is None or (left["mode"] == "без") == (right["mode"] == "без"):
        return None
    if len({_noun_base(word) for word in (factor[1], left["object"], right["object"])}) != 1:
        return None
    enabled, disabled = (right, left) if left["mode"] == "без" else (left, right)
    return Trials(left["place"], right["place"], enabled["mode"] + " " + enabled["object"],
                  "без " + disabled["object"], _noun_base(factor[1]), complete)


def trial_reply(question, state):
    if len(question) > 550 or any(c in question for c in '«»"'):
        return None
    text = normalize(question.strip())
    comparison = _trials(text)
    if comparison is None:
        if state.get("last_intent") != "experiment":
            return None
        update = _REDESIGN.fullmatch(text)
        start = _START.fullmatch(text)
        order = _ORDER.fullmatch(text)
        if not (update or start or order):
            return None
        for turn in reversed(state.get("history", [])):
            if turn.get("intent") != "experiment":
                break
            comparison = _trials(normalize(turn["question"]))
            if comparison:
                break
        if comparison is None:
            return None
        if order:
            return (f"Во второй паре сначала {comparison.disabled}, потом {comparison.enabled}. "
                    "Так один вариант не будет всё время попадать на поздний замер")
        if _noun_base((start or update)["object"]) != comparison.factor:
            return None
        if start:
            return "Начинать можно с любого из двух вариантов"
        return (f"Так лучше: место одно, {update['place']}. Сравни вариант {comparison.enabled} и вариант "
                f"{comparison.disabled}. Я бы повторил пару раз, чтобы проверить, сохранится ли разница")
    if not comparison.complete:
        return "Одной из проб нет, так что сравнить результаты пока не получится"
    if comparison.first_place == comparison.second_place:
        return (f"Место то же. Если остальное тоже одинаково, варианты {comparison.enabled} и "
                f"{comparison.disabled} можно сравнить. Ещё бы проверить, повторяется ли результат")
    return (f"Пока неясно: {comparison.first_place} и {comparison.second_place} условия разные. "
            f"Я бы повторил в одном месте, сначала {comparison.enabled}, потом {comparison.disabled}")
