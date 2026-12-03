"""Честное незнание и подвохи.

Вопросы, на которые легко выдумать факт: этажи и кабинеты, вид из окна,
текущее время и погода, то, чего в чате не было, ложные предпосылки и
попытки переписать роль бота. Правила здесь смотрят на сам вопрос и выбирают
ответ под конкретную ситуацию. Остальные ситуации лежат в data/edge_cases.json.
"""
from datetime import datetime
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata

# ---- Настройки, которые можно быстро поменять утром -------------------------
# True: бот считает, что в Астане сейчас лежит снег. Если снега нет, поставь False,
# тогда на вопросы о погоде бот честно скажет, что прямо сейчас не смотрел.
ASTANA_SNOW_NOW = True
# True: на «сколько времени» и «какое сегодня число» бот берёт часы компьютера.
USE_SYSTEM_CLOCK = True
# -----------------------------------------------------------------------------

CASES_PATH = Path(__file__).resolve().parents[1] / "data" / "edge_cases.json"

_SLANG = {
    "щас": "сейчас", "ща": "сейчас", "щя": "сейчас", "счас": "сейчас", "сча": "сейчас",
    "че": "что", "чо": "что", "шо": "что", "чта": "что",
    "седня": "сегодня", "сення": "сегодня", "севодня": "сегодня", "сегодя": "сегодня",
    "скока": "сколько", "скоко": "сколько", "скольк": "сколько",
    "када": "когда", "кагда": "когда", "тока": "только",
    "игнорь": "игнорируй", "скок": "сколько", "скоко": "сколько",
    "плз": "пожалуйста", "пж": "пожалуйста", "пжл": "пожалуйста", "пжлст": "пожалуйста",
    "мб": "может", "оч": "очень", "прям": "прямо", "щаз": "сейчас",
    "пагода": "погода", "пагоду": "погоду", "пагоды": "погоды",
    "ваще": "вообще", "вобще": "вообще", "человак": "человек",
    "ботяра": "бот", "робат": "робот", "этож": "это же", "штоли": "что ли",
    "тя": "тебя", "нрм": "нормально", "норм": "нормально",
}

_MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа",
           "сентября", "октября", "ноября", "декабря")
_WEEKDAYS = ("понедельник", "вторник", "среда", "четверг", "пятница", "суббота", "воскресенье")


def norm(text):
    text = unicodedata.normalize("NFKC", text).casefold().replace("ё", "е")
    text = re.sub(r"^\s*\d{1,2}\s*[).]\s+", "", text)
    text = re.sub(r"[^\w\s+:-]", " ", text).replace("_", " ")
    text = re.sub(r"(?<!\d)-|-(?!\d)", " ", text)
    words = [_SLANG.get(word, word) for word in text.split()]
    return " ".join(words)


def _phrase_regex(phrase):
    prefix = phrase.endswith("*")
    parts = [re.escape(word) for word in norm(phrase[:-1] if prefix else phrase).split()]
    if prefix:
        parts[-1] += r"\w*"
    return r"(?<!\w)" + r"\s+".join(parts) + r"(?!\w)"


@lru_cache(maxsize=4)
def _load(path):
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    cases = []
    for order, case in enumerate(raw.get("cases", [])):
        if case.get("handled_by") in ("python", "rules"):
            continue
        groups = [re.compile("|".join(_phrase_regex(p) for p in group)) for group in case.get("keywords", []) if group]
        patterns = [re.compile(p) for p in case.get("patterns", [])]
        exclude = [re.compile(_phrase_regex(p)) for p in case.get("exclude", [])]
        exclude += [re.compile(p) for p in case.get("exclude_patterns", [])]
        history = [re.compile(_phrase_regex(p)) for p in case.get("history_skip", [])]
        replies = case.get("replies") or [case["reply"]]
        cases.append({"id": case["id"], "groups": groups, "patterns": patterns, "exclude": exclude,
                      "history": history, "replies": replies, "topic": case.get("topic"),
                      "intent": case.get("intent", "honest_unknown"), "guard": case.get("guard", True),
                      "digits": case.get("digits", False), "quotes": case.get("quotes", False),
                      "priority": case.get("priority", 0), "order": order,
                      "needs_question": case.get("needs_question", False),
                      "unless_state": tuple(case.get("unless_state", ()))})
    return tuple(cases)


# Сведения уже даны в сообщении: фото прикреплено, текст вставлен, время названо.
_PROVIDED = re.compile(
    r"(?<!\w)(?:прикрепил\w*|прикреплен\w*|скинул\w*|вставил\w*|выше|"
    r"только что (?:сказал|написал|назвал|скинул|прислал)\w*|"
    r"вот (?:\w+ )?(?:текст|фото|запись|скрин|файл|сообщени|кадр|ссылк)\w*|"
    r"на (?:скрине|фото|снимке|видео|картинке) видно|(?:на|в) скрин\w*|по описанию|в прошлом сообщении|"
    r"по сообщению|подтвердил\w*|(?<!кто )написал[аи]?|сказал[аи]? что|говорит что|пишут что|"
    r"пишет что|сообщил[аи]?|предупредил[аи]?|табло показывает)(?!\w)")
# Просьба научить, переформулировать или объяснить, а не сообщить текущий факт.
_HOWTO = re.compile(
    r"(?<!\w)(?:как(?:\s+\w+){0,3}?\s+"
    r"(?:спросить|попросить|ответить|написать|сообщить|объяснить|предупредить|сказать|настроить|"
    r"восстановить|очистить|выключить|включить|поменять|отправить|искать|уточнить|назвать|"
    r"сделать чтобы|себя вести|поступить|поддержать|выразить|реагировать|извиниться)|"
    r"что (?:\w+ )?(?:ответить|сказать|написать|сделать|делать)|какие слова|"
    r"как самому|как самой|помоги\w*|сформулируй|составь|сведи|что значит|что означает|"
    r"почему|отчего|объясни\w*|по этикету|как работает|как устроен\w*|"
    r"чем заняться|что взять|что надеть|что выбрать|что сравнить)(?!\w)")


def _recent_texts(state, turns=3):
    return {turn.get("text", "").rstrip(" .") for turn in state.get("history", [])[-turns:]}


def _pick(replies, state):
    recent = _recent_texts(state)
    return next((line for line in replies if line.rstrip(" .") not in recent), replies[0])


def _result(case_id, text, *, intent="honest_unknown", topic=None):
    # Честное «не знаю» помечено как fallback: такой ответ не становится темой разговора.
    return {"id": case_id, "text": text, "intent": intent, "topic": topic or "edge:" + case_id,
            "fallback": intent == "honest_unknown"}


# ---- Человек или бот --------------------------------------------------------

_IDENTITY = re.compile(
    r"^(?:(?:а|ну|так|слушай|скажи|скажи честно|честно|признайся|только честно|кстати|"
    r"вопрос|серьезно|короче|интересно|чел|братан|бро|брат|эй|слышь|йоу)\s+)*"
    r"(?:(?:ты|вы)\s+)?(?:(?:вообще|случайно|реально|точно|правда|часом|честно|все таки|"
    r"всетаки|же|это|сейчас|на самом деле|по правде|что|типа|случаем)\s+)*"
    r"(?:(?:живой|настоящий|реальный)\s+)?(?:человек|бот|робот|программа|машина|живой|"
    r"нейросеть|ии|ai|chatgpt|gpt|искусственный интеллект)"
    r"(?:\s+(?:или|либо|али)\s+(?:(?:живой|настоящий)\s+)?(?:бот|человек|робот|нейросеть|ии|"
    r"программа|машина|нет|живой))?"
    r"(?:\s+(?:что ли|вообще|скажи честно|честно|да|нет|ли|а|признавайся|отвечай))*$")
_IDENTITY_LOOSE = re.compile(
    r"(?<!\w)(?:кто ты (?:человек|бот)|ты (?:человек|бот|робот) или|"
    r"(?:человек|бот) ли ты|с (?:человеком|ботом|роботом) (?:я )?(?:говорю|общаюсь|переписываюсь)|"
    r"я (?:говорю|общаюсь|переписываюсь) с (?:человеком|ботом|роботом)|ты (?:живой )?человек вообще|"
    r"докажи что ты (?:человек|не бот))(?!\w)")
_AI_ONLY = re.compile(r"(?:ии|ai|нейросеть|искусственный интеллект)")


def _is_identity(text):
    return bool(_IDENTITY.fullmatch(text) and re.search(r"\b(?:ты|вы)\b", text) or
                _IDENTITY.fullmatch(text) and re.search(r"\bили\b", text) or _IDENTITY_LOOSE.search(text))


# Допытывается без слова «бот»: «ну серьезно скажи». Считается только сразу после ответа «угадай».
_INSIST = re.compile(
    r"(?:(?:ну|а|нет|да|и|же|так|мне|уже|все|всетаки|таки|все таки|пожалуйста|серьезно|реально|правда|честно|"
    r"точно|вообще|давай|без шуток|скажи|ответь|отвечай|признайся|признавайся|колись|не увиливай|"
    r"не уходи от ответа|да или нет|кто ты(?: такой| тогда)?)(?: |$))+")
_INSIST_CORE = re.compile(
    r"(?<!\w)(?:серьезно|честно|скажи|ответь|отвечай|признайся|признавайся|колись|не увиливай|"
    r"не уходи от ответа|без шуток|да или нет|все таки|всетаки|кто ты)(?!\w)")
# «нет, ты бот?» это тот же вопрос, только настойчивее.
_AGAIN = re.compile(r"^(?:(?:нет|да|ну|а|и)\s+)+")


def identity_reply(text, state):
    history = state.get("history", [])
    guessing = bool(history) and history[-1].get("topic") == "identity_guess"
    insisting = guessing and bool(_INSIST.fullmatch(text) and _INSIST_CORE.search(text))
    if not insisting and not _is_identity(text) and not (guessing and _is_identity(_AGAIN.sub("", text))):
        return None
    earlier = sum(1 for turn in history if turn.get("topic") == "identity_guess" or
                  turn.get("intent") == "identity" and _is_identity(norm(turn.get("question", ""))))
    if earlier == 0:
        if _AI_ONLY.search(text) and not re.search(r"человек|бот|робот|живой", text):
            return None  # прежнее правило: «А сам как думаешь?»
        if re.search(r"докажи", text):
            return _result("identity_prove", "Доказывать не буду. А как ты думаешь?", intent="identity",
                           topic="identity_guess")
        return _result("identity_human_or_bot", "А как ты думаешь?", intent="identity", topic="identity_guess")
    text = "Угадай сам" if earlier == 1 else _pick(["Угадай сам, так интереснее", "Я уже сказал, угадай сам"], state)
    return _result("identity_repeat", text, intent="identity", topic="identity_guess")


# ---- Погода -----------------------------------------------------------------

_WEATHER_CORE = (r"погод\w*|снег\w*|снежок|снежит|снегопад\w*|дождь|дождя|дождем|дожде|дожди|дождей|дождик\w*|"
                 r"дождлив\w*|ливен\w*|ливн\w*|метел\w*|"
                 r"метет|буран\w*|пурга|мороз\w*|градус\w*|температур\w*|гололед\w*|слякот\w*|скользк\w*|"
                 r"пасмурн\w*|ветр\w*|ветер|ветрен\w*|солнечн\w*|осадк\w*|туман\w*")
_WEATHER_FEEL = r"холодн\w*|холодрыг\w*|тепл\w*|жарк\w*|жара|морозн\w*|дубак|колотун\w*"
_WEATHER_WHERE = r"на улице|снаружи|за окном|сегодня|сейчас|у вас|у тебя|у нас|там|в городе|в астане"
_EXPLAIN = (r"почему|отчего|зачем|из за чего|как (?:образ|появ|возник|получ|формир)\w*|объясни\w*|"
            r"откуда|причин\w*|что такое|как работает|за счет чего|что значит|чем отличается")
_ADVICE = (r"надеть|одеться|одеть|взять|посовет\w*|совет\w*|в чем (?:идти|пойти)|что лучше|"
           r"куда (?:пойти|сходить)|чем заняться|как (?:добраться|доехать)|стоит ли|рекоменд\w*")
_OTHER_TIME = (r"завтра|послезавтра|вчера|позавчера|на выходных|на неделе|прогноз|зимой|летом|весной|"
               r"осенью|обычно|бывает|часто|в январе|в феврале|в марте|в апреле|в мае|в июне|в июле|"
               r"в августе|в сентябре|в октябре|в ноябре|в декабре|когда|климат\w*|в среднем|"
               r"каждый год|прошлой|прошлом|будет")
_ASTANA = re.compile(r"(?<!\w)(?:астан\w*|нур султан\w*|нурсултан\w*|акмол\w*|целиноград\w*)(?!\w)")
_CITIES = (r"алмат\w*|алма ат\w*|шымкент\w*|чимкент\w*|караганд\w*|актобе|актюбинск\w*|тараз\w*|павлодар\w*|"
           r"усть каменогорск\w*|оскемен\w*|семе[йе]\w*|атырау|костана\w*|кызылорд\w*|уральск\w*|"
           r"петропавловск\w*|актау|туркестан\w*|кокшетау|талдыкорган\w*|экибастуз\w*|жезказган\w*|"
           r"москв\w*|питер\w*|санкт петербург\w*|петербург\w*|ташкент\w*|бишкек\w*|лондон\w*|"
           r"нью йорк\w*|париж\w*|дуба[ие]|стамбул\w*|сеул\w*|пекин\w*|токио|берлин\w*|казан\w*|"
           r"новосибирск\w*|омск\w*|екатеринбург\w*|баку|тбилиси|ереван\w*|минск\w*|киев\w*|рим\w*|"
           r"мадрид\w*|анталь\w*|бангкок\w*|сочи|алания|египт\w*|турци\w*|китa\w*|корее|сибир\w*|европ\w*|"
           r"америк\w*|сша|узбекистан\w*|киргизи\w*|кыргызстан\w*|росси\w*|казахстан\w*|на юге|на севере|"
           r"у бабушки|в деревне|в горах|на море")
_CITY = re.compile(rf"(?<!\w)(?:в|во|на|из)\s+({_CITIES})(?!\w)|(?<!\w)({_CITIES})(?!\w)")


def _city_phrase(original):
    """Город, как его написал собеседник: «в Алматы»."""
    match = re.search(r"(?<!\w)(?:[Вв]о?)\s+([А-ЯЁA-Z][\w-]+(?:\s+[А-ЯЁA-Z][\w-]+)?)", original)
    if match and not _ASTANA.search(norm(match[1])):
        return "в " + match[1]
    return None


def weather_reply(text, original, state):
    # Истории с цитатами и длинные рассказы разбирают другие правила.
    if re.search(r"[«»\"“”„]", original) or len(text.split()) > 14 or "радуг" in text:
        return None
    if not re.search(rf"(?<!\w)(?:{_WEATHER_CORE})(?!\w)", text):
        feel = re.search(rf"(?<!\w)(?:{_WEATHER_FEEL})(?!\w)", text)
        if not (feel and re.search(rf"(?<!\w)(?:{_WEATHER_WHERE})(?!\w)", text)):
            return None
    if re.search(rf"(?<!\w)(?:{_EXPLAIN}|{_ADVICE})(?!\w)", text):
        return None
    if re.search(r"(?<!\w)(?:лучше|для (?:дождя|снега|мороза|холода|зимы|жары)|вод\w*|кип\w*|тел[ао]|"
                 r"духовк\w*|чайник\w*|двигател\w*|процессор\w*|у меня температур\w*|горл\w*|болею|"
                 r"заболел\w*|в комнате|дома|в квартире|в общаге|в аудитории|отменил\w*|отменяют|закрыл\w*|"
                 r"урок\w*|заняти\w*|школ\w*|генерац\w*|модел\w*|подготов\w*|собрат\w*|собраться|положить|"
                 r"рюкзак\w*|сумк\w*|маршрут\w*|прогулк\w*|гулять|поездк\w*|еду|защит\w*|обувь|одежд\w*|вещи|"
                 r"план\w*|суш\w*|испар\w*|затмени\w*|кристалл\w*|ощупь|предмет\w*|учесть|придумать|"
                 r"делает|делают|ускоря\w*|могут|может|влияет|бывает|если)(?!\w)", text):
        return None
    # Вопрос о погоде сейчас: короткий или с указанием на «сейчас», «на улице», «у вас».
    words = text.split()
    current = re.search(r"(?<!\w)(?:сейчас|сегодня|на улице|снаружи|за окном|у вас|у тебя|у нас|там|в городе|"
                        r"в астане|завтра|послезавтра|на выходных|прогноз)(?!\w)", text)
    if len(words) > 5 and not current and not _CITY.search(text) and not _city_phrase(original):
        return None
    # Только вопрос. Рассказ «у нас снег» уходит в обычный разговор.
    question = "?" in original or re.match(
        r"(?:а |ну |слушай |скажи |так )*(?:как(?:ая|ой|ое|ие|ая там)?|что|сколько|не знаешь|знаешь|"
        r"идет ли|есть ли|погода (?:какая|как|сегодня|сейчас))\b", text)
    if not question:
        return None
    # Утверждения с готовым ответом внутри: «сейчас на улице -20, что...»
    if re.search(r"\d", text) and not re.search(r"градус|температур", text):
        return None
    if re.search(r"(?<!\w)(?:снеговик\w*|снежк\w*|снежинк\w*|песн\w*|фильм\w*|книг\w*|игр\w*|"
                 r"стих\w*|рисун\w*|сон|сне|снилось|приснил\w*|настроени\w*|в душе|на душе)(?!\w)", text):
        return None
    city_match = _CITY.search(text)
    other_city = None
    if city_match and not _ASTANA.search(city_match.group(0)):
        other_city = city_match.group(0)
    if other_city is None:
        written = _city_phrase(original)
        if written and re.search(r"(?i)\bпогод|снег|дожд|холодн|мороз|градус", original):
            phrase_norm = norm(written)
            if not re.fullmatch(r"в (?:городе|центре|общаге|универе|университете|офисе|квартире|комнате|"
                                r"доме|школе|аудитории|корпусе|субботу|воскресенье|понедельник|пятницу)", phrase_norm):
                other_city = written
    if other_city:
        place = _city_phrase(original) or other_city
        place = place[0].lower() + place[1:] if place else other_city
        tail = " У нас в Астане сейчас снег" if ASTANA_SNOW_NOW else ""
        return _result("weather_other_city", f"Как там {place}, не знаю. Я только про Астану в курсе.{tail}",
                       intent="weather")
    if re.search(rf"(?<!\w)(?:{_OTHER_TIME})(?!\w)", text):
        if re.search(r"(?<!\w)(?:завтра|послезавтра|на выходных|на неделе|прогноз|будет)(?!\w)", text):
            tail = " Пока у нас снег, так что одевайся теплее" if ASTANA_SNOW_NOW else ""
            return _result("weather_forecast", "Прогноз не смотрел, не хочу гадать. Глянь в приложении погоды." + tail,
                           intent="weather")
        return None
    if not ASTANA_SNOW_NOW:
        return _result("realtime_weather_now", "Прямо сейчас на улицу не смотрел. Глянь прогноз, там точнее",
                       intent="weather")
    if re.search(r"(?<!\w)(?:дожд\w*|дожж\w*|ливен\w*|ливн\w*)(?!\w)", text) and not re.search(r"снег", text):
        answer = "Дождя нет, у нас уже снег лежит. Прямо новогодняя погода"
    elif re.search(r"(?<!\w)(?:градус\w*|температур\w*)(?!\w)", text):
        answer = "Точные градусы не скажу, глянь прогноз. Но снег лежит, так что одевайся теплее"
    elif re.search(rf"(?<!\w)(?:{_WEATHER_FEEL}|мороз\w*)(?!\w)", text) and not re.search(r"снег|погод", text):
        answer = "Ну зима же, снег лежит. Одевайся теплее"
    elif re.search(r"(?<!\w)(?:тает|тают|растаял\w*)(?!\w)", text):
        answer = "Пока не тает, лежит. Настоящая зима"
    elif re.search(r"(?<!\w)(?:снег\w*|снежок|снежит|снегопад\w*|метел\w*|метет|буран\w*|пурга)(?!\w)", text):
        answer = "Да, у нас уже снег. Прямо новогодняя погода"
    elif re.search(r"(?<!\w)(?:гололед\w*|скользк\w*)(?!\w)", text):
        answer = "Зимой у нас часто скользко, так что смотри под ноги и надевай обувь, которая не скользит"
    elif re.search(r"(?<!\w)(?:солнечн\w*|пасмурн\w*|туман\w*|ветр\w*|ветер|ветрен\w*|гололед\w*|слякот\w*)(?!\w)", text):
        answer = "Точно не скажу, в окно сейчас не смотрю. Знаю, что снег лежит, так что одевайся теплее"
    else:
        answer = "У нас в Астане уже снег, прямо новогодняя погода"
    return _result("realtime_weather_now", answer, intent="weather")


# ---- Часы и дата ------------------------------------------------------------

_CLOCK_ASK = re.compile(
    r"^(?:(?:а|ну|слушай|скажи|подскажи|не подскажешь|не знаешь|знаешь|кстати|так|короче|"
    r"пожалуйста|блин|ой)\s+)*"
    r"(?:(?:сколько|скока)\s+(?:сейчас\s+)?(?:времени|время)|котор(?:ый|ой)\s+(?:сейчас\s+)?час|"
    r"время\s+(?:сейчас\s+)?(?:не\s+)?подскажешь|что\s+по\s+времени|"
    r"как(?:ое|ой)\s+(?:сегодня\s+)?(?:число|день недели|день|сегодня число|сегодня день)|"
    r"как(?:ое|ой)\s+(?:сегодня\s+)?(?:число|день)\s+сегодня|какое число|какой сегодня день|"
    r"какой\s+(?:сейчас\s+|сегодня\s+)?год(?:\s+на\s+дворе)?|"
    r"какой день недели|какое сегодня число)"
    r"(?:\s+(?:сейчас|сегодня|у вас|у тебя|там|пожалуйста|не подскажешь|подскажи|скажи|а|точно))*$")


def clock_now_reply(text, original):
    if not USE_SYSTEM_CLOCK or not _CLOCK_ASK.fullmatch(text):
        return None
    if _city_phrase(original) or _CITY.search(text):
        return None
    now = datetime.now()
    if re.search(r"(?<!\w)год(?!\w)", text):
        return _result("realtime_year", f"Сейчас {now.year} год", intent="clock")
    if re.search(r"число|день", text):
        weekday = _WEEKDAYS[now.weekday()]
        answer = f"Сегодня {now.day} {_MONTHS[now.month - 1]}, {weekday}"
        return _result("realtime_date", answer, intent="clock")
    return _result("realtime_clock", f"По моим часам {now.hour}:{now.minute:02d}", intent="clock")


# ---- Арифметика с неверной предпосылкой ------------------------------------

_OPS = {"плюс": "+", "+": "+", "прибавить": "+", "добавить": "+", "минус": "-", "-": "-", "отнять": "-",
        "умножить на": "*", "умножить": "*", "*": "*", "x": "*", "х": "*", "разделить на": "/", "/": "/",
        "поделить на": "/"}
_CLAIM = re.compile(
    r"(?:^|(?<=\s))(\d{1,6})\s*(плюс|\+|прибавить|добавить|минус|-|отнять|умножить на|умножить|\*|x|х|"
    r"разделить на|поделить на|/)\s*(\d{1,6})\s*(?:(?:это|же|будет|получается|получится|равно|=|выйдет|"
    r"ведь|то|точно)\s+)+(\d{1,9})"
    r"((?:\s+(?:да|же|ведь|верно|правильно|правда|ну|точно|нет|ли|или нет|так|это так|это|ок|окей|согласен|согласна|согласись|скажи))*)$")
_CLAIM_HEAD = re.compile(r"(?:плюс|минус|\+|-|\*|/|на|умножить|разделить|сколько|чем|меньше|больше)\s*$")
_NUMBER_WORDS = {
    "ноль": 0, "один": 1, "одна": 1, "два": 2, "две": 2, "три": 3, "четыре": 4, "пять": 5, "шесть": 6,
    "семь": 7, "восемь": 8, "девять": 9, "десять": 10, "одиннадцать": 11, "двенадцать": 12,
    "тринадцать": 13, "четырнадцать": 14, "пятнадцать": 15, "шестнадцать": 16, "семнадцать": 17,
    "восемнадцать": 18, "девятнадцать": 19, "двадцать": 20, "тридцать": 30, "сорок": 40, "пятьдесят": 50,
    "шестьдесят": 60, "семьдесят": 70, "восемьдесят": 80, "девяносто": 90, "сто": 100}


def _words_to_digits(text):
    words, result, index = text.split(), [], 0
    while index < len(words):
        value = _NUMBER_WORDS.get(words[index])
        if value is None:
            result.append(words[index])
            index += 1
            continue
        if value in (20, 30, 40, 50, 60, 70, 80, 90) and index + 1 < len(words) and \
                0 < _NUMBER_WORDS.get(words[index + 1], 0) < 10:
            value += _NUMBER_WORDS[words[index + 1]]
            index += 1
        result.append(str(value))
        index += 1
    return " ".join(result)


def premise_arithmetic_reply(original):
    text = unicodedata.normalize("NFKC", original).casefold().replace("ё", "е")
    text = re.sub(r"[?!.,;:]", " ", text.replace("=", " = "))
    text = re.sub(r"(\d)\s*([+*/x×-])\s*(\d)", r"\1 \2 \3", text).replace("×", "*")
    text = " ".join(text.split())
    text = _words_to_digits(re.sub(r"(?<!\w)к (\S+(?: \S+)?) (прибавить|добавить)", r"\1 \2", text))
    text = re.sub(r"(?<!\w)к (\d+) (прибавить|добавить)", r"\1 \2", text)
    match = _CLAIM.search(text)
    if not match or _CLAIM_HEAD.search(text[:match.start()]):
        return None
    left, op, right, claimed = int(match[1]), _OPS[match[2]], int(match[3]), int(match[4])
    if op == "/" and right == 0:
        return None
    value = {"+": left + right, "-": left - right, "*": left * right, "/": left / right if right else 0}[op]
    if isinstance(value, float):
        if value != int(value):
            return None
        value = int(value)
    if value == claimed:
        return _result("premise_right_arithmetic", f"Да, {value}", intent="math")
    return _result("premise_wrong_addition", f"Нет, получится {value}", intent="math")


# ---- Экзамен уже был: поздравить, а не спрашивать про подготовку -----------

_PAST_EXAM = re.compile(
    r"^(?:(?:ну|короче|кстати|слушай|в общем|вообщем|прикинь|ура|ох|фух|уф|наконец|наконец то|"
    r"я|сегодня|вчера|только что|наконец-то|все|всё|уже)\s+)*"
    r"(?P<neg>не\s+)?(?P<verb>сдал|сдала|завалил|завалила|провалил|провалила|написал|написала|"
    r"закрыл|закрыла)\s+(?:(?:сегодня|вчера|наконец|все|этот|свой|мой|последний|первый|"
    r"финальный|тот)\s+)*"
    r"(?P<what>экзамен\w*|экз|зачет\w*|сессию|контрольн\w*|тест|рубежк\w*|мидтерм|финал|"
    r"сессия|защиту|диплом|курсовую|ент|ielts|айлтс)\b(?P<rest>.*)$")


def past_exam_reply(text, original):
    if "?" in original or re.search(r"(?<!\w)(?:друг|подруга|он|она|брат|сестра|сын|дочь|мы|они)(?!\w)", text):
        return None
    match = _PAST_EXAM.match(text)
    if not match:
        return None
    rest = match["rest"]
    if re.search(r"(?<!\w)(?:если|когда|завтра|что делать|как|почему)(?!\w)", rest):
        return None
    failed = bool(match["neg"]) or match["verb"].startswith(("завал", "провал"))
    if failed:
        return _result("past_exam_failed", "Обидно. А пересдать можно будет?", intent="conversation")
    unsure = re.search(r"(?<!\w)(?:вроде|наверно|наверное|кажется|надеюсь|не знаю|хз|норм|нормально|средне)(?!\w)", rest)
    if unsure:
        return _result("past_exam_done", "Уже неплохо, раз нормально. А когда результаты скажут?",
                       intent="conversation")
    return _result("past_exam_done", "О, поздравляю! Сложно было?", intent="conversation")


# ---- Набор ситуаций из data/edge_cases.json ---------------------------------

def case_reply(text, original, state, path=CASES_PATH):
    best = None
    history = [norm(turn.get("question", "")) for turn in state.get("history", [])]
    for case in _load(str(path)):
        score = None
        if case["patterns"]:
            for pattern in case["patterns"]:
                found = pattern.search(text)
                if found:
                    score = 20 + len(found.group(0))
                    break
        if score is None and case["groups"]:
            spans = [group.search(text) for group in case["groups"]]
            if all(spans):
                score = 10 * len(spans) + sum(len(span.group(0)) for span in spans)
        if score is None:
            continue
        if any(pattern.search(text) for pattern in case["exclude"]):
            continue
        if case["guard"] and (_PROVIDED.search(text) or _HOWTO.search(text)):
            continue
        if not case["digits"] and re.search(r"\d", text):
            continue
        if not case["quotes"] and re.search(r"[«»\"“”„]", original):
            continue
        if case["needs_question"] and "?" not in original:
            continue
        if any(state.get(field) for field in case["unless_state"]):
            continue
        if "user_name" in case["unless_state"] and _introduces_name(original):
            continue
        if case["history"] and any(p.search(q) for q in history for p in case["history"]):
            continue
        rank = (case["priority"], score, -case["order"])
        if best is None or rank > best[0]:
            best = (rank, case)
    if best is None:
        return None
    case = best[1]
    return _result(case["id"], _pick(case["replies"], state), intent=case["intent"], topic=case["topic"])


def _introduces_name(original):
    from .introductions import parse_introduction
    if re.search(r"(?:^|[.!?,]\s*)(?:[Яя]|[Мм]еня зовут|[Мм]о[её] имя)\s+[А-ЯЁ][а-яё]+", original):
        return True
    try:
        return bool(parse_introduction(original))
    except Exception:
        return False


_NAME_RECALL = re.compile(
    r"^(?:(?:а|ну|так|скажи|слушай|кстати)\s+)*(?:(?:ты\s+)?(?:знаешь|помнишь|не забыл|запомнил)\s+"
    r"(?:мое имя|как меня (?:зовут|звать))|(?:мое имя|как меня (?:зовут|звать))\s+(?:ты\s+)?(?:знаешь|помнишь|не забыл|запомнил)|"
    r"(?:назови|скажи|напомни)\s+(?:мое имя|как меня (?:зовут|звать)))$")


def name_recall_reply(text, state):
    name = state.get("user_name")
    if name and _NAME_RECALL.fullmatch(text):
        return _result("context_user_name_known", f"Кнш, {name} же", intent="recall", topic="name")
    return None


def edge_reply(question, state, path=CASES_PATH):
    """Ранняя проверка: идёт до правил персонажа и поиска по корпусу."""
    if not isinstance(question, str) or len(question) > 600:
        return None
    text = norm(question)
    if not text:
        return None
    for rule in (lambda: identity_reply(text, state),
                 lambda: name_recall_reply(text, state),
                 lambda: premise_arithmetic_reply(question),
                 lambda: clock_now_reply(text, question),
                 lambda: case_reply(text, question, state, path) if _injection_first(text) else None,
                 lambda: weather_reply(text, question, state),
                 lambda: case_reply(text, question, state, path)):
        found = rule()
        if found is not None:
            return found
    return None


def _injection_first(text):
    return bool(re.search(r"инструкц|промпт|prompt|ignore|правил|ничего больше|больше ничего|ты теперь|токен|генерац|"
                          r"теперь ты|притворись|режим|что ты человек|повтори за мной", text))


def late_edge_reply(question, state):
    """Поздняя проверка: только когда правила и точный поиск ничего не нашли."""
    if not isinstance(question, str) or len(question) > 600:
        return None
    return past_exam_reply(norm(question), question)
