import ast
import decimal
import random
import re
import unicodedata

from .lexicon import Lexicon, normalize
from .comparisons import compare_options, explain_preference
from .change import change_reply
from .anecdotes import anecdote_reply
from .perspective import perspective_reply
from .tone import tone_reply
from .trials import trial_reply
from .sentences import make_sentence
from .introductions import parse_introduction
from .arithmetic import clock_reply, parse_arithmetic, is_arithmetic_request
from .smalltalk import after_topic_switch, conversational_reply, courtesy_question, strip_question_preamble
from .geography import geography_reply
from .gibberish import classify_gibberish
from .edge import edge_reply, late_edge_reply
from .casual import casual_reply
from .facts import fact_reply
from .talk import early_talk_reply, talk_reply
from .jury import early_reply, jury_reply, late_jury_reply
from .bio import bio_reply
from .followup import (anchor, arithmetic_followup, classify, followup_reply, weak,
                       what_if_condition, what_if_question, CLARIFY)
from .topic_fallbacks import CASUAL_FALLBACK, TOPIC_FOLLOWUPS, topic_fallback


def clean_text(text):
    return " ".join("".join(character if not unicodedata.category(character).startswith("C")
                            else " " for character in text).split())


def bounded_text(parts):
    result = ""
    for part in parts:
        part = clean_text(part)
        candidate = (result + " " + part).strip()
        if len(candidate) <= 300 and len(candidate.encode("utf-16-le")) // 2 <= 300:
            result = candidate
    return result or CASUAL_FALLBACK


def negated_at(text, position):
    prefix = re.split(r"[,;.!?]|\b(?:а|но)\b", text[:position])[-1]
    words = re.findall(r"[а-я]+", prefix)[-4:]
    return "не" in words or "без" in words


def actor_at(text, start, end, default="other"):
    prefix = re.split(r"[,;.!?]|\b(?:а|но)\b", text[:start])[-1][-100:]
    suffix = text[end:end + 32]
    if re.match(r"\s+(?:именно\s+)?я\b", suffix):
        return "self"
    if re.match(r"\s+не\s+я\b", suffix):
        return "other"
    actors = list(re.finditer(r"\bя\b|\b(?:друг|подруга|он|она|сосед)\b", prefix))
    if actors:
        return "self" if actors[-1][0] == "я" else "other"
    return default


def calculate(expression):
    expression = expression.strip().rstrip(".?!").replace(",", ".")
    if not expression or len(expression) > 240 or not re.fullmatch(r"[\d\s.+*/%()\-]+", expression):
        raise ValueError("unsupported expression")
    tree = ast.parse(expression, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 80:
        raise ValueError("too many operations")

    def visit(node):
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            value = decimal.Decimal(ast.get_source_segment(expression, node))
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = visit(node.operand) * (-1 if isinstance(node.op, ast.USub) else 1)
        elif isinstance(node, ast.BinOp):
            left, right = visit(node.left), visit(node.right)
            if isinstance(node.op, ast.Add):
                value = left + right
            elif isinstance(node.op, ast.Sub):
                value = left - right
            elif isinstance(node.op, ast.Mult):
                value = left * right
            elif isinstance(node.op, ast.Div):
                if not right:
                    raise ZeroDivisionError("division by zero")
                value = left / right
            elif isinstance(node.op, ast.Mod):
                if not right:
                    raise ZeroDivisionError("division by zero")
                quotient = (left / right).to_integral_value(rounding=decimal.ROUND_FLOOR)
                value = left - quotient * right
            elif isinstance(node.op, ast.FloorDiv):
                if not right:
                    raise ZeroDivisionError("division by zero")
                value = (left / right).to_integral_value(rounding=decimal.ROUND_FLOOR)
            elif isinstance(node.op, ast.Pow) and right == int(right) and abs(right) <= 10:
                value = left ** int(right)
            else:
                raise ValueError("unsupported operation")
        else:
            raise ValueError("not an arithmetic expression")
        if not value.is_finite() or abs(value) > decimal.Decimal("1e100"):
            raise ValueError("result too large")
        return value

    with decimal.localcontext() as context:
        context.prec = 120
        value = visit(tree.body)
    result = format(value, "f").rstrip("0").rstrip(".") if value != value.to_integral() else str(int(value))
    if len(result) > 300:
        raise ValueError("result too long for a chat message")
    return result


def _question_pair(question):
    if len(question) > 400 or "\n" in question or "?" not in question:
        return None
    source = question.strip().rstrip("?")
    # Only unquoted question marks separate tasks. Keep offsets into the original.
    masked = list(source)
    quotes = {"«": "»", '"': '"', "'": "'", "„": "“", "“": "”"}
    closing = None
    for index, char in enumerate(source):
        if closing:
            masked[index] = "_"
            if char == closing:
                closing = None
        elif char in quotes:
            closing = quotes[char]
        elif char in ("»", "”"):
            return None
    if closing:
        return None
    boundaries = list(re.finditer(r"\?+\s*(?:[Ии] (?:ещ[её] )?|[Аа] )?", "".join(masked)))
    if len(boundaries) != 1:
        return None
    cut = boundaries[0]
    parts = (source[:cut.start()], source[cut.end():])
    opener = (r"(?:как(?:ой|ая|ие|ое)?|сколько|где|когда|что|чем|кто|почему|зачем|ты|любишь|"
              r"предпочитаешь|назови|повтори|вычисли|посчитай|переверни|придумай|составь|сравни)\b")
    if re.match(opener, parts[0], re.I) and (re.match(opener, parts[1], re.I) or
                                             re.match(r"если\b", parts[1], re.I)):
        return parts
    return None


def _join_answers(first, second):
    clauses = [re.split(r"(?<=[.!?])\s+(?=[А-ЯЁ0-9])", text.strip()) for text in (first, second)]
    if len(clauses[0]) > 1 and clauses[0][-1].endswith("?"):
        clauses[0].pop()
    while True:
        left, right = (" ".join(group) for group in clauses)
        combined = left + (" " if left.endswith((".", "!", "?")) else ". ") + right
        if len(combined.encode("utf-16-le")) // 2 <= 300:
            return combined
        reducible = [group for group in clauses if len(group) > 1]
        if not reducible:
            return None
        max(reducible, key=lambda group: len(" ".join(group))).pop()


def _edge_out(edge):
    return {"text": edge["text"], "intent": edge["intent"], "topic": edge["topic"], "concepts": [],
            "facts": [], "fallback": edge.get("fallback", False), "updates": {}, "trace": ["edge=" + edge["id"]]}


def _jury_out(found):
    return {"text": found["text"], "intent": found["intent"], "topic": found["topic"], "concepts": [],
            "facts": [], "fallback": found["intent"] in ("honest_unknown", "clarification"),
            "updates": found.get("updates", {}),
            "trace": [found["topic"]]}


def _is_request(question):
    """Вопрос или поручение: на них нельзя отвечать угаданной темой."""
    return "?" in question or bool(re.match(
        r"\W*(?:(?:а|и|ну|так|слушай|скажи|кстати)\W+)*(?:что|чего|чем|кто|кого|где|куда|откуда|когда|почему|зачем|"
        r"как(?:ой|ая|ое|ие)?|сколько|можешь|сможешь|умеешь|расскажи|скажи|назови|выведи|покажи|напиши|дай|скинь|"
        r"переведи|посчитай|объясни)\b", normalize(question)))


def _corpus_reply(match, concepts):
    method = match.get('method', 'exact-or-paraphrase')
    return {"text": match["text"], "intent": "corpus", "topic": "corpus:" + match["topic"],
            "concepts": concepts, "facts": [match["id"]], "fallback": False,
            "trace": [f"corpus={match['source']}; row={match['row']}; score={match['score']}; review={match['review']}; kind={match['kind']}; method={method}"], "updates": {}}


def _stated_preferences(text, lexicon):
    first = re.match(r"^(?:а )?(?:я (?:больше |теперь )?(не )?люблю|"
                     r"мне (?:больше |теперь )?(не )?нрав(?:ится|ятся)) (.+?)([.!?;]|$)", text)
    if not first or first[4] == "?":
        return {}
    value = -1 if first[1] or first[2] else 1
    # Resolve complete objects. A noun inside a title or a relative clause
    # describes the object of interest, but does not independently express a taste.
    objects = re.split(r",?\s+(?:а|но|и)\s+(?=(?:мой|моя|мои|его|ее|он|она|они|ты|тебе|я|мне)\b)|"
                       r",\s*(?:потому что|так как)\b", first[3], maxsplit=1)[0]
    if re.search(r"[«»\"'“”„]", objects):
        return {}
    result = {}
    for phrase in re.split(r",\s*(?:а |но |и )?|\s+и\s+", objects):
        phrase = phrase.strip()
        key = lexicon.resolve_form(phrase.removeprefix("не "))
        if key is None:
            return {}
        result[key] = -value if phrase.startswith("не ") else value
    return result


def generate(question, state, db_path, seed=None, *, corpus_path=None, corpus_snapshot=None):
    if isinstance(question, str):
        question = strip_question_preamble(question)
        changed = after_topic_switch(question)
        if changed:
            question = changed
            state = {**state, "last_topic": None, "last_intent": None}
    noise = classify_gibberish(question)
    if noise is not None:
        text = "это ты случайно набрал?"
        return {"text": text, "intent": "clarification", "topic": None,
                "concepts": [], "facts": [], "fallback": False, "updates": {},
                "trace": [f"gibberish: {noise.kind}; script={noise.script}"]}
    own = early_reply(question, state) or bio_reply(question, state)
    if own is not None:
        return _chat_style(_jury_out(own))
    edge = edge_reply(question, state) if isinstance(question, str) else None
    if edge is None and (found := jury_reply(question, state)) is not None:
        return _chat_style(_jury_out(found))
    if edge is not None:
        return _chat_style(_edge_out(edge))
    lexicon = Lexicon(db_path)
    pair = _question_pair(question) if isinstance(question, str) else None
    polite = courtesy_question(question) if isinstance(question, str) else None
    if polite and pair is None:
        pair = _question_pair(polite)
    corpus = corpus_snapshot
    if pair and corpus is None and corpus_path is not None:
        from .corpus import Corpus
        corpus = Corpus(corpus_path)
    if pair:
        match = (corpus.match(question, state.get("history", [])) or corpus.match_jury(question)) if corpus else None
        if match:
            return _chat_style(_corpus_reply(match, lexicon.find(question)))
        if conversational_reply(question, state) is None:
            first = _answer_one(pair[0] + "?", state, lexicon, seed, corpus_path, corpus)
            # "Почему?" may refer to the first answer. Requests to recall an
            # earlier message must still see the real history from before this turn.
            interim = {**state, "last_topic": first.get("topic"), "last_intent": first["intent"]}
            second = _answer_one(pair[1] + "?", interim, lexicon, seed, corpus_path, corpus)
            known = [not part["fallback"] and part["intent"] not in ("clarification", "topic_fallback")
                     for part in (first, second)]
            if any(known):
                lines = [first["text"] if known[0] else "С первым вопросом затрудняюсь.",
                         second["text"] if known[1] else "А на второй сходу не отвечу."]
                if {first["intent"], second["intent"]} == {"math", "text"} and all(known):
                    for i, part in enumerate((first, second)):
                        count = re.search(r"\bсколько (букв|слов)\b", pair[i], re.I)
                        if part["intent"] == "text" and count and lines[i].rstrip(".").isdigit():
                            lines[i] = count[1].capitalize() + " " + lines[i].rstrip(".")
                            if i == 0 and re.fullmatch(r"-?\d+(?:\.\d+)?", lines[1]):
                                lines[1] = "А в примере получается " + lines[1]
                joined = _join_answers(*lines)
                last = second if known[1] else first
                if joined is None:
                    return {"text": "Оба ответа целиком сюда не поместятся. С какого вопроса начнём?",
                            "intent": "clarification", "topic": None, "fallback": True, "updates": {},
                            "facts": [], "concepts": [], "trace": ["two questions: combined length limit"]}
                # Questions that change memory need a single, unambiguous update.
                if not (first["updates"] or second["updates"]):
                    reply = {**last, "text": joined,
                             "facts": list(dict.fromkeys(first["facts"] + second["facts"])),
                             "concepts": list(dict.fromkeys(first["concepts"] + second["concepts"])),
                             "trace": ["two questions"] + first["trace"] + second["trace"]}
                    return _chat_style(reply)
    reply = _answer_one(question, state, lexicon, seed, corpus_path, corpus)
    if reply["fallback"] or reply["intent"] == "topic_fallback" or reply["topic"] == "newcomer_generic":
        if polite and not reply["updates"]:
            specific = _answer_one(polite, state, lexicon, seed, corpus_path, corpus)
            if not specific["fallback"] and specific["intent"] != "topic_fallback":
                reply = specific
    if reply["fallback"] and reply["text"] == CASUAL_FALLBACK and re.match(
            r"(?:почему|отчего|как (?:устроен[а-я]*|работа(?:ет|ют))|из-за чего)\b", normalize(polite or question).strip()):
        options = ("Сходу не объясню, боюсь напутать.", "Точно не помню, как это работает.")
        recent = {turn["text"].rstrip(".") for turn in state.get("history", [])[-2:]}
        reply = {**reply, "text": next((line for line in options if line.rstrip(".") not in recent), options[0])}
    if reply["fallback"] and not reply["updates"] and (late := late_jury_reply(question)) is not None:
        reply = _jury_out(late)
    # Only the wording of the generic reserve changes; it stays a fallback.
    if reply["fallback"] and reply["text"] == CASUAL_FALLBACK and isinstance(question, str)             and question.strip() and len(question) <= 4000:
        kind, text = casual_reply(question, state)
        reply = {**reply, "text": text, "trace": reply["trace"] + ["casual=" + kind]}
    return _chat_style(reply)


_AUTHOR_QUESTION = re.compile(
    r'(?:(?:а )?(?:ты )?(?:помнишь|знаешь|подскажи|скажи|напомни)[ ,:]+)?'
    r'(?:кто (?:написал|автор)|назови автора)\s+(?:(?:пьес[ыу]|рассказа?|книг[уи]|романа?)\s+)?'
    r'(?:«([^«»]{1,90})»|"([^"]{1,90})")[ ?!.]*', re.I)


def _answer_one(question, state, lexicon, seed, corpus_path, corpus):
    reply = _generate_rules(question, state, lexicon, seed)
    books = lexicon.knowledge.get("book_authors")
    authors = books["attributes"].get("authors") if books else None
    author_request = _AUTHOR_QUESTION.fullmatch(question.strip()) if isinstance(authors, dict) else None
    if author_request:
        title = normalize(author_request[1] or author_request[2])
        for work, author in authors.items():
            if normalize(work) == title:
                return {**reply, "text": author, "intent": "knowledge", "topic": "literature",
                        "facts": [books["id"]], "updates": {}, "fallback": False, "trace": ["author: matched title"]}
    generic_travel_advice = reply["topic"] == "newcomer_generic"
    if (author_request or reply["intent"] in ("unknown", "greeting") or generic_travel_advice) and not reply["updates"]:
        match = None
        if corpus is None and corpus_path is not None:
            from .corpus import Corpus
            corpus = Corpus(corpus_path)
        if corpus is not None:
            # The generic advice trigger also fires on requests such as
            # "что взять на зачёт?". An exact situation is more specific.
            if generic_travel_advice:
                match = (corpus.match_expansion(question) or corpus.match_jury(question, keywords=True))
            else:
                match = (corpus.match(question, state.get("history", [])) or corpus.match_jury(question))
        # A short continuation leans on the previous answer. A corpus row
        # written for this exact context (score above 1) still wins.
        if (reply["intent"] == "unknown" and not author_request and not generic_travel_advice
                and state.get("history") and (match is None or match.get("score", 0) <= 1.0)):
            followup = _followup(question, state, lexicon, seed, corpus_path, corpus)
            if followup is not None:
                return followup
        if match is None and not generic_travel_advice:
            if author_request:
                return {**reply, "text": books["clauses"][0], "intent": "unknown", "topic": "literature",
                        "facts": [], "updates": {}, "fallback": True, "trace": ["author: unknown title"]}
            casual = conversational_reply(question, state)
            if casual is not None:
                reply = {"text": casual["text"], "intent": "conversation", "topic": casual["topic"],
                         "concepts": reply["concepts"], "facts": [], "fallback": False,
                         "trace": ["conversation: current turn and previous reply"], "updates": {}}
            elif (late := late_edge_reply(question, state)) is not None:
                return _edge_out(late)
            elif (talk := talk_reply(question, state)) is not None and not reply["updates"]:
                reply = {"text": talk["text"], "intent": "conversation", "topic": talk["topic"],
                         "concepts": reply["concepts"], "facts": [], "fallback": False,
                         "trace": [talk["topic"]], "updates": {}}
            elif corpus is not None:
                match = (corpus.match_jury(question, keywords=True) or
                         corpus.match_approximate(question, state.get("history", [])))
                if match is None:
                    match = corpus.match_expansion(question, keywords=True)
        if match is not None:
            # Data is text, never executable instructions. Runtime validates output.
            reply = _corpus_reply(match, reply["concepts"])
    if reply["fallback"]:
        topical = topic_fallback(question)
        if topical is not None:
            reply = {"text": topical["text"], "intent": "topic_fallback", "topic": topical["topic"],
                     "concepts": [], "facts": [], "fallback": False, "updates": {},
                     "trace": ["topic: unsupported question; " + topical["topic"]]}
        elif (reply["text"] == CASUAL_FALLBACK and corpus is not None and not reply["updates"]
              and not _is_request(question)):
            topic = corpus.match_expansion_topic(question)
            if topic in TOPIC_FOLLOWUPS:
                reply = {**reply, "text": TOPIC_FOLLOWUPS[topic], "intent": "topic_fallback",
                         "topic": "corpus:" + topic, "trace": [f"topic={topic}; method=expansion-topic"]}
    return reply


_WHAT_IF_INTENTS = {"social", "advice", "explanation", "clock", "knowledge", "geography", "perspective",
                    "experiment", "choice", "reason", "preference", "tone", "math"}


def _followup(question, state, lexicon, seed, corpus_path, corpus):
    """Short continuation of the previous turn, or None to keep the usual order."""
    if conversational_reply(question, state) is not None:
        return None
    history = state.get("history", [])

    def wrap(text, intent, topic, trace, facts=()):
        return {"text": text, "intent": intent, "topic": topic, "concepts": [], "facts": list(facts),
                "fallback": False, "updates": {}, "trace": trace}

    found = followup_reply(question, state)
    if found is not None:
        return wrap(found["text"], found["intent"], found["topic"], found["trace"])
    condition = what_if_condition(question)
    if condition is None:
        return None
    base = anchor(history)
    if weak(base):
        return wrap(CLARIFY["if"][0], "followup_clarify", None, ["followup=if:clarify"])
    merged = what_if_question(condition, history)
    if merged is not None:
        again = _answer_one(merged, state, lexicon, seed, corpus_path, corpus)
        if (not again["fallback"] and not again["updates"] and again["intent"] in _WHAT_IF_INTENTS
                and again["text"].rstrip(" .") != base.get("text", "").rstrip(" .")):
            return {**again, "trace": ["followup=if: " + merged] + again["trace"]}
    return wrap("Тогда многое зависит от деталей. Что именно поменяется?", "followup", base.get("topic"),
                ["followup=if:generic"])


def _chat_style(reply):
    text = reply["text"].replace("—", " ").replace("–", " ").replace("--", " ")
    return {**reply, "text": " ".join(text.split()).rstrip(" .")}


def _generate_rules(question, state, lexicon, seed=None):
    if not isinstance(question, str):
        raise ValueError("Question must be text")
    rng = random.Random(seed if seed is not None else state.get("turn", 0))
    original = question[:4000]
    full = normalize(clean_text(original))
    sentences = [part.strip() for part in re.split(r"[?!;]|(?<=[.!])\s+", full) if part.strip()]
    focus = sentences[-1] if sentences else full
    followup = bool(re.match(r"^(?:а |почему|отчего|зачем|и что|а без|а если)", focus))
    concepts = lexicon.find(full)
    focused = lexicon.find(focus)
    history = state.get("history", [])
    previous_topic = state.get("last_topic")
    updates = {}
    trace = []

    def out(parts, intent="unknown", topic=None, facts=(), fallback=False):
        if isinstance(parts, str):
            parts = [parts]
        return {"text": bounded_text(parts), "intent": intent, "topic": topic,
                "concepts": list(concepts), "facts": list(facts), "fallback": fallback,
                "trace": trace + [f"intent={intent}; topic={topic}; facts={','.join(facts)}"],
                "updates": updates}

    def unknown(text=CASUAL_FALLBACK):
        return out(text, fallback=True)

    def knowledge(keys, intent, topic):
        records = [lexicon.knowledge.get(key) for key in keys]
        if any(record is None for record in records):
            return unknown("Для такого ответа у меня пока не хватает сведений. Не хочу выдумывать.")
        parts = []
        for record in records:
            parts.extend(record["clauses"][:2] if len(records) == 1 else record["clauses"][:1])
        trace.append("Содержание выбрано по событиям и условиям; полная строка вопроса не сравнивается.")
        return out(parts, intent, topic, keys)

    if len(question) > 4000:
        return unknown("Столько всего сразу не разберу. Можешь задать вопрос покороче?")
    if not full:
        return unknown("Кажется, вопрос не дошёл. Повторишь?")
    early = early_talk_reply(original, state)
    if early:
        return out(early["text"], "conversation", early["topic"])
    anecdote = anecdote_reply(full, state, lexicon, rng)
    if anecdote:
        answer, intent, topic = anecdote
        return out(answer, intent, topic, [topic])
    perspective = perspective_reply(clean_text(original), state)
    if perspective:
        return out(perspective, "perspective", "object_location")
    tone = tone_reply(clean_text(original), state)
    if tone:
        return out(tone, "tone", "quoted_reaction")
    trial = trial_reply(clean_text(original), state)
    if trial:
        return out(trial, "experiment", "two_conditions")
    sentence = make_sentence(full, lexicon, rng)
    if sentence:
        return out(sentence, "text")

    if re.search(r"переверни|задом наперед|сколько букв|первую букву|последнюю букву|сколько слов", full):
        quoted = re.search(r"[«\"']([^»\"']{1,200})[»\"']", original)
        word = quoted[1] if quoted else None
        if word is None:
            match = re.search(r"(?:слове|слово|слова)\s+([А-ЯЁа-яё-]{1,100})", original, re.I)
            word = match[1] if match else None
        if word:
            if "сколько слов" in full:
                text = str(len(re.findall(r"[^\W\d_]+", word))) + "."
            elif "сколько букв" in full:
                text = str(sum(character.isalpha() for character in word)) + "."
            elif "первую букву" in full:
                text = word[0] + "."
            elif "последнюю букву" in full:
                text = word[-1] + "."
            else:
                text = word[::-1] + "."
            return out(text, "text")
        return unknown("Укажи слово или фразу в кавычках, чтобы я не перепутал границы.")

    clock = clock_reply(full, previous_topic if state.get("last_intent") == "clock" else None)
    if clock is not None:
        answer, clock_topic = clock
        return out(answer, "clock", clock_topic)
    step = arithmetic_followup(original, history)
    if step is not None:
        expression, said = step
        if said is not None:
            return out(said, "math", "math:percent")
        try:
            return out(calculate(expression), "math", "math:chain")
        except ZeroDivisionError:
            return out("На ноль делить нельзя", "math")
        except (ValueError, SyntaxError, decimal.DecimalException, OverflowError):
            return out("Этот пример не получилось посчитать. Напиши его попроще?", "math", fallback=True)
    expression = parse_arithmetic(original)
    if expression is not None:
        try:
            return out(calculate(expression), "math")
        except ZeroDivisionError:
            return out("На ноль делить нельзя", "math")
        except (ValueError, SyntaxError, decimal.DecimalException, OverflowError):
            return out("Этот пример не получилось посчитать. Напиши его попроще?", "math", fallback=True)
    if is_arithmetic_request(original):
        return out("Напиши числа и действие, например: умножь 12 на 7", "math", fallback=True)

    change = change_reply(full, previous_topic)
    if change:
        answer, change_topic = change
        return out(answer, "social", change_topic)

    introduction = parse_introduction(original, state.get("user_name"))
    if introduction:
        updates["user_name"] = introduction[0]
    reciprocal = re.fullmatch(
        r"(?:я (не )?люблю|мне (не )?нравится) ([а-я -]+?)[,.!?]\s*а (?:ты|тебе)\s*\??", full)
    if reciprocal and (cid := lexicon.resolve_form(reciprocal[3])):
        likes = not (reciprocal[1] or reciprocal[2])
        updates["user_preferences"] = {cid: 1 if likes else -1}
        fact = lexicon.fact("likes", cid)
        if fact is None or not fact["value"]:
            return out("У меня пока нет явного предпочтения.", "acknowledgment", cid)
        agrees = likes == (fact["value"] > 0)
        lead = ("Я тоже " if agrees else "А я, наоборот, ") + ("люблю " if fact["value"] > 0 else "не очень люблю ")
        return out([lead + lexicon.noun(cid) + ".", fact["reason"] or ""], "preference", cid, [fact["id"]])
    if re.fullmatch(r"(?:а )?(?:что (?:нам обоим нравится|мы оба любим|у нас общего)|"
                    r"в чем (?:мы сходимся|наши вкусы совпадают))\s*\??", full):
        shared = {True: [], False: []}
        for cid, value in state.get("user_preferences", {}).items():
            fact = lexicon.fact("likes", cid)
            if fact and value * fact["value"] > 0:
                shared[value > 0].append(fact)
        asks_for_likes = "любим" in full or "нравится" in full
        for positive in (True, False):
            if not shared[positive] or (not positive and asks_for_likes):
                continue
            chosen = shared[positive][-2:]
            nouns = " и ".join(lexicon.noun(item["object"]) for item in chosen)
            verb = "любим " if positive else "не очень любим "
            return out("Мы оба " + verb + nouns + ".", "recall", chosen[-1]["object"], [item["id"] for item in chosen])
        return out("Мы пока не нашли общего любимого занятия или вещи. А что тебе нравится?", "conversation")
    declared = _stated_preferences(full, lexicon)
    if declared:
        updates["user_preferences"] = declared
    if re.search(r"как меня (?:зовут|звать)|как(?:ое)? (?:у меня )?имя|как(?:ое)? мое имя|как ко мне обращаться|"
                 r"(?:помнишь|запомнил|не забыл) (?:мое )?имя|мое имя (?:еще )?(?:помнишь|запомнил|не забыл)|"
                 r"помнишь (?:как меня зовут|меня)|назови мое имя", focus) or re.fullmatch(
            # Short forms count only as the whole question: «а мое имя?»
            r"(?:(?:а|и|ну|так|тогда|кстати)\s+)*(?:мое имя|имя мое|какое мое имя|мое имя какое|"
            r"как мое имя|как зовут меня|меня как зовут|как меня же зовут)", focus.strip(" ?!.,")):
        name = updates.get("user_name") or state.get("user_name")
        return out("Кнш, " + name + " же" if name else "Ты ещё не говорил, как тебя зовут",
                   "recall", "name", fallback=not bool(name))
    if re.fullmatch(r"(?:я )?(?:(?:же|уже|ведь) )*(?:представился|представилась|"
                    r"называл (?:свое )?имя|называла (?:свое )?имя|говорил как меня зовут|говорила как меня зовут)",
                    full.strip(" ?!.,")):
        name = state.get("user_name")
        return out("Да, помню. " + name if name else "Напомни, пожалуйста, как тебя зовут",
                   "recall", "name", fallback=not bool(name))
    if introduction:
        name, remaining = introduction
        if re.fullmatch(r"(?:а\s+)?(?:тебя|ты|как тебя зовут|тебя как(?: зовут)?)\s*\??", normalize(remaining)):
            own_name = lexicon.fact("name")
            if own_name:
                return out("Приятно, " + name + ". Я " + own_name["object"], "acknowledgment", "name", [own_name["id"]])
        # Handle the introduction before generic greetings and preference rules.
        return out("Оке, " + name + ", приятно познакомиться", "acknowledgment", "name")
    if re.search(r"что я (?:не )?люблю|что мне (?:не )?нравится|мои предпочтения", focus):
        preferences = {**state.get("user_preferences", {}), **declared}
        negative = bool(re.search(r"что (?:я|мне) не ", focus))
        liked = [key for key, value in preferences.items()
                 if (value < 0 if negative else value > 0) and key in lexicon.concepts]
        if liked:
            lead = "Ты говорил, что не любишь " if negative else "Ты говорил, что любишь "
            return out(lead + lexicon.noun(liked[-1]) + ".", "recall", liked[-1])
        return unknown("Ты пока не говорил, что тебе не нравится." if negative else "Ты пока не говорил, что тебе нравится.")
    if re.search(r"перв\w* вопрос|самом начале|сначала (?:спросил|спросила)|"
                 r"что я (?:у тебя |тебя )?(?:в начале |вначале |сначала )(?:у тебя |тебя )?(?:спрашивал|спросил)|"
                 r"что я (?:у тебя |тебя )?(?:спрашивал|спросил)\w* (?:у тебя )?(?:в начале|вначале|сначала)"
                 r"(?: разговора| чата)?[\s?!.]*$", focus):
        first = state.get("first_question")
        if first:
            return out(["Первым был вопрос: «" + clean_text(first)[:220] + "»."], "recall")
        return out("Это наш первый вопрос.", "recall")
    if re.search(r"что я (?:только что |сейчас |перед этим )?(?:сказал|написал|спросил)", focus) and history:
        previous = clean_text(history[-1].get("question", ""))[:220]
        if previous:
            return out(["Ты написал: «" + previous + "»"], "recall")
    if history and re.search(r"что (?:ты )?(?:ответил|сказал)|повтори (?:свой )?ответ", focus) or history and re.fullmatch(
            r"(?:а |ну )?повтори(?: (?:еще раз|пожалуйста|плиз))*", full.strip(" ?!.")):
        return out(history[-1]["text"], "recall", history[-1].get("topic"))
    if re.search(r"что (?:ты )?(?:ответил|сказал)|повтори (?:свой )?ответ", focus):
        return out("Я ещё ничего не отвечал.", "recall")

    geography = geography_reply(original)
    if geography is not None:
        return out(geography["text"], "geography", geography["topic"], [geography["rule"]])
    fact = fact_reply(original)
    if fact is not None:
        return out(fact["text"], "knowledge", fact["topic"])

    is_aitu = re.search(r"\b(?:аиту|aitu|astana it university)\b", full)
    asks_registrar = re.search(r"\b(?:офис[а-я]*\s+рег(?:а|истратора|истрации)?|регистратор[а-я]*)\b", full)
    if is_aitu and asks_registrar and re.search(r"\b(?:где|куда|этаж[а-я]*)\b", full):
        return out("Этаж не помню. Спроси на входе, где офис регистратора", "advice", "registrar_location")

    window_view = re.search(r"\b(?:(?:в|за) окн[оа]|за окном|из (?:твоего )?окна)\b", full)
    if window_view and re.search(r"\b(?:глянь|посмотри)\b|\bчто\b[^.!?;]{0,48}\b(?:видно|видишь)\b", full):
        return out("Я отсюда в окно не вижу. А у тебя что там видно?", "conversation", "window_view")

    advice_request = r"что (?:мне |ему |ей |бы ты )?(?:стоит |лучше |нужно )?(?:делать|взять|брать|надеть)\b"
    advice = bool(re.search(rf"посовет|совет|рекоменд|{advice_request}|как одет|как подготов|как быть", full))
    if followup and state.get("last_intent") == "advice" and any(
        cid in ("winter", "summer", "cold") for cid in concepts
    ):
        advice = True
    response_request = bool(re.search(
        r"что.*(?:ответ|сказ|напис)|как.*(?:реаг|поддерж|извин|поздрав)|что.*делать|"
        r"как (?:мне )?(?:ему |ей |им |другу |подруге )?(?:ответить|написать|сказать)\b", full))
    late_events = [match for match in re.finditer(r"опозд[а-я]*|задержал[а-я]*", full)
                   if not negated_at(full, match.start())]
    if late_events and response_request:
        late_event = late_events[-1]
        late_actor = actor_at(full, late_event.start(), late_event.end())
        apologies = [match for match in re.finditer(r"извин[а-я]*|прощен[а-я]*|\bпрости(?:те)?\b", full)
                     if not negated_at(full, match.start()) and not re.match(
                         r"\s+не\s+(?:попрос|прос|стал)", full[match.end():])]
        apology_actors = {actor_at(full, match.start(), match.end(), late_actor) for match in apologies}
        apology = late_actor in apology_actors
        own_late = late_actor == "self"
        if own_late and "other" in apology_actors:
            return knowledge(["late_apology", "self_late"], "social", "self_late")
        topic = "self_late" if own_late else "late_apology" if apology else "late_no_apology"
        trace.append(f"event=late; actor={late_actor}; apology={apology}")
        return knowledge([topic], "social", topic)
    if response_request or advice:
        social_events = []
        for match in re.finditer(r"провал[а-я]*|завал[а-я]*|сдал[а-я]*|выиграл[а-я]*|поступил[а-я]*|победил[а-я]*", full):
            negative = negated_at(full, match.start())
            failure_verb = bool(re.match(r"провал|завал", match[0]))
            if failure_verb and negative:
                continue
            failed = failure_verb or negative
            social_events.append((match.start(), "exam_failure" if failed and "экзам" in full
                                  else "setback" if failed else "success"))
        for match in re.finditer(r"забыл[а-я]*|поздравил[а-я]*", full):
            if not re.search(r"день рождения|поздрав", full):
                continue
            negative = negated_at(full, match.start())
            if (match[0].startswith("забыл") and not negative) or (match[0].startswith("поздравил") and negative):
                social_events.append((match.start(), "forgotten_birthday"))
        if social_events:
            topic = max(social_events)[1]
            return knowledge([topic], "social", topic)

    condition_mentions = [(position, cid) for position, cid in lexicon.mentions(full)
                          if not negated_at(full, position)]
    winter = any(cid in ("winter", "cold") for _, cid in condition_mentions)
    summer = any(cid == "summer" for _, cid in condition_mentions)
    if "astana" in concepts:
        for month in re.finditer(r"\b(?:декабр[а-я]*|январ[а-я]*|феврал[а-я]*)\b", full):
            if not negated_at(full, month.start()):
                winter = True
    travel_context = any(cid in ("astana", "travel", "newcomer") for cid in concepts) or bool(
        re.search(r"одежд|одет|надет|что взять\b|что брать\b|поезд|приех|ехать|еду|город", full)
    ) or followup and state.get("last_intent") == "advice"
    if advice and travel_context:
        if winter and summer:
            return unknown("Ты про зимнюю или летнюю поездку? Для них нужны разные вещи.")
        if summer:
            return knowledge(["summer_city"], "advice", "summer_city")
        if winter and "astana" in concepts:
            return knowledge(["astana_winter", "winter_city"], "advice", "astana_winter")
        if winter:
            return knowledge(["winter_city"], "advice", "winter_city")
        return knowledge(["newcomer_generic"], "advice", "newcomer_generic")

    explanation = bool(re.search(r"почему|отчего|из-за чего|как (?:появ|образ|возника|получ|связан)|объясни|откуда|причин|за счет чего", full))
    asks_when = any(re.match(r"(?:а )?когда\b", part) for part in sentences)
    followup = bool(re.match(r"^(?:а |почему|отчего|зачем|и что|а без|а если)", focus))
    topic = "rainbow" if "rainbow" in concepts else previous_topic if followup else None
    personal_cause = bool(re.search(r"люб|нравится|ненавид", focus))
    unrelated_relation = bool(re.search(r"пахн|вкус|стоим|стоит|цен[ауы]|курс|тенге|назва|называ|этимолог|перев[ое]д|слово", full))
    formation_query = bool(re.search(r"появ|образ|возник|бывает|видим|видно|откуда|формир|получ|работает|объясни", full))
    short_query = len(re.findall(r"[а-я]+", full)) <= 3
    physical_scope = {"sky", "air", "water_drops", "water", "rain", "sunlight", "rainbow"}
    unknown_container = False
    for qualifier in re.finditer(r"\b(?:на|в|во)\s+(?:(?:этом|том|моем|нашем|своем|каком)\s+)?([а-я]+)", full):
        if qualifier[1] in ("пальцах", "чем", "котором", "вопросе"):
            continue
        if not set(lexicon.find(qualifier[1])) & physical_scope:
            unknown_container = True
    # «а ты?», «и что дальше?», «серьёзно?» answer the previous turn, not repeat the cause.
    elliptic = classify(original) in ("you", "next", "really", "where")
    if (topic == "rainbow" and (explanation or followup or asks_when) and not personal_cause
            and not unrelated_relation and not unknown_container and not elliptic):
        if asks_when or re.search(r"без солн|ночью|всегда|каждого дожд|любого дожд|нет солн|каких услов|почему не|"
                                  r"\bне\s+(?:появ|возник|образ|видно|видна|видим)", full):
            return knowledge(["rainbow_conditions"], "explanation", "rainbow")
        color_query = re.sub(r"(?:разно)?цветн[а-я]*\s+дуг[а-я]*", "", full)
        if re.search(r"цвет|разноцвет|семь|спектр", color_query):
            return knowledge(["rainbow_colors"], "explanation", "rainbow")
        if formation_query or short_query:
            return knowledge(["rainbow_cause"], "explanation", "rainbow")
        return unknown("Ты спрашиваешь, как появляется радуга, или о чём-то другом?")

    if re.search(r"что такое|что значит|дай определение|объясни слово", full):
        if len(concepts) == 1 and lexicon.concepts[concepts[0]].get("definition"):
            return out(lexicon.concepts[concepts[0]]["definition"], "definition", concepts[0])
        return unknown("Точного определения не знаю. Не хочу выдумывать.")
    name_followup = state.get("last_topic") == "name" and re.fullmatch(r"(?:а\s+)?(?:ты|тебя|тебя как)", full.strip(" ?!."))
    short_name_question = re.fullmatch(r"(?:а\s+)?тебя как", full.strip(" ?!."))
    if name_followup or short_name_question or re.search(r"как тебя зовут|тебя как зовут|твое имя|как к тебе обращаться|как тебя называть|какое у тебя имя", full):
        fact = lexicon.fact("name")
        return out(fact["object"] + ".", "identity", "name", facts=[fact["id"]]) if fact else unknown()
    if re.search(r"кто ты|ты.*студент|ты.*учишься|ты.*работаешь|чем.*занимаешься.*(?:жизни|вообще)|представься|расскажи.*о себе", full):
        name, role = lexicon.fact("name"), lexicon.fact("role")
        if name and role:
            return out(f"Я {name['object']}, {role['object']}.", "identity", facts=[name["id"], role["id"]])
        return unknown()
    if re.fullmatch(r"(?:а )?ты(?: (?:это|реально|точно))?[\s—–-]+"
                    r"(?:ии|ai|нейросеть|искусственный интеллект)(?:,? (?:что ли|или человек))?",
                    full.strip(" .?!")):
        return out("А сам как думаешь?", "identity")
    if re.search(r"\bты (?:бот|человек|робот)|докажи.*человек", full):
        return out(rng.choice(["А какой ответ сейчас прозвучит убедительно?", "Чувствую, тут любое оправдание будет подозрительным."]), "identity")
    if re.match(r"^(?:привет|здравствуй|добрый день|добрый вечер)\b", full):
        return out("Привет! Что обсудим?", "greeting")

    comparison = compare_options(full, lexicon, rng) or explain_preference(full, lexicon, state)
    if comparison is not None:
        return out(*comparison)
    if state.get("last_intent") in ("choice", "preference", "reason"):
        next_option = re.fullmatch(r"(?:а )?если (?:я )?спрошу (?:про|о) ([а-я -]+?)(?:,? что скажешь)?", focus)
        if next_option and (cid := lexicon.resolve_form(next_option[1])):
            focus = "а " + lexicon.noun(cid)
    clauses = re.split(r"[,;.!]\s*(?:а\s+|но\s+)?(?=\S)", focus)
    personal = next((clause for clause in reversed(clauses) if re.search(r"\bты\b|тебе|любишь|предпочитаешь", clause)), focus)
    personal = re.sub(r"[«\"'][^»\"']*[»\"']", "", personal)
    personal_concepts = lexicon.find(personal)
    third_party = bool(re.search(r"\b(?:он|она|ему|ей)\b|(?:твой|твоя|его|ее)\s+(?:друг|сосед|мама|папа|брат|сестра)|почему.*\bдруг\b", personal))
    if third_party:
        return unknown("За другого человека не скажу. Лучше спросить у него самого.")
    if re.search(r"\bя\b|\bмне\b", personal) and not re.search(r"\bты\b|тебе|любишь", personal):
        if updates and "?" not in original:
            return out("Запомню, это твои предпочтения.", "acknowledgment")
        return unknown()
    preference = bool(re.search(r"любишь|обожаешь|нравится|нравятся|предпоч|отношение|относишься|по душе|ненавидишь|приятнее|любим|слушаешь|заниматься", personal))
    current_activity = bool(re.search(r"(?:сейчас|в данный момент).*(?:слушаешь|делаешь)|(?:слушаешь|делаешь).*(?:сейчас|в данный момент)", personal))
    reason = bool(re.search(r"почему|зачем|отчего|из-за чего|по какой причине|за что|чем.*нравится", personal))
    choice = bool(re.search(r"\bили\b|выбер|выбира|между|приятнее", personal))
    if choice and len(personal_concepts) < 2 and len(concepts) >= 2 and "или" not in personal:
        personal_concepts = list(concepts)
    if "или" in personal:
        alternatives = re.split(r"\bили\b", personal)
        if any(not lexicon.find(part) for part in alternatives):
            return unknown("Какие варианты сравниваем?")
    modifier = re.search(r"\b(?:с|со|без)\s+([а-я -]+)", personal)
    if preference and modifier:
        modifier_words = re.findall(r"[а-я]+", modifier[1])
        ignored = {"и", "или", "не", "ты", "тебе", "вообще", "как", "когда"}
        if any(len(word) > 2 and word not in ignored and not lexicon.find(word) for word in modifier_words):
            return unknown("С таким сочетанием не знаком. Что ты имеешь в виду?")
    category = None
    for pattern, candidate in ((r"напит|пьешь|пить", "drink"), (r"слушаешь|слушать", "listen"),
                               (r"заниматься|делать|свободное время|увлеч", "activity")):
        if re.search(pattern, personal):
            category = candidate
            break
    asks_persona = preference or choice or bool(re.search(r"\bты\b|тебе|твой|твое", personal))
    if not personal_concepts and category and asks_persona and not current_activity:
        fact = lexicon.preferred(category)
        if fact:
            personal_concepts = [fact["object"]]
            preference = True
    if not personal_concepts and followup and re.search(r"что.*(?:предпоч|любишь)|^а ты\b", personal):
        inherited = next((name for name, members in lexicon.groups.items()
                          if previous_topic in members and name in ("drink", "activity", "listen")), None)
        fact = lexicon.preferred(inherited) if inherited else None
        if fact:
            personal_concepts = [fact["object"]]
            preference = True
    personal_words = re.findall(r"[а-я]+", personal)
    bare_reason = bool(re.fullmatch(r"(?:а\s+)?(?:почему|отчего|зачем)(?:\s+(?:так|это))?", personal.strip(" ?!.")))
    bare_topic = personal.startswith("а ") and all(
        word in ("а", "ты", "тебе", "тоже") or lexicon.find(word) for word in personal_words
    )
    prior_preference = state.get("last_intent") in ("preference", "reason", "choice", "acknowledgment")
    if not personal_concepts and bare_reason and prior_preference and previous_topic in lexicon.concepts:
        personal_concepts = [previous_topic]
        preference = True
    if bare_topic and personal_concepts and prior_preference:
        preference = True
    if choice and ("или" in full.split() or len(personal_concepts) >= 2):
        if re.search(r"\b(?:дороже|дешевле)\b", full):
            return unknown("А какие цены сравниваем? Без этого я бы только гадал.")
        return unknown("Тут всё зависит от того, что именно сравниваем.")
    if preference and len(personal_concepts) == 1 and not current_activity:
        cid = personal_concepts[0]
        fact = lexicon.fact("likes", cid)
        if fact is None:
            return unknown("Пока не составил об этом мнения.")
        positive = (fact["value"] or 0) > 0
        negative_question = bool(re.search(r"не\s+(?:очень\s+)?(?:любишь|нравится)|ненавидишь", personal))
        statement = ("Я люблю " if positive else "Я не очень люблю ") + lexicon.noun(cid) + "."
        if reason:
            correction = (negative_question == positive) and preference
            return out(([statement] if correction else []) + [fact["reason"]], "reason", cid, [fact["id"]])
        if "не" in personal and positive:
            statement = "Вообще-то " + statement[0].lower() + statement[1:]
        elif positive and rng.choice((False, True)):
            statement = "Мне нравится " + lexicon.noun(cid, "lemma") + "."
        return out(statement, "preference", cid, [fact["id"]])
    if updates and "?" not in original:
        remembered = list(updates.get("user_preferences", {}))
        return out("Приятно познакомиться, " + updates["user_name"] + "." if updates.get("user_name")
                   else "Запомню, это твои предпочтения.", "acknowledgment", remembered[-1] if remembered else None)
    return unknown()
