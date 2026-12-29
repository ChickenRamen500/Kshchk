#!/usr/bin/env python3
"""Сборка датасета для дообучения Кшчк: экспорты Телеграма + чаты VOD Твича + бугурты.

На ПК, из папки проекта (или из E:\\kashka-bot — скопируй туда tools/):

  python tools/prepare_data.py ^
      --tg dataset/chat1.json ^
      --vod "dataset/vod*.json" ^
      --bugurt dataset/chat2.json ^
      --mix dataset/train.txt --mix-frac 0.35 ^
      --out dataset/train_new.txt

Одна строка на выходе = одна пара «Чат: вопрос\\nКшчк: ответ</s>».
Бугуртов — не больше 25% от пар. --mix подмешивает старый train.txt,
чтобы кошка не забыла первый чат (забывание — главная беда дообучений).
"""
import argparse
import glob
import json
import random
import re
from pathlib import Path

BOTS = {"nightbot", "streamelements", "moobot", "fossabot", "wizebot"}


def clean_text(text):
    """Экспорт ТГ: текст бывает списком кусочков с типами — склеиваем."""
    if isinstance(text, list):
        parts = []
        for item in text:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") not in ("link", "mention", "bot_command"):
                parts.append(item.get("text", ""))
        text = "".join(parts)
    if not isinstance(text, str):
        return ""
    text = re.sub(r"http\S+", "", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def expand(patterns):
    """PowerShell не раскрывает * — делаем сами; что не нашлось, отдаём как есть."""
    for pattern in patterns:
        found = sorted(glob.glob(pattern))
        yield from found or [pattern]


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise SystemExit(f"Нет файла {path}")
    except json.JSONDecodeError as e:
        raise SystemExit(f"{path} — не JSON ({e})")


def tg_pairs(path):
    """Экспорт Телеграма: склейка подряд идущих сообщений одного автора, пары соседей."""
    grouped = []
    for msg in load_json(path).get("messages", []):
        if msg.get("type") != "message":
            continue
        sender, text = msg.get("from_id"), clean_text(msg.get("text", ""))
        if not sender or not text:
            continue
        if grouped and grouped[-1]["sender"] == sender:
            grouped[-1]["text"] += " " + text
        else:
            grouped.append({"sender": sender, "text": text})
    pairs = []
    for a, b in zip(grouped, grouped[1:]):
        q, ans = a["text"], b["text"]
        if 2 <= len(q) <= 180 and 3 <= len(ans) <= 150:
            pairs.append((q, ans))
    return pairs


def vod_pairs(path):
    """Чат VOD от TwitchDownloaderCLI: пары соседних сообщений разных людей."""
    msgs = []
    for c in load_json(path).get("comments", []):
        user = (c.get("commenter") or {}).get("name", "")
        if user.lower() in BOTS:  # служебные боты — мусор для стиля
            continue
        body = clean_text(c.get("message", {}).get("body", ""))
        if body and not body.startswith("!"):  # !команды выкидываем
            msgs.append((user, body))
    pairs = []
    for (u1, q), (u2, ans) in zip(msgs, msgs[1:]):
        if u1 != u2 and 2 <= len(q) <= 150 and 2 <= len(ans) <= 120:
            pairs.append((q, ans))
    return pairs


def bugurt_texts(path):
    out = []
    for msg in load_json(path).get("messages", []):
        if msg.get("type") != "message":
            continue
        text = clean_text(msg.get("text", ""))
        if "@" in text and 40 <= len(text) <= 450:  # классический бугурт
            out.append(text)
    return out


def main():
    ap = argparse.ArgumentParser(description="Сборка датасета дообучения Кшчк")
    ap.add_argument("--tg", nargs="*", default=[], help="экспорты Телеграма (json), можно со звёздочкой")
    ap.add_argument("--vod", nargs="*", default=[], help="чаты VOD Твича (json), можно со звёздочкой")
    ap.add_argument("--bugurt", nargs="*", default=[], help="канал с бугурт-тредами (json)")
    ap.add_argument("--mix", help="старый train.txt — подмешать против забывания")
    ap.add_argument("--mix-frac", type=float, default=0.35, help="доля старых строк в итоге (0.35)")
    ap.add_argument("--human", default="Чат", help="метка человека (как при первом обучении)")
    ap.add_argument("--bot", default="Кшчк", help="метка кошки")
    ap.add_argument("--out", default="dataset/train_new.txt")
    args = ap.parse_args()

    pairs = []
    for f in expand(args.tg):
        n = len(pairs)
        pairs += tg_pairs(f)
        print(f"ТГ      {f}: +{len(pairs) - n} пар")
    for f in expand(args.vod):
        n = len(pairs)
        pairs += vod_pairs(f)
        print(f"VOD     {f}: +{len(pairs) - n} пар")
    bugs = []
    for f in expand(args.bugurt):
        n = len(bugs)
        bugs += bugurt_texts(f)
        print(f"бугурты {f}: +{len(bugs) - n}")

    cap = max(500, int(len(pairs) * 0.25))  # бугуртов ≤ 25% — не перебить стиль чата
    if len(bugs) > cap:
        bugs = random.sample(bugs, cap)
        print(f"бугурты урезаны до {cap} (25% от пар)")

    lines = [f"{args.human}: {q}\n{args.bot}: {a}</s>" for q, a in pairs]
    lines += [f"{args.human}: расскажи историю\n{args.bot}: {b}</s>" for b in bugs]

    mixed = []
    if args.mix:
        mix_file = Path(args.mix)
        if not mix_file.is_file():
            raise SystemExit(f"Нет файла {args.mix}")
        # старый файл: записи вида «Чат: ...\nКшчк: ...</s>» — читаем ЦЕЛИКАМИ
        records = [r.strip() + "</s>" for r in mix_file.read_text(encoding="utf-8").split("</s>") if r.strip()]
        if args.mix_frac >= 1:
            raise SystemExit("--mix-frac — доля старых строк в ИТОГЕ (0..1), например 0.35")
        take = int(len(lines) * args.mix_frac / max(1e-9, 1 - args.mix_frac))
        mixed = random.sample(records, min(take, len(records)))
        print(f"подмешано старых записей: {len(mixed)} из {len(records)}")

    total = mixed + lines
    random.shuffle(total)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(total), encoding="utf-8")
    print(f"\nИтого в {out}: {len(total)} строк "
          f"(диалоги {len(lines)}, из них бугуртов {len(bugs)}, старых {len(mixed)})")


if __name__ == "__main__":
    main()
