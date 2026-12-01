import re

from .arithmetic import _small_integer


_MONEY = r"(?:\d{1,6}|[а-я]+(?: [а-я]+){0,3}?) (?:тенге|рубль|рубля|рублей|сом|сома|сомов)"
_EXTRA = r"\b(?:лишн(?:ие|их|ее|ий|яя|юю|ей|его)|больше[, ]+чем (?:нужно|положено))\b"
_SHORT = r"\b(?:недода[а-я]+|недоста[ею]т|не хватает|меньше[, ]+чем (?:нужно|положено))\b"
_SPEAK = r"\b(?:что (?:ты |бы ты |мне )?(?:скажешь|сказать|сказал)|как (?:это )?(?:вежливо )?сказать|какой (?:одной )?фразой)\b"
_ACT = r"\b(?:как (?:ты )?поступишь|что (?:ты )?(?:сделаешь|будешь делать))\b"


def _amount(text):
    # The price or the amount paid can be mentioned in the same question.
    # Take only a sum syntactically attached to the discrepancy.
    match = re.search(rf"(?:лишн(?:ие|их|ий|ее)|недодали|недодал[аи]?|не хватает) ({_MONEY})\b", text)
    if match:
        words = match[1].split()
        if _small_integer(words[:-1]) is not None:
            return match[1]
    return None


def change_reply(text, last_topic):
    short_request = re.fullmatch(r"(?:а )?(?:одной фразой|(?:можно )?покороче|как (?:это )?сказать короче)[?!. ]*", text)
    prior = re.fullmatch(r"change:(buyer|seller):(extra|short)", last_topic or "")
    if short_request and prior:
        role, direction = prior.groups()
        amount = None
    else:
        text = re.sub(r'«[^»]*»|"[^"]*"', "", text)
        if not re.search(r"\b(?:сдач[аиуе]|сдачей)\b", text) or not re.search(_SPEAK + "|" + _ACT, text):
            return None
        if not re.search(r"\b(?:касс(?:ир[а-я]*|[аеуы])|покупател[а-я]*|магазин[а-я]*|монет[а-я]*|"
                         r"тенге|рубл[а-я]*|сом(?:а|ов)?|лишнюю сдачу|недодали сдачу)\b", text):
            return None
        if re.search(r"\bне (?:дал[аи]?|выдал[аи]?|лишн[а-я]*|недодал[аи]?)\b|\bничего лишнего\b|"
                     r"\bне было\b|\b(?:другу|брату|сестре|подруге|ему|ей) (?:лишн|сдач)", text):
            return None
        seller = bool(re.search(r"\b(?:(?:ты|я) кассир|(?:ты|я) (?:(?:работаешь|работаю) )?за кассой|(?:ты|я) (?:случайно )?"
                                r"(?:выдал|дал|недодал) покупателю)\b", text))
        buyer = bool(re.search(r"\b(?:дал[аи]?|выдал[аи]?|вернул[аи]?|недодал[аи]?) (?:мне|тебе)\b|"
                               r"\b(?:мне|тебе) (?:(?:на кассе|в магазине|случайно) ){0,2}"
                               r"(?:дал[аи]?|выдал[аи]?|вернул[аи]?|недодал[аи]?)\b|"
                               r"\b(?:сказать|скажешь|обратиться) (?:к )?кассиру\b|"
                               r"\bвернешь (?:лишнюю )?сдачу\b", text))
        if not seller and not buyer:
            return None
        extra, short = bool(re.search(_EXTRA, text)), bool(re.search(_SHORT, text))
        if extra == short:
            return None
        role, direction = ("seller" if seller else "buyer"), ("extra" if extra else "short")
        amount = _amount(text)
    if role == "buyer" and direction == "extra":
        answer = f"Кажется, вы дали мне на {amount} больше, возьмите, пожалуйста" if amount else "Тут лишняя сдача, возьмите, пожалуйста"
    elif role == "buyer":
        answer = f"Проверьте, пожалуйста, по-моему, тут на {amount} меньше" if amount else "Давайте пересчитаем сдачу, кажется, тут меньше, чем нужно"
    elif direction == "extra":
        answer = "Извините, я ошибся со сдачей, давайте пересчитаем"
    else:
        answer = "Извините, я вам недодал сдачу, сейчас верну разницу"
    return answer, f"change:{role}:{direction}"
