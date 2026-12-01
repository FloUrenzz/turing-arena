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


def _trials(text):
    trials = _TRIALS.search(text)
    if not trials:
        return None
    factor = _FACTOR.search(text[trials.end():])
    if factor is None or not text.rstrip().endswith("?"):
        return None
    left, right = (_condition(trials[group]) for group in ("a", "b"))
    if left is None or right is None or (left["mode"] == "без") == (right["mode"] == "без"):
        return None
    if len({_noun_base(word) for word in (factor[1], left["object"], right["object"])}) != 1:
        return None
    enabled, disabled = (right, left) if left["mode"] == "без" else (left, right)
    return Trials(left["place"], right["place"], enabled["mode"] + " " + enabled["object"],
                  "без " + disabled["object"], _noun_base(factor[1]))


def trial_reply(question, state):
    if len(question) > 550 or any(c in question for c in '«»"'):
        return None
    text = normalize(question.strip())
    comparison = _trials(text)
    if comparison is None:
        update = _REDESIGN.fullmatch(text)
        if not update or state.get("last_intent") != "experiment":
            return None
        for turn in reversed(state.get("history", [])):
            if turn.get("intent") != "experiment":
                break
            comparison = _trials(normalize(turn["question"]))
            if comparison:
                break
        if comparison is None or _noun_base(update["object"]) != comparison.factor:
            return None
        return (f"Так лучше: место одно, {update['place']}. Сравни вариант {comparison.enabled} и вариант "
                f"{comparison.disabled}. Я бы повторил пару раз, чтобы проверить, сохранится ли разница")
    if comparison.first_place == comparison.second_place:
        return (f"Место то же. Если остальное тоже одинаково, варианты {comparison.enabled} и "
                f"{comparison.disabled} можно сравнить. Ещё бы проверить, повторяется ли результат")
    return (f"Пока неясно: {comparison.first_place} и {comparison.second_place} условия разные. "
            f"Я бы повторил в одном месте, сначала {comparison.enabled}, потом {comparison.disabled}")
