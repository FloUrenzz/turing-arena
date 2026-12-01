"""Interpret explicitly quoted praise or criticism against a stated outcome."""
import re


_QUOTE = re.compile(r'[«"]([^«»"\n]{1,90})[»"]')
_SPEAKER = re.compile(r"(?:\s*,?\s*(?:и |а )?)?(?:(?:[А-ЯЁ][а-яё-]+|он|она) )?"
                      r"(?:сказал[аи]?|заметил[аи]?|произнес(?:ла)?|выдал[аи]?|говорит)\s*:\s*$")
_PRAISE = re.compile(r"\b(?:повезло|повез[её]т|отличн[а-яё]*|прекрасн[а-яё]*|замечательн[а-яё]*|"
                     r"чудесн[а-яё]*|удачн[а-яё]*|вот это удача|как вовремя)\b")
_CRITICISM = re.compile(r"\b(?:ужасн[а-яё]*|кошмар[а-яё]*|безобрази[а-яё]*|невезени[а-яё]*)\b")
_LOSS = re.compile(r"\b(?:залил[аи]?|промок[а-яё]*|зажевал[аи]?|порвал[а-яё]*|сломал[а-яё]*|"
                   r"сорвал[а-яё]*|опоздал[аи]?|потерял[аи]?|застрял[аи]?|отменил[аи]?|разбил[а-яё]*)\b")
_GAIN = re.compile(r"\b(?:успел[аи]?|починил[аи]?|устранил[аи]?|выиграл[аи]?|победил[аи]?|"
                   r"прош[её]л мимо|остал[а-яё]* сух[а-яё]*|вовремя доставил[аи]?)\b")
_ASK = re.compile(r"как (?:(?:ты|теперь|тогда|бы|в таком случае) ){0,3}(?:понимаешь|понимать|понять|воспринять)|"
                  r"ирони|насмешк|сарказм|всерь[её]з|искренн|шутит")
_TARGETS = (
    (r"погод", r"дожд|палатк|снег|ветер|ливень|солнц|погода"),
    (r"сервис|обслуживан", r"принтер|печать|ремонт|поломк|достав|заказ|официант|обслуживан|сервис"),
    (r"звук|запись", r"микрофон|запис|звук|колонк"),
    (r"вовремя|пунктуальн", r"опозда|успе|срок|достав|застря"),
)


def _polarity(text, positive, negative):
    signs = set()
    for pattern, sign in ((positive, 1), (negative, -1)):
        for match in pattern.finditer(text.lower()):
            negated = re.search(r"\bне\s+$", text[:match.start()], re.I)
            signs.add(-sign if negated else sign)
    return signs.pop() if len(signs) == 1 else 0


def _recent_words(state):
    for turn in reversed(state.get("history", [])):
        if turn.get("intent") != "tone":
            break
        words = _QUOTE.findall(turn["question"])
        if len(words) == 1:
            return words[0]
    return None


def tone_reply(question, state):
    if len(question) > 500:
        return None
    quoted = list(_QUOTE.finditer(question))
    if len(quoted) == 1:
        quote = quoted[0]
        if not _ASK.search(question[quote.end():].lower()):
            return None
        scene = _SPEAKER.sub("", question[:quote.start()]).strip(" ,.!:")
        words = quote[1]
    elif not quoted and state.get("last_intent") == "tone":
        same = re.search(r"\b(?:те же слова|т[уа] же фраз[ау]|эт[аи] (?:же )?слов[ао])\b", question, re.I)
        if not same or not _ASK.search(question.lower()):
            return None
        scene = re.split(r"[.!?]\s+", question[:same.start()])[0].strip(" ,.!?:")
        scene = re.sub(r"^.*?наоборот:\s*|^(?:а )?если\s+", "", scene, count=1, flags=re.I)
        words = _recent_words(state)
        if not words:
            return None
    else:
        return None
    tone = _polarity(words, _PRAISE, _CRITICISM)
    if not tone:
        return None
    outcome = _polarity(scene, _GAIN, _LOSS)
    same_subject = [bool(re.search(context, scene, re.I)) for target, context in _TARGETS
                    if re.search(target, words, re.I)]
    if not same_subject:
        # A generic exclamation can refer to the whole event. Praise of an
        # unrelated named object cannot establish irony from a nearby mishap.
        generic = re.fullmatch(r"(?:ну и |вот это |просто |как же )?(?:(?:не )?повезло(?: нам| мне)?|"
                               r"удача|отлично|прекрасно|замечательно|кошмар|невезение)[.!? ]*", words, re.I)
        if not generic:
            outcome = 0
    elif not all(same_subject):
        outcome = 0
    if not outcome or not scene or len(scene) > 145:
        return "Не уверен, что это насмешка. Что именно обрадовало или расстроило говорящего?"
    evidence = scene[0].upper() + scene[1:]
    if outcome == tone:
        return f"Скорее всерьёз. {evidence}. Такая реакция вполне понятна"
    if tone > 0 and re.search(r"повезло|удача", words, re.I):
        return f"{evidence}. Какое уж тут везение? По-моему, это ирония"
    if tone > 0:
        return f"Похоже на иронию. {evidence}. Слова звучат как похвала, а на деле это жалоба"
    return f"Похоже, это шутка. {evidence}, так что ругаться вроде бы не на что"
