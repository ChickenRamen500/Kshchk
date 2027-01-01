"""Временный: нарезка genshin*.json на текстовые чанки для поэтaпной переработки."""
import glob
import io
import json
import re
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "dataset"
OUT = DATA / "tmp_genshin_chunks"
OUT.mkdir(exist_ok=True)

LINKY = re.compile(r"(?:https?://|t\.me/)\S+")
NOISE_WORDS = ("розыгрыш", "конкурс", "гив-приз", "boosty", "донат", "партнёрск",
               "по подписк", "за подписк", "реклама", "спонсор")
EMOJI_STRIP = re.compile(r"[🔸📌⚠️🎁✨👉➡️]+")


def flatten(text):
    """Telegram-разметка → простой текст: ссылки, @упоминания, хештеги выбрасываются."""
    if isinstance(text, str):
        return text
    parts = []
    if isinstance(text, list):
        for it in text:
            if isinstance(it, str):
                parts.append(it)
            elif isinstance(it, dict):
                if it.get("type") in ("text_link", "link", "url", "mention",
                                      "mentionName", "customEmoji", "bot_command",
                                      "hashtag"):
                    continue
                parts.append(it.get("text", ""))
    return "".join(parts)


def tidy(txt):
    txt = LINKY.sub(" ", txt)
    txt = txt.replace("@", " ")
    txt = EMOJI_STRIP.sub(" ", txt)
    txt = re.sub(r"[ \t]+", " ", txt)
    txt = re.sub(r" ?\n ?", "\n", txt)
    txt = re.sub(r"\n{2,}", "\n", txt)
    return txt.strip()


def main():
    posts, seen = [], set()
    for f in sorted(glob.glob(str(DATA / "genshin*.json"))):
        d = json.load(io.open(f, encoding="utf-8"))
        kept = dropped = 0
        for m in d.get("messages", []):
            if m.get("type") != "message":
                continue
            txt = tidy(flatten(m.get("text", "")))
            if len(txt) < 40:
                dropped += 1
                continue
            head = txt.lower()
            if any(w in head[:250] for w in NOISE_WORDS):
                dropped += 1
                continue
            key = txt[:120].casefold()
            if key in seen:
                dropped += 1
                continue
            seen.add(key)
            if len(txt) > 900:  # не тащим хвосты длинных статей целиком
                cut = txt[:900].rfind(".")
                nl = txt.find("\n", 300)
                if 0 < nl <= 900 and (cut <= 300 or nl < cut):
                    cut = nl - 1
                txt = (txt[:cut + 1] if cut > 300 else txt[:900]).rstrip()
                if len(txt) < 40:
                    dropped += 1
                    continue
            posts.append(txt.replace("\n", " ").strip())
            kept += 1
        print(f"{Path(f).name}: принято {kept}, отброшено {dropped}")

    chunk_size = 45
    total_chunks = 0
    for i in range(0, len(posts), chunk_size):
        total_chunks += 1
        with io.open(OUT / f"chunk_{total_chunks:03d}.txt", "w", encoding="utf-8") as g:
            for p in posts[i:i + chunk_size]:
                g.write(p + "\n\n")

    # пустой итог + прогресс
    with io.open(DATA / "train_genshin.txt", "w", encoding="utf-8"):
        pass
    with io.open(OUT / "progress.txt", "w", encoding="utf-8"):
        pass

    sizes = [Path(x).stat().st_size for x in OUT.glob("chunk_*.txt")]
    print(f"постов: {len(posts)} | чанков: {total_chunks} | размер чанка мин/сред/макс: "
          f"{min(sizes)}/{sum(sizes)//len(sizes)}/{max(sizes)} байт")


if __name__ == "__main__":
    main()
