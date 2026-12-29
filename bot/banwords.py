"""Фильтр перед отправкой в чат Твича: банворды и ссылки."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# минимальный запас, если файла нет
BUILTIN = ["хуй", "пизд", "бляд", "ебу", "ебла", "fuck", "nigga"]
_words = None


def _load():
    global _words
    if _words is None:
        file = ROOT / "banwords.txt"
        if file.is_file():
            text = file.read_text(encoding="utf-8")
            _words = [w.strip().lower() for w in text.splitlines()
                      if w.strip() and not w.startswith("#")]
        else:
            _words = list(BUILTIN)
    return _words


def banworded(text):
    t = text.casefold().replace("ё", "е")
    return any(w in t for w in _load())


def has_link(text):
    return bool(re.search(r"https?://|\bwww\.", text, re.I))
