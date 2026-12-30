#!/usr/bin/env python3
"""Сборка полного датасета Кшчк: ТГ + VOD чаты + субтитры VOD + готовые пары (train.txt / cat_lore.txt)."""
import argparse
import glob
import json
import random
import re
from pathlib import Path

BOTS = {"nightbot", "streamelements", "moobot", "fossabot", "wizebot", "kreo_bot"}


def clean_text(text):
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
    text = re.sub(r"http\S+", "", text)       # убираем ссылки
    text = re.sub(r"@[\w\d_]+", "", text)    # убираем все @юзернеймы
    text = re.sub(r"\s+", " ", text).strip()
    return text


def expand(patterns):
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


def read_ready_blocks(path, mult=1):
    """Безопасное чтение уже размеченных пар по маркеру </s> без разрыва строк."""
    text = Path(path).read_text(encoding="utf-8")
    blocks = []
    for raw in text.split("</s>"):
        b = raw.strip()
        if b.startswith("Чат:") and "\nКшчк:" in b:
            # Дополнительно чистим от случайных @юзернеймов внутри готовых пар
            lines = b.split("\n", 1)
            q = clean_text(lines[0].replace("Чат:", "", 1))
            a = clean_text(lines[1].replace("Кшчк:", "", 1))
            if q and a:
                blocks.append(f"Чат: {q}\nКшчк: {a}</s>")
    return blocks * mult


def tg_pairs(path):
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


def parse_vod_comments(path):
    """Возвращает список (offset_seconds, user, clean_body)."""
    msgs = []
    for c in load_json(path).get("comments", []):
        user = (c.get("commenter") or {}).get("name", "")
        if user.lower() in BOTS:
            continue
        body = clean_text(c.get("message", {}).get("body", ""))
        if body and not body.startswith("!"):
            sec = float(c.get("content_offset_seconds", 0))
            msgs.append((sec, user, body))
    return msgs


def vod_pairs(msgs):
    pairs = []
    for (_, u1, q), (_, u2, ans) in zip(msgs, msgs[1:]):
        if u1 != u2 and 2 <= len(q) <= 150 and 2 <= len(ans) <= 120:
            pairs.append((q, ans))
    return pairs


def parse_vtt_to_sec(ts_str):
    parts = ts_str.replace(",", ".").split(":")
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    return int(parts[0]) * 60 + float(parts[1])


def parse_vtt(path):
    """Читает .vtt субтитры и возвращает (start_sec, clean_text)."""
    lines = Path(path).read_text(encoding="utf-8", errors="ignore").splitlines()
    entries = []
    cur_sec = None
    buf = []
    for line in lines:
        line = line.strip()
        if "-->" in line:
            if cur_sec is not None and buf:
                txt = clean_text(re.sub(r"<[^>]+>", "", " ".join(buf)))
                if len(txt) >= 5:
                    entries.append((cur_sec, txt))
            cur_sec = parse_vtt_to_sec(line.split("-->")[0].strip())
            buf = []
        elif not line or line.startswith(("WEBVTT", "Kind:", "Language:")) or line.isdigit():
            continue
        else:
            if cur_sec is not None:
                buf.append(line)
    if cur_sec is not None and buf:
        txt = clean_text(re.sub(r"<[^>]+>", "", " ".join(buf)))
        if len(txt) >= 5:
            entries.append((cur_sec, txt))
    return entries


def align_subs_with_chat(subs, vod_msgs):
    """Связывает фразу стримера из субтитров с реакцией чата в ближайшие 3–15 секунд."""
    pairs = []
    chat_idx = 0
    n_chat = len(vod_msgs)
    for sub_sec, speech in subs:
        if len(speech) > 180:
            continue
        while chat_idx < n_chat and vod_msgs[chat_idx][0] < sub_sec + 3.0:
            chat_idx += 1
        # Берём 1-2 ближайших осмысленных ответа зрителей в окне 3..15 сек после фразы
        picked = 0
        j = chat_idx
        while j < n_chat and vod_msgs[j][0] <= sub_sec + 15.0 and picked < 2:
            ans = vod_msgs[j][2]
            if 3 <= len(ans) <= 120:
                pairs.append((speech, ans))
                picked += 1
            j += 1
    return pairs


def bugurt_texts(path):
    out = []
    for msg in load_json(path).get("messages", []):
        if msg.get("type") != "message":
            continue
        raw = msg.get("text", "")
        if isinstance(raw, list):
            raw = "".join(x if isinstance(x, str) else x.get("text", "") for x in raw)
        if "@" in str(raw):
            text = clean_text(raw)
            if 40 <= len(text) <= 450:
                out.append(text)
    return out


def main():
    ap = argparse.ArgumentParser(description="Сборка датасета дообучения Кшчк")
    ap.add_argument("--tg", nargs="*", default=[], help="экспорты Телеграма (json)")
    ap.add_argument("--vod", nargs="*", default=[], help="чаты VOD Твича (json)")
    ap.add_argument("--subs", nargs="*", default=[], help="субтитры VOD (.vtt) в том же порядке, что и --vod")
    ap.add_argument("--bugurt", nargs="*", default=[], help="канал с бугурт-тредами (json)")
    ap.add_argument("--ready", nargs="*", default=[], help="уже готовые файлы формата Чат/Кшчк (например dataset/train.txt)")
    ap.add_argument("--cat", help="кошачий лор (например dataset/cat_lore.txt)")
    ap.add_argument("--cat-mult", type=int, default=5, help="во сколько раз продублировать кошачий лор (по умолчанию 5)")
    ap.add_argument("--human", default="Чат")
    ap.add_argument("--bot", default="Кшчк")
    ap.add_argument("--out", default="dataset/train_full.txt")
    args = ap.parse_args()

    pairs = []
    for f in expand(args.tg):
        n = len(pairs)
        pairs += tg_pairs(f)
        print(f"ТГ         {f}: +{len(pairs) - n} пар")

    vod_files = list(expand(args.vod))
    sub_files = list(expand(args.subs))

    for idx, f in enumerate(vod_files):
        msgs = parse_vod_comments(f)
        n = len(pairs)
        pairs += vod_pairs(msgs)
        print(f"VOD чат    {f}: +{len(pairs) - n} пар")
        if idx < len(sub_files) and Path(sub_files[idx]).is_file():
            subs = parse_vtt(sub_files[idx])
            ns = len(pairs)
            pairs += align_subs_with_chat(subs, msgs)
            print(f"VOD сабы   {sub_files[idx]}: +{len(pairs) - ns} пар (речь стримера -> реакция чата)")

    bugs = []
    for f in expand(args.bugurt):
        n = len(bugs)
        bugs += bugurt_texts(f)
        print(f"Бугурты    {f}: +{len(bugs) - n}")

    cap = max(500, int(len(pairs) * 0.25))
    if len(bugs) > cap:
        bugs = random.sample(bugs, cap)
        print(f"Бугурты урезаны до {cap} (<=25%)")

    total = [f"{args.human}: {q}\n{args.bot}: {a}</s>" for q, a in pairs]
    total += [f"{args.human}: расскажи историю\n{args.bot}: {b}</s>" for b in bugs]

    for f in expand(args.ready):
        blocks = read_ready_blocks(f, mult=1)
        total += blocks
        print(f"Готовые    {f}: +{len(blocks)} пар")

    if args.cat:
        cat_blocks = read_ready_blocks(args.cat, mult=args.cat_mult)
        total += cat_blocks
        print(f"Кошачий    {args.cat} (x{args.cat_mult}): +{len(cat_blocks)} пар")

    random.shuffle(total)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(total), encoding="utf-8")
    print(f"\nИтого в {out}: {len(total)} полноценных пар!")


if __name__ == "__main__":
    main()
