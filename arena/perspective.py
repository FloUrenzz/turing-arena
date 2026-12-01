"""Resolve a location question from two stated moves and who witnessed them."""
from dataclasses import dataclass
import re


_NAME = r"[А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?"
_WORD = r"[а-яё-]+"
_PUT = r"(?:положил|убрал|спрятал|поставил|оставил)[аи]?"
_MOVE = r"(?:переложил|переставил|перен[её]с(?:ла)?|перепрятал)[аи]?"
_DEPART = r"(?:выш(?:ел|ла)|уш(?:[её]л|ла)|отош[её]л|отошла)"
_PLACEMENT = re.compile(
    rf"(?P<name>{_NAME}) (?P<verb>{_PUT}|{_MOVE}) (?P<object>{_WORD}(?: {_WORD})?) "
    rf"(?P<place>(?:в|во|на|под|за) {_WORD}(?: {_WORD}){{0,2}}?)"
    rf"(?P<exit> и {_DEPART})?(?=[.,;!?]|$)")


@dataclass
class Scene:
    owner: str
    mover: str
    item: str
    old: str
    new: str
    move: str
    witnessed: bool | None
    removal: str | None = None


def _observation(text, scene):
    owner = re.escape(scene.owner)
    match = re.search(rf"\b{owner}\s+(?P<neg>не )?(?:у?видел[аи]?|наблюдал[аи]?)\b", text, re.I)
    if match:
        detail = text[match.end():].split("?")[0].casefold().replace("ё", "е")
        if re.search(r"перелож|перестав|перенес|перепрят|перемещ|перекладыв|перестанов", detail):
            if re.search(r"\b(?:не|другой|другую)\b", detail):
                return None
            if any(name.casefold() != scene.mover.casefold() for name in re.findall(
                    rf"\b({_NAME})\s+(?:{_MOVE})\b", text[match.end():])):
                return None
            moved_object = re.search(rf"(?:{_MOVE})\s+({_WORD})", detail)
            if moved_object and moved_object[1] not in (scene.item.split()[0].replace("ё", "е"), "его", "ее", "их"):
                return None
            return not bool(match["neg"])
    return None


def _scene(text):
    moves = list(_PLACEMENT.finditer(text))
    if len(moves) != 2:
        return None
    first, last = moves
    if not re.fullmatch(_PUT, first["verb"]) or not re.fullmatch(_MOVE, last["verb"]):
        return None
    if first["name"] == last["name"] or last["object"] not in (first["object"], "его", "её", "ее", "их"):
        return None
    if first["place"] == last["place"] or re.search(r"[«»\"'“”]|\b(?:хотел[аи]?|якобы|сообщил[аи]?|рассказал[аи]?)\b", text):
        return None
    # An unstated observer is unknown. Leaving matters only if the owner
    # didn't come back between the two placements.
    gap = text[first.end():last.start()].lower()
    gone = first["exit"] or re.search(r"пока (?:его|е[её]) не было", gap)
    witnessed = False if gone and not re.search(r"вернул|вернул[аи]?сь|приш", gap) else None
    scene = Scene(first["name"], last["name"], first["object"], first["place"],
                  last["place"], last["verb"], witnessed)
    # A later action can invalidate the last container. Only carry a specific
    # location forward across events we can actually interpret.
    tail = re.split(r"[.!?;]\s*", text[last.end():].strip(" .!?;"))
    for detail in tail[:-1]:
        taken = re.fullmatch(rf"(?:(?i:позже|потом|затем) )?({_NAME}) "
                             rf"((?:забрал|взял)[аи]?) ({re.escape(scene.item)}|его|её|ее|их)", detail)
        if taken:
            scene.removal = f"{taken[1]} {taken[2]} {scene.item}"
        elif _observation(detail, scene) is None:
            return None
    explicit = _observation(text, scene)
    if explicit is not None:
        scene.witnessed = explicit
    return scene


def _recent_scene(state):
    details = []
    for turn in reversed(state.get("history", [])):
        if turn.get("intent") != "perspective":
            break
        scene = _scene(turn["question"])
        if scene:
            for value in reversed(details):
                observed = _observation(value, scene)
                if observed is not None:
                    scene.witnessed = observed
            return scene
        details.append(turn["question"])
    return None


def perspective_reply(question, state):
    parts = re.split(r"[.!?;]\s*", question.strip().rstrip("?.!"))
    query = parts[-1].casefold().removeprefix("а ").strip()
    if not re.match(r"(?:куда|где)\b", query):
        return None
    scene = _scene(question)
    if scene is None:
        if state.get("last_intent") != "perspective":
            return None
        scene = _recent_scene(state)
        if scene is None:
            return None
        observed = _observation(question, scene)
        # A newly supplied event must be understood before inheriting a location.
        if len(parts) > 1 and observed is None:
            acknowledged = re.fullmatch(r"(.+?)\s*[,–—-]\s*(?:понятно|ясно)", parts[0], re.I)
            if len(parts) != 2 or not acknowledged or acknowledged[1].lower() not in (scene.old, scene.new):
                return None
        if observed is not None:
            scene.witnessed = observed
    if re.fullmatch(rf"где (?:же )?(?:{re.escape(scene.item)}|он|она|оно) (?:сейчас|на самом деле)"
                    r"(?:, независимо от того, что думает [а-яё-]+)?", query):
        if scene.removal:
            return f"{scene.removal}. Про новое место дальше ничего не сказано"
        return f"{scene.mover} {scene.move} {scene.item} {scene.new}, там и ищи"
    if scene.removal:
        return None
    actor = rf"({scene.owner.casefold()}|{scene.mover.casefold()}|он|она)"
    action = r"(?:заглянет|посмотрит|станет искать|будет искать)"
    item = rf"(?: {re.escape(scene.item)}| его| её| ее| их)?"
    search = re.fullmatch(rf"(?:куда|где) (?:сначала )?{actor} (?:сначала )?{action}{item}(?: сначала| теперь)?", query)
    by_role = re.fullmatch(rf"(?:куда|где) (?:сначала )?{action} (?:тот|та), "
                           rf"(?:кто|который|которая) (?:сам[а]? )?(?:{_MOVE}){item}", query)
    if not search and not by_role:
        return None
    who = scene.mover.casefold() if by_role else search[1]
    if who in ("он", "она"):
        if _observation(question, scene) is None:
            return None
        who = scene.owner.casefold()
    if who == scene.mover.casefold():
        return f"Посмотрит {scene.new}. Именно туда {scene.mover} {scene.move} {scene.item}"
    if scene.witnessed is None:
        return f"А {scene.owner} знает про перестановку? От этого зависит, где искать"
    if scene.witnessed:
        return f"Теперь заглянет {scene.new}: {scene.owner} уже знает про новое место"
    return f"Сначала посмотрит {scene.old}. Это последнее место, о котором знает {scene.owner}"
