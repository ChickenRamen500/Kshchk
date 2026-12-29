"""Анти-кринж фильтры ответов (адаптация cryzzone/Kashka: dialog.py, variety.py, language.py)."""
import random
import re
from collections import Counter

INTRO = re.compile(
    r"^(?:(?:ну|ой|дык|ды|да|нет|наверное|может быть|мне кажется|я думаю|что|вообще|"
    r"по моему|если честно|вроде|скорее всего|я считаю) )+"
)
FILLER = re.compile(r"\b(?:ну|короче|вообще|типа|ж[е]?|ведь)\b")
BROKEN = re.compile(r"[\u0250-\u02af\u0780-\u07bf\u1d00-\u1d7f\ufffd]|[\u0300-\u036f]{3,}")

FALLBACK = ("а?", "чего?", "погоди", "я задумалась", "повтори, я отвлеклась", "мр?", "секунду, ухо загнулось")


def canonical(text):
    return " ".join(re.findall(r"\w+", text.casefold().replace("ё", "е")))


def script(text):
    ru = len(re.findall("[а-яёіїєґ]", text.lower()))
    en = len(re.findall("[a-z]", text.lower()))
    if ru or en:
        return "ru" if ru >= en else "en"
    return None


def readable(text, lang="ru"):
    """Читаемо ли: нужный язык и без битых символов."""
    if not text.strip() or BROKEN.search(text):
        return False
    detected = script(text)
    return detected is not None and detected == lang


def repeated(text, previous):
    """Похож ли ответ на предыдущий (порт dialog.repeated из Kashka)."""

    def words(value):
        return [w for w in INTRO.sub("", canonical(value)).split() if w not in {"и", "же", "всё-таки"}]

    a, b = words(text), words(previous)
    if not a or not b:
        return canonical(text) == canonical(previous)
    if a == b or (len(a) >= 2 and len(b) >= 2 and a[-2:] == b[-2:] and len(a[-1]) >= 4):
        return True

    def content(ws):
        return {w for w in ws if len(w) > 3}

    x, y = content(a), content(b)
    inter = len(x & y)
    return inter >= 2 and inter / len(x | y) >= 0.65


def key(text):
    """Нормализованный вид ответа для сравнения (порт variety.key из Kashka)."""
    plain = " ".join(re.findall(r"\w+", text.casefold().replace("ё", "е")))
    return " ".join(FILLER.sub("", plain).split()) or plain


def frequent(lines, seen=3):
    """Что повторяется слишком часто (порт variety.frequent)."""
    counts = Counter(key(line) for line in lines)
    return [s for s, n in counts.items() if n >= seen and len(s.split()) >= 2]


def fallback(avoid=()):
    """Фраза, когда всё не получилось — не повторяя недавние (порт variety.fallback)."""
    fresh = [s for s in FALLBACK if key(s) not in {key(a) for a in avoid}]
    return random.choice(fresh) if fresh else random.choice(FALLBACK)
