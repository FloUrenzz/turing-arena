"""Compose short everyday scenes from concepts in the active SQLite lexicon."""

import re


_REQUEST = re.compile(
    r"(?:составь|придумай|напиши) (?:(?:одно |короткое |обычное )?предложение|"
    r"(?:одну |короткую |обычную )?фразу) "
    r"(?:со? словами?|со? словом|из слов|используя слова?)\s*[:,]?\s*(.+)", re.I)
_ACTION_BY_GROUP = {
    "animal": (5, "останавливаюсь погладить {}", "успеваю покормить {}"),
    "drink": (1, "наливаю себе {}", "ставлю на стол {}"),
    "food": (2, "достаю из холодильника {}", "оставляю себе на завтрак {}"),
    "clothing": (4, "наконец нахожу {}", "ищу по всей квартире {}"),
    "listen": (3, "включаю {}", "ставлю потише {}"),
    "location": (6, "планирую поездку в {}", "думаю про поездку в {}"),
}
_ACTION_BY_CONCEPT = {
    "book": (3, "беру с полки {}", "достаю из рюкзака {}"),
    "walk": (6, "планирую {}", "откладываю {} до вечера"),
    "programming": (6, "оставляю {} на вечер", "откладываю {} до завтра"),
}


def make_sentence(question, lexicon, rng):
    match = _REQUEST.fullmatch(question.strip().rstrip(".?!").strip())
    if not match:
        return None
    slots = re.split(r"\s*,\s*(?:и\s+)?|\s+и\s+", match[1])
    if not 1 <= len(slots) <= 3:
        return None
    concepts = []
    for slot in slots:
        if len(slot) >= 2 and (slot[0], slot[-1]) in (("«", "»"), ('"', '"'), ("'", "'")):
            slot = slot[1:-1]
        key = lexicon.resolve_form(slot)
        if key is None or key in concepts:
            return None
        concepts.append(key)

    weather, seasons, actions = [], [], {}
    for key in concepts:
        if key in lexicon.groups.get("weather", ()):
            weather.append(lexicon.noun(key, "lemma"))
        elif key in lexicon.groups.get("season", ()):
            seasons.append(lexicon.noun(key, "lemma"))
        else:
            action = _ACTION_BY_CONCEPT.get(key) or next(
                (frame for group, frame in _ACTION_BY_GROUP.items() if key in lexicon.groups.get(group, ())), None)
            if action is None:
                return None
            actions.setdefault(action, []).append(lexicon.noun(key))
    verbs = [rng.choice(frame[1:]).format(_list(nouns)) for frame, nouns in
             sorted(actions.items(), key=lambda item: item[0][0])]
    if not verbs:
        verbs = ["ещё минуту стою у окна перед выходом"]
    setting = ["за окном " + _list(weather)] if weather else []
    if len(seasons) == 1:
        setting.insert(0, "наступает " + seasons[0])
    lead = "Когда " + _list(setting) + ", я " if setting else rng.choice(("Перед выходом я ", "Утром я "))
    if len(seasons) > 1:
        lead = "Неважно, " + _list(seasons, "или") + " на дворе: " + (lead.lower() if weather else "я ")
    sentence = lead + _list(verbs)
    if len(sentence.encode("utf-16-le")) // 2 > 300:
        return None
    return sentence


def _list(words, conjunction="и"):
    if len(words) == 1:
        return words[0]
    return ", ".join(words[:-1]) + " " + conjunction + " " + words[-1]
