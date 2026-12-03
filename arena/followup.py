"""Короткие продолжения, которые опираются на прошлый ход диалога.

«а почему?», «а ты?», «а как?», «серьёзно?», «и что дальше?», «а где это купить?»,
«а если ...?», «помнишь, что я говорил про X?» и арифметика по последнему результату.

Опора берётся из state["history"]: тема и текст последнего содержательного ответа бота.
Если опоры нет, бот честно уточняет, о чём речь. Факты и адреса не выдумываются.
Модуль ничего не меняет в состоянии.
"""
import decimal
import re

from .arithmetic import _number


def clean(text):
    text = text.casefold().replace("ё", "е")
    text = re.sub(r"[^\w\s%.,-]|_", " ", text)
    text = re.sub(r"[.,](?!\d)|(?<!\d)[.,]", " ", text)
    return " ".join(text.split())


_LEAD = r"(?:(?:а|и|ну|так|хм|ладно|окей|ок)\s+)*"
_TAIL = r"(?:\s+(?:то|же|тогда|вообще|именно|интересно|а))*"
KINDS = (
    ("why", r"(?:а почему нет|почему|зачем|отчего|с чего (?:ты )?(?:это )?(?:взял|решил|так решил)|"
            r"почему (?:так|это|именно так|именно|ты так (?:думаешь|считаешь|решил|сказал))|"
            r"в чем причина|какая причина|объясни|поясни|обоснуй)"),
    ("you", r"(?:ты|тебе|у тебя|сам|ты сам|а сам|ты как|у тебя как|тебе как|ты бы|а ты бы|сам то|ты то)"),
    ("how", r"(?:как|как это|как именно|в смысле как|каким образом|как это сделать|как сделать|а как это|"
            r"как это приготовить|как приготовить|как это понять)"),
    ("really", r"(?:серьезно|правда|реально|точно|да ладно|не шутишь|ты уверен|уверен|честно|неужели|"
               r"разве|да ну|как так|ты серьезно|вправду|правда что ли|серьезно что ли|не может быть)"),
    ("next", r"(?:что дальше|дальше|потом|а потом|и что|что потом|дальше что|что теперь|и что теперь|"
             r"и дальше что|что дальше то|и что потом|и все|а дальше)"),
    ("where", r"(?:где|где (?:это|такое|их|его|ее|все это) (?:можно )?(?:купить|взять|достать|найти|раздобыть)|"
              r"где (?:можно )?(?:купить|взять|достать|найти|раздобыть)(?: (?:это|такое|их|его|ее|все это))?|"
              r"(?:а )?(?:это|такое) где (?:купить|взять|найти)|где (?:это|такое|их|его|ее) продается|"
              r"где продается|где продают)"),
)
_COMPILED = tuple((kind, re.compile(_LEAD + body + _TAIL)) for kind, body in KINDS)
_WHAT_IF = re.compile(_LEAD + r"(?:а )?(?:если|а если|ну а если|если же)\s+(.{2,120})")
_RECALL = re.compile(
    _LEAD + r"(?:(?:ты )?(?:помнишь|не забыл|запомнил|напомни|скажи)\s+)?(?:что|о чем)\s+(?:я\s+)?(?:тебе\s+)?"
    r"(?:говорил|говорила|рассказывал|рассказывала|писал|писала|спрашивал|спрашивала)\s+(?:тебе\s+)?"
    r"(?:про|о|об|обо|насчет)\s+(.{2,60}?)(?:\s+(?:помнишь|не забыл))?")
_RECALL_GENERIC = re.compile(
    _LEAD + r"(?:ты )?(?:помнишь|не забыл)\s+(?:что|о чем)\s+(?:я\s+)?(?:тебе\s+)?(?:говорил|говорила|рассказывал|"
    r"рассказывала|писал|писала)(?:\s+(?:раньше|только что|до этого))?")

# Ответы бота, на которые нельзя опереться: запасные реплики и уточнения.
_WEAK_INTENTS = {"unknown", "clarification", "topic_fallback", "followup_clarify"}
# Темы корпуса, где бот сам переспрашивал или ничего не знал.
_WEAK_TOPICS = {"corpus:Уточнение", "corpus:Неизвестное"}


def weak(turn):
    return turn is None or turn.get("intent") in _WEAK_INTENTS or turn.get("topic") in _WEAK_TOPICS or not turn.get("text")

# Тематические ответы. Ключ: точная тема или её семейство (часть до первого двоеточия
# или до подчёркивания у talk:favorite_*). Без выдуманных фактов, адресов и цен.
ANSWERS = {
    "talk:food": {
        "why": "Это быстро, сытно и почти не надо возиться. А суп хорошо греет вечером",
        "you": "Я бы выбрал суп, а потом чай. Чай у меня к любой еде",
        "how": "Яичница самая простая: разогрей сковороду с маслом, разбей пару яиц, посоли и жарь минуты три",
        "really": "Да, вполне серьёзно. Просто и без заморочек",
        "next": "Дальше чай и спокойный вечер. Ну или посуду помыть",
        "where": "Яйца, макароны, овощи и курица есть почти в любом продуктовом рядом с домом. Конкретный магазин не подскажу, адресов не знаю",
    },
    "talk:favorite": {
        "you": "Я уже сказал свой вариант. Теперь твоя очередь",
        "how": "Просто так сложилось, специально не выбирал",
        "really": "Да, правда. Мне так нравится",
        "next": "Дальше твоя очередь рассказать о своём",
        "where": "Конкретный магазин не подскажу. Обычно такое ищут в магазинах или онлайн",
    },
    "talk:anxious": {
        "why": "Волнение перед важным делом нормально. Тело так готовится, а дыхание помогает его немного сбавить",
        "you": "Я тоже немного волнуюсь за тебя. Но уверен, что всё получится",
        "how": "Вдох на четыре счёта, задержка, медленный выдох. Повтори раза три",
        "really": "Да, серьёзно. Почти все волнуются перед выступлением",
        "next": "Дальше начинай с первой фразы. Остальное пойдёт само",
    },
    "talk:sad": {
        "why": "Когда грустно, лучше не держать всё в себе. Выговоришься, и станет легче",
        "you": "У меня всё ровно. Но сейчас важнее, как ты",
        "how": "Просто расскажи, что случилось. Можно своими словами, без порядка",
        "really": "Да, правда сочувствую",
        "next": "Дальше расскажи, что случилось, если хочешь. Я послушаю",
    },
    "talk:tired": {
        "why": "Без отдыха силы не возвращаются. Даже короткий перерыв помогает",
        "you": "Мне тоже иногда нужен перерыв",
        "how": "Отложи дела минут на десять, выпей воды и пройдись",
        "really": "Да, серьёзно. Короткий перерыв правда помогает",
        "next": "Дальше вернись к делу с самого простого шага",
    },
    "talk:sleepy": {
        "why": "Без сна голова хуже работает, это у всех так",
        "you": "Мне по утрам тоже тяжело проснуться",
        "how": "Хотя бы минут двадцать подремать, если получится. И воды выпить",
        "really": "Да, серьёзно. Даже короткий сон помогает",
        "next": "Дальше постарайся сегодня лечь пораньше",
    },
    "talk:bored": {
        "why": "Когда скучно, лучше всего переключиться на что-то другое",
        "you": "Мне с тобой не скучно",
        "how": "Можно выйти пройтись, включить музыку или просто поболтать со мной",
        "really": "Да, серьёзно. Могу и анекдот рассказать",
        "next": "Дальше выбирай: анекдот или просто поболтаем",
    },
    "talk:rest": {
        "why": "Когда отвлекаешься от экрана, голова отдыхает быстрее",
        "you": "Я люблю прогулки и чай, мне это помогает",
        "how": "Просто отложи телефон минут на десять и ничего не делай",
        "really": "Да, серьёзно. Короткий перерыв правда работает",
        "next": "Дальше возвращайся к делам, только без спешки",
    },
    "talk:happy": {
        "why": "Хорошие новости всегда приятно слышать",
        "you": "У меня тоже хорошее настроение, раз у тебя хорошее",
        "how": "Ну расскажи, как всё было",
        "really": "Да, правда рад за тебя",
        "next": "Дальше отметить. А потом рассказать мне подробности",
    },
    "talk:hackathon": {
        "why": "Хакатон штука интересная, всегда любопытно, кто что делает",
        "you": "Я тут как участник разговора. Мне интересно",
        "how": "Расскажи в двух словах, что за проект",
        "really": "Да, серьёзно интересно",
        "next": "Дальше главное выспаться перед выступлением",
    },
    "talk:ai": {
        "why": "Он может ошибаться и звучать уверенно. Поэтому проверять всё равно надо",
        "you": "Я думаю, это полезный помощник, но не замена своей голове",
        "how": "Пользоваться для рутины, а важное проверять самому",
        "really": "Да, серьёзно. Ошибки у него бывают",
    },
    "talk:joke": {
        "why": "Ну это шутка, тут причины не ищи",
        "you": "Мне смешно. Но я свои шутки всегда люблю",
        "really": "Нет, это просто анекдот",
        "next": "Дальше могу ещё один рассказать",
    },
    "talk:football": {
        "why": "Я не фанат, просто люблю красивую игру",
        "really": "Да, правда. Болельщик из меня так себе",
    },
    "talk:thanks": {"you": "И тебе спасибо"},
    "talk:hello": {"you": "У меня всё нормально, спасибо"},
    "late_no_apology": {
        "why": "Так ты честно говоришь, что тебя задело, но без упрёка. И даёшь ему объяснить",
        "how": "Спокойно и без наезда. Скажи, что ждал, и спроси, что случилось",
        "really": "Да, серьёзно. Лучше сказать прямо, чем копить обиду",
        "next": "Дальше послушай его. Если причина понятная, не стоит раздувать",
        "you": "Я бы так и сказал, спокойно",
    },
    "late_apology": {
        "why": "Он уже извинился, так что лучше не раздувать",
        "how": "Просто скажи, что всё нормально, и договоритесь в следующий раз предупреждать",
        "really": "Да, серьёзно. Раз извинился, можно отпустить",
        "next": "Дальше просто продолжайте, как планировали",
        "you": "Я бы тоже простил",
    },
    "self_late": {
        "why": "Так честнее. Человек ждал, и ему важно, что ты это понимаешь",
        "how": "Коротко извинись, без длинных оправданий, и скажи, почему опоздал",
        "really": "Да, серьёзно. Короткое извинение лучше длинных оправданий",
        "next": "Дальше постарайся в следующий раз предупредить заранее",
        "you": "Я бы так же извинился",
    },
    "astana_winter": {
        "why": "Зимой в Астане сильный мороз и ветер, без тёплых вещей легко замёрзнуть",
        "how": "Одевайся слоями: тёплый низ, свитер, куртка. И обязательно шапка с перчатками",
        "really": "Да, серьёзно. Зимой там правда холодно",
        "next": "Дальше перед выходом глянь прогноз. В сильный мороз лучше меньше ходить пешком",
        "where": "Тёплые вещи продаются в торговых центрах и на маркетплейсах. Конкретный магазин не подскажу",
        "you": "Я бы тоже оделся потеплее",
    },
    "winter_city": {
        "why": "Зимой холодно, а в тёплой одежде проще долго быть на улице",
        "how": "Одевайся слоями. И не забудь шапку и перчатки",
        "really": "Да, серьёзно. Зимой лучше перестраховаться",
        "next": "Дальше перед выходом глянь прогноз погоды",
        "where": "Тёплые вещи продаются в торговых центрах и на маркетплейсах. Конкретный магазин не подскажу",
        "you": "Я бы тоже оделся потеплее",
    },
    "summer_city": {
        "why": "В жару легко перегреться, а вода и головной убор от этого спасают",
        "how": "Бери бутылку воды с собой и не ходи долго по солнцу в самую жару",
        "really": "Да, серьёзно. В жару вода правда нужна",
        "next": "Дальше просто гуляй и отдыхай в тени",
        "where": "Воду и кепку можно взять почти в любом магазине. Конкретный не подскажу",
    },
    "rainbow": {
        "how": "Встань спиной к солнцу, когда идёт дождь или летят брызги. Тогда радугу видно",
        "really": "Да, серьёзно. Это обычная физика света",
        "next": "Дальше, когда капли высыхают или солнце уходит, радуга пропадает",
        "you": "Мне радуга нравится, особенно после дождя",
    },
    "exam_failure": {
        "why": "Один экзамен не определяет всё. Важнее, что делать дальше",
        "really": "Да, серьёзно. Такое бывает у многих",
        "next": "Дальше узнай про пересдачу и спокойно подготовься",
    },
    "setback": {
        "why": "Неудача бывает у всех, важнее, что делать дальше",
        "really": "Да, серьёзно. Такое бывает",
        "next": "Дальше разбери, что пошло не так, и попробуй ещё раз",
    },
    "success": {
        "why": "Ты старался, значит заслужил",
        "really": "Да, правда. Поздравляю",
        "next": "Дальше отметить. Ну и отдохнуть немного",
    },
    "forgotten_birthday": {
        "why": "Лучше честно признать и поздравить, чем делать вид, что ничего не было",
        "how": "Напиши коротко: извини, что поздно, и поздравь от души",
        "really": "Да, серьёзно. Поздравить поздно лучше, чем никогда",
        "next": "Дальше можно предложить встретиться и отметить",
    },
    "change": {
        "why": "Так честно. Ошибка со сдачей бывает у всех, и её лучше сразу исправить",
        "really": "Да, серьёзно. Лучше сказать сразу",
        "next": "Дальше пересчитайте вместе, и всё",
    },
    "math": {
        "why": "Так получается по обычным правилам счёта. Можно проверить на калькуляторе",
        "how": "Обычным счётом, по действиям. Можешь перепроверить на калькуляторе",
        "next": "Дальше можно продолжить: скажи, что сделать с результатом",
        "you": "Я посчитал так же",
    },
    "name": {"really": "Да, правда"},
    "clock": {
        "why": "Просто прибавил минуты к времени на часах",
        "really": "Да, точно. Я пересчитал",
    },
}

# Темы, после которых «где это купить» имеет смысл.
_BUYABLE = {"talk:food", "talk:favorite", "astana_winter", "winter_city", "summer_city"}

GENERIC = {
    "why": ("Сужу по опыту, точной причины не назову. Не хочу выдумывать",
            "Тут скорее моё мнение, чем точное знание"),
    "you": ("Про себя тут сказать особо нечего. А почему спрашиваешь?",
            "Я бы, наверное, так же"),
    "how": ("Смотря что именно. Какой шаг непонятен?",
            "Подробнее не распишу, боюсь напутать"),
    "really": ("Да, вполне серьёзно. А что смущает?",
               "Да, я так думаю"),
    "next": ("Дальше по ситуации. А ты что думаешь делать?",
             "Пока всё. Можем поговорить о чём-то ещё"),
    "where": ("Конкретных адресов не подскажу. Обычно такое ищут в ближайших магазинах или онлайн",),
}
# Опоры нет: прошлый ответ был запасным или разговор только начался.
CLARIFY = {
    "why": ("Почему что? Уточни, о чём ты", "Ты про что именно?"),
    "you": ("Что я? Уточни, о чём ты", "Про что именно спрашиваешь?"),
    "how": ("Что как? Уточни, о чём ты", "Ты про что именно?"),
    "really": ("Ты про что именно?", "Что именно тебя удивило?"),
    "next": ("Дальше в чём? Уточни, о чём речь", "Ты про что именно?"),
    "where": ("А что именно купить? Не понял, о чём ты", "Что именно ищешь?"),
    "if": ("Уточни, о чём речь, тогда отвечу", "Ты про что именно?"),
}
_FACT_LIKE = ("knowledge", "geography", "explanation", "definition", "text", "math", "clock")


def classify(question):
    """Вид короткого продолжения или None."""
    if not isinstance(question, str) or len(question) > 160 or "\n" in question:
        return None
    text = clean(question)
    if not text:
        return None
    for kind, pattern in _COMPILED:
        if pattern.fullmatch(text):
            return kind
    return None


def _family(topic, intent=None):
    if intent == "math":
        return "math"
    if not topic:
        return None
    if topic in ANSWERS:
        return topic
    if topic.startswith("talk:favorite_"):
        return "talk:favorite"
    head = topic.split(":", 1)[0]
    return head if head in ANSWERS else None


def anchor(history):
    """Последний содержательный ход бота, пропуская ответы на продолжения."""
    for turn in reversed(history):
        if turn.get("intent") in ("followup", "followup_clarify"):
            continue
        return turn
    return None


def _pick(options, history):
    said = {turn.get("text", "").rstrip(" .") for turn in history[-4:]}
    for line in options:
        if line.rstrip(" .") not in said:
            return line
    return None


def _reply(text, intent, topic, kind):
    return {"text": text, "intent": intent, "topic": topic, "trace": ["followup=" + kind]}


def followup_reply(question, state):
    """Ответ на короткое продолжение по истории или None."""
    history = state.get("history", [])
    if not history:
        return None
    recall = recall_reply(question, history)
    if recall is not None:
        return recall
    kind = classify(question)
    if kind is None:
        return None
    base = anchor(history)
    if weak(base):
        return _clarify(kind, history)
    topic = base.get("topic")
    family = _family(topic, base.get("intent"))
    if kind == "where" and family not in _BUYABLE:
        return _clarify(kind, history)
    specific = ANSWERS.get(family, {}).get(kind)
    options = [specific] if specific else []
    if kind == "really" and base.get("intent") in _FACT_LIKE and len(base["text"]) <= 80:
        said = base["text"].rstrip(" .")
        options.append(("Да, точно, " if re.fullmatch(r"-?[\d.]+", said) else "Да, точно. ") + said)
    if kind == "why" and base.get("intent") in ("knowledge", "geography", "definition"):
        options.append("Так это обычно и объясняют. Глубже не полезу, чтобы не напутать")
    options.extend(GENERIC[kind])
    text = _pick(options, history)
    if text is None:
        text = "Больше тут добавить нечего, честно"
    return _reply(text, "followup", topic, kind)


def _clarify(kind, history):
    text = _pick(CLARIFY[kind], history) or CLARIFY[kind][0]
    return _reply(text, "followup_clarify", None, kind + ":clarify")


def what_if_condition(question):
    """Условие из «а если ...?» или None."""
    if not isinstance(question, str) or len(question) > 160 or "\n" in question:
        return None
    match = _WHAT_IF.fullmatch(clean(question))
    return match[1].strip() if match else None


def what_if_question(condition, history):
    """Прошлый вопрос с новым условием перед самим вопросом."""
    base = anchor(history)
    if weak(base):
        return None
    previous = " ".join(base.get("question", "").split())
    parts = re.split(r"(?<=[.!?])\s+", previous)
    asks = [part for part in parts if part.endswith("?")]
    if not asks or len(previous) > 300:
        return None
    ask = asks[-1]
    statements = " ".join(part for part in parts if part is not ask)
    condition = condition[0].upper() + condition[1:]
    return " ".join(filter(None, (statements, condition + ".", ask)))


# Слова, которые в вопросе «что я говорил про ...» не несут темы.
_RECALL_STOP = {"это", "этом", "то", "том", "тот", "ту", "мой", "мою", "моего", "мое", "мои", "моих", "свой",
                "свою", "наш", "нашу", "все", "всё", "вот", "так", "его", "ее", "их", "него", "нее", "них", "и",
                "а", "в", "на", "с", "про", "о", "об"}
# Темы ответов бота, по которым можно узнать, о чём говорил человек.
_TOPIC_WORDS = {
    "talk:food": "еда еду еде едой поесть покушать кушать ужин обед завтрак готовить",
    "talk:anxious": "волнение волнуюсь страх нервы",
    "talk:sad": "грусть грустно настроение",
    "talk:tired": "усталость устал",
    "talk:sleepy": "сон спать недосып",
    "talk:hackathon": "хакатон хакатоне проект",
    "astana_winter": "астана астану астане зима зиму зимой одежда одежду",
    "winter_city": "зима зиму зимой одежда одежду",
    "summer_city": "лето летом жара жару",
    "late_no_apology": "друг друга друге опоздание опоздал",
    "late_apology": "друг друга друге опоздание опоздал",
    "rainbow": "радуга радугу радуге",
}


def _stem(word):
    return word[:max(3, min(len(word) - 1, 5))] if len(word) > 3 else word


def _mentions(subject_words, turn, by_topic):
    if by_topic:
        extra = _TOPIC_WORDS.get(turn.get("topic") or "", "").split()
        return any(word in extra for word in subject_words)
    question_words = re.findall(r"[а-яa-z0-9]+", clean(turn.get("question", "")))
    stems = {_stem(word) for word in question_words if len(word) > 2}
    return any(_stem(word) in stems for word in subject_words)


def recall_reply(question, history):
    if not isinstance(question, str) or len(question) > 200 or "\n" in question:
        return None
    text = clean(question)
    match = _RECALL.fullmatch(text)
    if match is None:
        if _RECALL_GENERIC.fullmatch(text):
            said = [turn for turn in history if turn.get("question")
                    and turn.get("intent") not in ("followup", "followup_clarify", "recall")]
            if not said:
                return None
            last = " ".join(said[-1]["question"].split()).rstrip(" ?.!")
            if len(last) > 160:
                last = last[:157].rsplit(" ", 1)[0] + "..."
            return _reply("Последнее ты говорил: «" + last + "»", "recall", None, "recall:last")
        return None
    subject = match[1].strip()
    subject_words = [word for word in re.findall(r"[а-яa-z0-9]+", subject) if word not in _RECALL_STOP]
    if not subject_words:
        return None
    # Свои реплики человека, без коротких продолжений и вопросов о памяти.
    own = [turn for turn in history if turn.get("question")
           and turn.get("intent") not in ("followup", "followup_clarify", "recall")]
    found = ([turn for turn in own if _mentions(subject_words, turn, False)] or
             [turn for turn in own if _mentions(subject_words, turn, True)])
    if not found:
        return _reply("Не помню, чтобы ты в этом разговоре говорил про " + subject + ". Напомни?",
                      "recall", None, "recall:none")
    said = " ".join(found[-1]["question"].split()).rstrip(" ?.!")
    if len(said) > 180:
        said = said[:177].rsplit(" ", 1)[0] + "..."
    return _reply("Помню, ты говорил: «" + said + "»", "recall", found[-1].get("topic"), "recall:found")


# Арифметика по последнему результату.
_NUM = r"(.{1,60}?)"
_STEP = (
    (r"(?:умножь|умножить|помножь|помножить|умножим)(?: (?:это|его|результат|ответ|все это))? на " + _NUM, "*"),
    (r"(?:раздели|разделить|подели|поделить|делить|разделим)(?: (?:это|его|результат|ответ|все это))? на " + _NUM, "/"),
    (r"(?:прибавь|прибавить|добавь|добавить|прибавим|добавим|плюс)(?: (?:к этому|к нему|к результату))?(?: еще)? " + _NUM, "+"),
    (r"(?:вычти|вычесть|отними|отнять|вычтем|минус|убери|убавь)(?: (?:из этого|от этого|из него|от него))?(?: еще)? " + _NUM, "-"),
    (r"(?:раздели|разделить|подели|поделить)(?: (?:это|его|результат))? (пополам)", "/"),
    (r"(?:а )?(?:на|еще на) " + _NUM + r" (?:умножить|умножь)", "*"),
)
_STEP_LEAD = r"(?:(?:а|и|ну|теперь|потом|еще|а теперь|а если|если|давай|а потом|затем|тогда)\s+)*"
_STEP_TAIL = r"(?:\s+(?:то|тогда|теперь|еще|сколько будет|что получится|сколько получится|будет))*"
_PERCENT = re.compile(r"(?:(?:а|и|ну|так)\s+)*(?:это\s+)?(?:сколько\s+)?(?:это\s+)?(?:будет\s+)?"
                      r"(?:в процентах|процентов|в %)(?:\s+от\s+(.{1,40}))?")


def _value(text):
    found = re.fullmatch(r"(?:.*(?:получается|будет|это)\s+)?(-?\d+(?:\.\d+)?)", (text or "").rstrip(" ."))
    return decimal.Decimal(found[1]) if found else None


def math_chain(history):
    """Последний результат и начальное число цепочки вычислений."""
    # Уточнения вроде «а почему?» между шагами цепочку не обрывают.
    turns = list(history)
    while turns and turns[-1].get("intent") in ("followup", "followup_clarify"):
        turns.pop()
    if not turns or turns[-1].get("intent") != "math":
        return None
    last = _value(turns[-1].get("text"))
    if last is None:
        return None
    start = last
    for turn in reversed(turns):
        if turn.get("intent") != "math" or _value(turn.get("text")) is None:
            break
        start = _value(turn["text"])
        if turn.get("topic") != "math:chain":
            break
    return last, start


def _format(value):
    value = value.quantize(decimal.Decimal("0.01")) if value != value.to_integral() else value
    text = format(value.normalize(), "f")
    text = text.rstrip("0").rstrip(".") if "." in text else text
    return text.replace(".", ",")


def arithmetic_followup(question, history):
    """(выражение, None) для шага по прошлому результату, (None, текст) для процентов, или None."""
    chain = math_chain(history)
    if chain is None or not isinstance(question, str) or len(question) > 160:
        return None
    last, start = chain
    text = " ".join(question.casefold().replace("ё", "е").split()).strip(" ?!.")
    text = re.sub(r"\s*,\s*", " ", text)
    percent = _PERCENT.fullmatch(text)
    if percent:
        if percent.lastindex and percent[1]:
            base = _number(percent[1].strip())
            if base is None or decimal.Decimal(base) == 0:
                return None
            share = last / decimal.Decimal(base) * 100
            return None, f"{_format(last)} от {_format(decimal.Decimal(base))} это {_format(share)}%"
        if start != last and start != 0:
            return None, f"Если считать от исходных {_format(start)}, то {_format(last)} это {_format(last / start * 100)}%"
        if last != last.to_integral() or abs(last) < 1:
            return None, f"Это {_format(last * 100)}%"
        return None, "А от какого числа считать проценты?"
    if re.fullmatch(r"(?:(?:а|теперь|и) )?округли(?: (?:это|его|результат|ответ|до целого|пожалуйста))*", text):
        return f"({last.quantize(decimal.Decimal(1), rounding=decimal.ROUND_HALF_UP)})", None
    body = re.sub("^" + _STEP_LEAD, "", text)
    body = re.sub(_STEP_TAIL + "$", "", body)
    for pattern, operator in _STEP:
        match = re.fullmatch(pattern, body)
        if not match:
            continue
        operand = "2" if match[1] == "пополам" else _number(match[1].strip())
        if operand is None:
            return None
        return f"({last}){operator}({operand})", None
    return None
