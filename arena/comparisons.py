import re


_WORDS = r"[а-я-]+(?: [а-я-]+){0,5}?"
_LEFT, _RIGHT = rf"(?P<left>{_WORDS})", rf"(?P<right>{_WORDS})"
_MORE = (r"(?:что |какой вариант )?(?:(?:бы )?ты (?:бы )?)?"
         r"(?:выберешь|выбрал(?:а)?(?: бы)?|предпочитаешь|предпочтешь|возьмешь|"
         r"(?:больше )?любишь(?: больше)?)|что (?:тебе )?(?:больше нравится|нравится больше|ближе|приятнее)|"
         r"выбери(?: одно)?|какой (?:из них |вариант )?(?:берешь|выберешь)")
_LESS = (r"что (?:тебе )?(?:меньше нравится|нравится меньше)|"
         r"что (?:ты )?(?:меньше любишь|любишь меньше)")
_DIRECTION = rf"(?P<direction>{_LESS}|{_MORE})"
_CHOICE_FRAMES = (
    re.compile(rf"(?:{_DIRECTION}\s*[:,]?\s+)?{_LEFT} или {_RIGHT}"),
    re.compile(rf"{_LEFT} или {_RIGHT}\s*[,.?:]\s*{_DIRECTION}"),
    re.compile(rf"(?:ты )?{_LEFT} или {_RIGHT} (?P<direction>больше любишь|меньше любишь|предпочитаешь)"),
    re.compile(rf"(?:если выбирать )?между {_LEFT} и {_RIGHT}\s*,?\s+{_DIRECTION}"),
    re.compile(rf"{_DIRECTION} (?:между|из двух вариантов:?) {_LEFT} и {_RIGHT}"),
)
_DEFINITIONS = (
    re.compile(rf"чем {_LEFT} отличается от {_RIGHT}"),
    re.compile(rf"(?:в чем (?:разница|отличие) между|сравни) {_LEFT} и {_RIGHT}"),
)
_WHY = re.compile(r"(?:\s*[,?]\s*|\s+)(?:и |а )?(?:почему(?: именно)?|объясни почему)$")
_TIME_SETTING = re.compile(r"^до [а-я-]+(?: [а-я-]+)? (?:остал(?:ось|ся|ась) )?"
                           r"(?:\d{1,3}|[а-я]+(?: [а-я]+)?) (?:минут[ауы]?|час(?:а|ов)?)\.\s+")
_OPTIONS_INTRO = re.compile(r"^(?:(?:сравниваем|назову|есть) (?:только )?)?два варианта:\s*")
# A compatible verb is part of an option: opening a book and opening a café
# are different activities, even when both nouns occur in the lexicon.
_ACTIONS = {
    "включить": ("listen", "включу"), "послушать": ("listen", "послушаю"),
    "открыть": ("book", "открою"), "почитать": ("book", "почитаю"),
    "выпить": ("drink", "выпью"), "съесть": ("food", "съем"),
}


def _choice_slot(text, lexicon):
    key = lexicon.resolve_form(text)
    if key:
        return key, None
    verb, _, noun = text.partition(" ")
    key = lexicon.resolve_form(noun)
    if key and verb in _ACTIONS:
        category, future = _ACTIONS[verb]
        if key == category or key in lexicon.groups.get(category, ()):
            return key, future
    return None, None


def _pair(match, lexicon):
    left, right = (lexicon.resolve_form(word) for word in match.group("left", "right"))
    return (left, right) if left and right and left != right else None


def _definition_reply(lexicon, left, right):
    names = [lexicon.noun(key, "lemma") for key in (left, right)]
    definitions = [lexicon.concepts[key].get("definition") for key in (left, right)]
    if not all(definitions):
        return None
    a, b = (value[:1].lower() + value[1:].rstrip(".") for value in definitions)
    if a == b:
        return f"У них есть кое-что общее: {a}. А в каком смысле сравниваем?"
    if a.startswith("напиток из ") and b.startswith("напиток из "):
        x, y = (lexicon.noun(key) for key in (left, right))
        return (f"{x[:1].upper() + x[1:]} делают из {a.removeprefix('напиток из ')}, "
                f"а {y} из {b.removeprefix('напиток из ')}.")
    return f"Если коротко, «{names[0]}» означает {a}, а «{names[1]}» означает {b}."


def explain_preference(text, lexicon, state):
    key = state.get("last_topic")
    if state.get("last_intent") not in ("preference", "choice", "reason") or key not in lexicon.concepts:
        return None
    q = text.strip(" .?!").removeprefix("а ")
    match = re.fullmatch(r"(?:что (?:именно )?(?:тебе )?в (нем|ней|них|этом) (?:тебе )?(не )?нравится|"
                         r"за что (?:именно )?ты (его|ее|их|это) (не )?любишь)", q)
    if not match:
        return None
    pronoun = match[1] or match[3]
    gender = lexicon.concepts[key].get("gender")
    compatible = {"нем": ("m", "n"), "его": ("m", "n"), "ней": ("f",), "ее": ("f",),
                  "них": ("pl",), "их": ("pl",)}
    if pronoun in compatible and gender not in compatible[pronoun]:
        return None
    fact = lexicon.fact("likes", key)
    if not fact or not fact["reason"]:
        return None
    parts = [fact["reason"]]
    if bool(match[2] or match[4]) != (fact["value"] < 0):
        stance = "Мне как раз по душе " if fact["value"] > 0 else "Я не очень люблю "
        parts.insert(0, stance + lexicon.noun(key, "lemma" if fact["value"] > 0 else "acc") + ".")
    return parts, "reason", key, [fact["id"]]


def compare_options(text, lexicon, rng):
    """Return (parts, intent, topic, fact IDs) for a fully resolved comparison."""
    text = text.strip(" ?!.")
    if text.startswith("а "):
        text = text[2:]
    for frame in _DEFINITIONS:
        match = frame.fullmatch(text)
        if match and (pair := _pair(match, lexicon)):
            answer = _definition_reply(lexicon, *pair)
            if answer:
                return [answer], "comparison", None, []

    text = _OPTIONS_INTRO.sub("", _TIME_SETTING.sub("", text, count=1), count=1)
    why = _WHY.search(text)
    if why:
        text = text[:why.start()].rstrip(" ,?")
    for frame in _CHOICE_FRAMES:
        match = frame.fullmatch(text)
        if not match:
            continue
        slots = dict(_choice_slot(word, lexicon) for word in match.group("left", "right"))
        if None in slots or len(slots) != 2:
            continue
        facts = [lexicon.fact("likes", key) for key in slots]
        if not all(facts):
            return None
        less = "меньше" in (match["direction"] or "")
        if facts[0]["value"] == facts[1]["value"]:
            names = [lexicon.noun(key) for key in slots]
            if facts[0]["value"] > 0:
                line = f"Я одинаково люблю и {names[0]}, и {names[1]}."
            else:
                line = "Если выбирать между этими двумя, явного фаворита у меня нет."
            parts = [line]
            if why:
                parts.extend(dict.fromkeys(fact["reason"] for fact in facts if fact["reason"]))
            return parts, "choice", None, [fact["id"] for fact in facts]
        best = (min if less else max)(facts, key=lambda fact: fact["value"])
        key = best["object"]
        if less:
            lead = "Из этих двух я меньше люблю "
        elif best["value"] <= 0:
            lead = "Особо не тянет ни к одному, но если выбирать, я бы взял "
        else:
            lead = rng.choice(("Я бы выбрал ", "Пожалуй, выберу "))
        parts = [lead + lexicon.noun(key) + "."]
        if slots[key] and not less and best["value"] > 0:
            parts = [slots[key].capitalize() + " " + lexicon.noun(key) + "."]
        if why and best["reason"]:
            parts.append(best["reason"])
        return parts, "choice", key, [best["id"]]
    return None
