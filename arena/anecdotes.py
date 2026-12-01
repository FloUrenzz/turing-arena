"""Tell a persona anecdote and ground later callbacks in its delivered text."""
import re


_EMBARRASSMENT = re.compile(r"\b(?:неловк|конфуз|опозор|стыдн|сгорел от стыда|"
                            r"сквозь землю провалиться|провалиться сквозь землю)")
_TELL = re.compile(r"\b(?:расскажи|вспомни|поделись|поведай|бывало|случалось|приходилось|"
                   r"бывал ли|попадал ли|у тебя|твой|твоя|тебе бывало|когда тебе)")
_JOKE = re.compile(r"\b(?:пошути(?:шь)?|(?:можешь|сможешь) пошутить|рассмеши|состри(?:шь)?|"
                   r"(?:преврати(?:ть)?|оберни)\b[^.!?]{0,30}\bв шутку|"
                   r"(?:давай|выдай|скажи|расскажи|придумай|можно|хочу|дашь|кинь|есть)\b"
                   r"[^.!?]{0,32}\b(?:шутк[ау]|анекдот|что-нибудь смешное))\b")
_BACK = re.compile(r"\b(?:к началу|в (?:самом )?начале (?:разговора|раунда)|"
                   r"(?:перв[а-я]*|предыдущ[а-я]*|т[оау][йм]?|эт[оау][йм]?|тво[ея]й) (?:сам[а-я]* )?"
                   r"(?:истори|рассказ|ситуаци|ответ|случа)[а-я]*|ты (?:рассказывал|упоминал))\b")
_FIRST_ANSWER = re.compile(r"\b(?:перв[а-я]* ответ[а-я]*|в (?:самом )?начале (?:разговора|раунда)|к началу)\b")
_DETAILS = (
    ("unknown", r"какого цвета|какой цвет|сколько (?:ему|ей|тебе) (?:было )?лет|какого числа|какой марки"),
    ("name", r"\b(?:как (?:его |ее |их )?(?:звали|зовут)|имя|по имени)\b"),
    ("person", r"\b(?:кто|кому|кем)\b"),
    ("place", r"\bгде\b|\bв каком месте"),
    ("duration", r"\b(?:как долго|сколько (?:времени|минут)|надолго)\b"),
    ("reason", r"\b(?:почему|отчего|из-за чего|тебя смутило|что (?:именно )?смутило|что пошло не так)"),
    ("written", r"\b(?:надпис|написа|гласил)|что (?:было )?на (?:том |этом )?лист"),
    ("my_words", r"\bты\b(?: (?:ему|ей|тогда|там|сам|что|как|именно|у [а-я]+)){0,6} (?:сказал|ответил|выпалил)"),
    ("their_words", r"\b(?:сказал|ответил|пожелал)[а-я]*\b"),
    ("words", r"\b(?:дословно|слово в слово|фраз[ау]|реплик[ау]|слова|произнес[а-я]*)\b"),
    ("ending", r"чем (?:все |это )?(?:закончилось|кончилось)|что (?:было |сделал )?(?:потом|дальше)|как .*выкрутил"),
    ("item", r"\b(?:что|чем)\b[^?]{0,50}\b(?:приложил|достал|держал|показал|поднял|перепутал)|"
             r"что (?:же )?(?:это |там )?был[оа]? за|како[йюе] (?:предмет|документ|карточк)"),
)


def _matches(record, text):
    return any(re.search(r"\b" + re.escape(hook), text) for hook in record["attributes"]["hooks"])


def _mentioned(turn, record, text):
    details = record["attributes"]["details"]
    place = " ".join(details.get("place", "").split()[:2])
    # A visible detail can point back even when it isn't a topic tag, e.g. «у входа».
    return _matches(record, text) or any(
        len(part) >= 5 and part.casefold() in text and part.casefold() in turn["text"].casefold()
        for part in (*details.values(), place))


def _callback(text, state, episodes):
    history = state.get("history", [])
    stories = [t for t in history if t["intent"] == "anecdote" and t["topic"] in episodes]
    if not stories:
        return None
    if _FIRST_ANSWER.search(text):
        # Beyond the history window its oldest entry is no longer the first answer.
        if state.get("turn", 0) != len(history) or history[0] != stories[0]:
            return None
        return stories[0]
    if re.search(r"\bперв[а-я]* (?:истори|случа|рассказ)", text):
        return stories[0]
    for turn in reversed(stories):
        if _mentioned(turn, episodes[turn["topic"]], text):
            return turn
    active = state.get("last_topic")
    if active in episodes:
        return next((t for t in reversed(stories) if t["topic"] == active), None)
    if _BACK.search(text):
        return stories[-1]
    if len(stories) == 1 and re.search(r"\b(?:ты ему|ты ей|на том|в том|из того)\b", text):
        return stories[0]
    return None


def _detail(text, turn, record):
    delivered = turn["text"]
    for key, pattern in _DETAILS:
        if re.search(pattern, text):
            fragment = record["attributes"]["details"].get(key)
            if fragment and fragment.startswith("«"):
                # Keep the speaker or sign attached to its quote. The words
                # themselves come from what the audience was actually shown.
                for clause in record["clauses"]:
                    if fragment not in clause:
                        continue
                    lead = clause.partition(fragment)[0]
                    found = re.search(re.escape(lead) + r"(«[^«»]{1,120}»)", delivered, re.I)
                    if found:
                        return found[1]
                return "Дословно уже не вспомню"
            if fragment and fragment.casefold() in delivered.casefold():
                return fragment[0].upper() + fragment[1:]
            if key == "name":
                return "Имени я не называл"
            return "Вот этой детали я не рассказывал"
    if re.search(r"напомни|повтори|перескажи|что (?:там )?(?:было|случилось)|о чем", text):
        return delivered
    return None


def anecdote_reply(text, state, lexicon, rng):
    if len(text) > 600:
        return None
    episodes = {key: record for key, record in lexicon.knowledge.items() if record["topic"] == "awkward_story"}
    if not episodes:
        return None
    # Quoted prompts are data in other tasks, e.g. count the letters in «пошути».
    text = re.sub(r'[«"][^»"]*[»"]', " ", text)
    history = state.get("history", [])
    previous = state.get("last_intent")
    encore = re.fullmatch(r"(?:а |и |давай )?еще (?:одну|один)(?:[ !?.]*)", text)
    joke = _JOKE.search(text)
    if (joke and not re.search(r"\bне\s+$", text[:joke.start()])) or (encore and previous == "joke"):
        subject = re.search(r"\b(?:про|насчет|на тему|об?)\s+(.+)", text)
        named = [r for r in episodes.values() if subject and _matches(r, subject[1])]
        refers_back = not subject or re.match(r"(?:эт|т[оу] |н[её]м|не[ей]|него)", subject[1])
        previous_scene = episodes.get(state.get("last_topic"))
        if refers_back and subject and not previous_scene:
            earlier = _callback(text, state, episodes)
            previous_scene = episodes[earlier["topic"]] if earlier else None
        if named:
            pool = named
        elif refers_back and previous_scene:
            pool = [previous_scene]
        elif subject and not refers_back:
            return None
        else:
            pool = list(episodes.values())
        options = [(r["id"], line) for r in pool for line in r["attributes"]["jokes"]]
        used = {t["text"] for t in history if t["intent"] == "joke"}
        topic, line = rng.choice([p for p in options if p[1].rstrip(".") not in used] or options)
        return line, "joke", topic
    if (_EMBARRASSMENT.search(text) and _TELL.search(text) or encore and previous == "anecdote"):
        if not re.search(r"\b(?:как помочь|как поддержать|совет|что (?:мне |ему |ей )?делать|не рассказывай)\b", text):
            candidates = [r for r in episodes.values() if _matches(r, text)] or list(episodes.values())
            used = {t["topic"] for t in history if t["intent"] == "anecdote"}
            record = rng.choice([r for r in candidates if r["id"] not in used] or candidates)
            return " ".join(record["clauses"]), "anecdote", record["id"]
    turn = _callback(text, state, episodes)
    if turn and ("?" in text or _BACK.search(text) or re.search(r"напомни|повтори|перескажи", text)):
        # A bare question in the next turn can already be a different topic.
        anchored = (_BACK.search(text) or re.search(
            r"\b(?:там|тогда|он[аи]?|ему|ей|его|ее|тебя смутило|дальше|потом|т[оае][тмй]|эт[оуа])\b", text)
            or (_mentioned(turn, episodes[turn["topic"]], text) and re.search(
                r"\b(?:звали|был[аои]?|написано|сказал[аи]?|ответил[аи]?|поднял[аи]?|приложил[аи]?)\b", text)))
        if anchored:
            answer = _detail(text, turn, episodes[turn["topic"]])
            if answer:
                return answer, "anecdote_detail", turn["topic"]
    return None
