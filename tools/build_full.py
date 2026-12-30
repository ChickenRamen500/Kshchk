#!/usr/bin/env python3
"""Сборка ПОЛНОГО датасета Кшчк: dataset/train_full.txt — одна команда, все исходники.

  python tools/build_full.py            # из папки проекта
  python tools/build_full.py --cat-target 0.15 --seed 7

Что берёт из dataset/ (автоматом):
  train.txt      — готовые пары «Чат: ...\nКшчк: ...</s>» (режем по </s>, пары не рвём)
  cat_lore.txt   — кошачий лор (дублируется до нужной доли, --cat-target, по умолчанию 12%)
  vod*.json      — чаты стримов: пары соседних сообщений разных людей; kreo_bot и
                   боты выкидываются, ссылки и @юзернеймы вычищаются
  *.vtt          — субтитры стримера: реплики склеиваются во фразы и связываются
                   с реакцией чата. Если саб совпадает с vod-ом по заголовку/длительности —
                   по таймкодам (речь → что ответил чат в следующие 3–15 с);
                   иначе — со случайными реакциями из пула чата.

Гарантии результата:
  - количество строк «Чат:» равно количеству строк «Кшчк:» (пара = ровно 2 строки);
  - в каждой паре сначала Чат, затем Кшчк, ответ кончается на </s>;
  - кошачий лор размазан равномерно (проверка по третям файла);
  - дубликаты пар схлопываются (кроме намеренного апсемплинга кошачьего лора).
"""
import argparse
import glob
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "dataset"

BOTS = {"nightbot", "streamelements", "moobot", "fossabot", "wizebot", "kreo_bot"}
CUE_TIME = re.compile(r"(\d{2}:\d{2}:\d{2})[.,](\d{3})\s-->\s(\d{2}:\d{2}:\d{2})[.,](\d{3})")
TAGS = re.compile(r"<[^>]+>")
LETTERS = re.compile(r"[а-яёa-z]", re.I)


def clean(text):
    if isinstance(text, list):  # экспорт ТГ: кусочки с типами
        parts = []
        for item in text:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") not in ("link", "mention", "bot_command"):
                parts.append(item.get("text", ""))
        text = "".join(parts)
    if not isinstance(text, str):
        return ""
    text = re.sub(r"http\S+", "", text)          # ссылки
    text = re.sub(r"@[\w\d_]+", "", text)         # @юзернеймы — не тегаем чужих
    text = re.sub(r"\s+", " ", text).strip()
    return text


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# ---------- готовые пары (train.txt / cat_lore.txt) ----------

def read_ready(path):
    """Пары по маркеру </s> — никогда не рвём посреди пары. Возвращает [(q, a)]."""
    raw = Path(path).read_text(encoding="utf-8-sig")  # -sig срезает BOM в cat_lore
    pairs = []
    for block in raw.split("</s>"):
        block = block.strip()
        if not (block.startswith("Чат:") and "\nКшчк:" in block):
            continue  # битые хвосты без пары — вон
        q_line, a_line = block.split("\nКшчк:", 1)
        q = clean(q_line.replace("Чат:", "", 1))
        a = clean(a_line)
        if 2 <= len(q) <= 400 and 2 <= len(a) <= 400:
            pairs.append((q, a))
    return pairs


# ---------- VOD-чаты ----------

def vod_messages(path):
    """[(сек, юзер, текст)]: боты и команды выкинуты, текст вычищен,
    подряд идущие сообщения одного юзера склеены (флуд одним постом = одна реплика)."""
    msgs = []
    for c in load_json(path).get("comments", []):
        user = ((c.get("commenter") or {}).get("name") or "").lower()
        if user in BOTS:
            continue
        body = clean(c.get("message", {}).get("body", ""))
        if not body or body.startswith("!"):
            continue
        sec = float(c.get("content_offset_seconds", 0))
        if msgs and msgs[-1][1] == user and sec - msgs[-1][0] < 60:
            msgs[-1] = (msgs[-1][0], user, (msgs[-1][2] + " " + body).strip())
        else:
            msgs.append((sec, user, body))
    msgs.sort(key=lambda m: m[0])
    return msgs


def vod_adjacent_pairs(msgs):
    """Пары соседних реплик от разных людей."""
    pairs = []
    for (_, u1, q), (_, u2, a) in zip(msgs, msgs[1:]):
        if u1 != u2 and 2 <= len(q) <= 150 and 2 <= len(a) <= 120:
            pairs.append((q, a))
    return pairs


def vod_title_hours(path):
    d = load_json(path)
    title = (d.get("video") or {}).get("title") or ""
    secs = [float(c.get("content_offset_seconds", 0)) for c in d.get("comments", [])]
    return title, (max(secs) / 3600 if secs else 0)


# ---------- VTT-субтитры ----------

def to_sec(stamp):
    h, m, s = stamp.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def vtt_cues(path):
    """[(start, end, текст)]: тайм-теги срезаны, мусор одной-буквы выкинут."""
    cues = []
    start = end = None
    buf = []
    for line in Path(path).read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        m = CUE_TIME.match(line)
        if m:
            if start is not None and buf:
                text = clean(TAGS.sub("", " ".join(buf)))
                if text and LETTERS.search(text) and len(text) >= 5:
                    cues.append((start, end, text))
            start, end = to_sec(m.group(1)), to_sec(m.group(3))
            buf = []
        elif line and start is not None and not line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")):
            buf.append(line)
    if start is not None and buf:
        text = clean(TAGS.sub("", " ".join(buf)))
        if text and LETTERS.search(text) and len(text) >= 5:
            cues.append((start, end, text))
    return cues


def utterances(cues, min_len=25, max_len=170):
    """Склейка обрывков автосабов во фразы: «не знаю. | некуда тыкать.» → одна реплика."""
    out, buf, end_t = [], "", None
    for s, e, t in cues:
        if not buf:
            buf, end_t = t, e
        elif len(buf) + 1 + len(t) <= max_len:
            buf, end_t = buf + " " + t, e
        else:
            if len(buf) >= min_len:
                out.append((end_t, buf))
            buf, end_t = (t, e) if len(t) <= max_len else ("", None)
    if len(buf) >= min_len:
        out.append((end_t, buf))
    return out


def align_speech_with_chat(utts, msgs, window=(3.0, 15.0)):
    """Речь стримера (конец фразы) → до 2 реакций чата в окне 3–15 секунд."""
    pairs = []
    for end_t, speech in utts:
        if not (10 <= len(speech) <= 180):
            continue
        picked = 0
        for sec, _user, body in msgs:
            if sec <= end_t + window[0]:
                continue
            if sec > end_t + window[1]:
                break
            if 3 <= len(body) <= 120:
                pairs.append((speech, body))
                picked += 1
                if picked == 2:
                    break
    return pairs


def norm_pair(q, a):
    return (q.casefold().replace("ё", "е"), a.casefold().replace("ё", "е"))


def title_key(title):
    return re.sub(r"[^а-яёa-z\d]+", "", title.casefold())[:40]


# ---------- сборка ----------

def main():
    ap = argparse.ArgumentParser(description="Сборка ПОЛНОГО датасета train_full.txt")
    ap.add_argument("--cat-target", type=float, default=0.12,
                    help="доля кошачьего лора в итоге (0.12 = 12%%; ориентир из чата с Gemini — 10–15%%)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="dataset/train_full.txt")
    args = ap.parse_args()
    random.seed(args.seed)

    # 1. готовые пары из train.txt
    train_pairs = read_ready(DATA / "train.txt") if (DATA / "train.txt").is_file() else []
    print(f"train.txt      : {len(train_pairs)} готовых пар")

    # 2. VOD-чаты: пары соседей + заголовки/длительности для сопоставления с сабами
    vod_files = sorted(glob.glob(str(DATA / "vod*.json")))
    vod_msgs, vod_meta, chat_pairs = {}, {}, []
    for f in vod_files:
        msgs = vod_messages(f)
        vod_msgs[f] = msgs
        vod_meta[f] = vod_title_hours(f)
        n = len(chat_pairs)
        chat_pairs += vod_adjacent_pairs(msgs)
        title, hours = vod_meta[f]
        print(f"{Path(f).name:<14}: {len(msgs)} сообщений, +{len(chat_pairs) - n} пар ({hours:.1f} ч) «{title[:40]}")

    # 3. VTT: речь стримера. Совпадение с vod — по заголовку, иначе по длительности.
    vtt_files = sorted(glob.glob(str(DATA / "*.vtt")))
    pool = [a for _, a in chat_pairs if 3 <= len(a) <= 120] + \
           [a for _, a in train_pairs if 3 <= len(a) <= 120]
    random.shuffle(pool)
    used = {}
    speech_pairs = []
    for f in vtt_files:
        utts = utterances(vtt_cues(f))
        vtt_name = Path(f).name
        key = title_key(re.sub(r"\[.*?\]", "", vtt_name))
        match = None
        for vf, (title, hours) in vod_meta.items():
            if key and key[:15] and key[:15] in title_key(title):
                match = vf
                break
        if match is None:
            vtt_hours = (utts[-1][0] / 3600 if utts else 0)
            for vf, (title, hours) in vod_meta.items():
                if abs(hours - vtt_hours) < 0.05:  # расхождение до 3 минут — то же стрим
                    match = vf
                    break
        n = len(speech_pairs)

        def from_pool(u):
            """фраза без своей реакции → случайная реакция из пула чата (≤2 раза на ответ)"""
            added = 0
            if 10 <= len(u) <= 180:
                for i in range(len(pool)):
                    a = pool[i]
                    if used.get(a, 0) < 2:
                        used[a] = used.get(a, 0) + 1
                        speech_pairs.append((u, a))
                        added = 1
                        break
            return added

        if match:
            got = align_speech_with_chat(utts, vod_msgs[match])
            speech_pairs += got
            matched = {q for q, _ in got}
            pool_fallback = sum(from_pool(s) for _t, s in utts
                                if 10 <= len(s) <= 180 and s not in matched)
            print(f"{vtt_name[:44]:<46}: {len(utts)} фраз, +{len(got)} пар по таймкодам "
                  f"(→ {Path(match).name}), +{pool_fallback} из пула")
        else:
            got = sum(from_pool(u[1]) for u in utts)
            print(f"{vtt_name[:44]:<46}: {len(utts)} фраз, +{got} пар с реакциями из пула (vod не совпал)")

    # 4. дедупликация (кроме будущего кошачьего апсемплинга)
    seen, uniq = set(), []
    for q, a in train_pairs + chat_pairs + speech_pairs:
        k = norm_pair(q, a)
        if k not in seen:
            seen.add(k)
            uniq.append((q, a))
    dropped = len(train_pairs) + len(chat_pairs) + len(speech_pairs) - len(uniq)
    print(f"дубликаты      : −{dropped} пар")

    # 5. кошачий лор — до целевой доли (Gemini: 10–15%)
    cat_pairs = read_ready(DATA / "cat_lore.txt") if (DATA / "cat_lore.txt").is_file() else []
    mult = 1
    if cat_pairs and uniq:
        ideal = args.cat_target * len(uniq) / ((1 - args.cat_target) * len(cat_pairs))
        mult = max(1, round(ideal))
    total_pairs = uniq + cat_pairs * mult
    share = len(cat_pairs) * mult / len(total_pairs) if total_pairs else 0
    print(f"cat_lore.txt   : {len(cat_pairs)} пар × {mult} = {len(cat_pairs) * mult} "
          f"({share:.0%} итога, цель {args.cat_target:.0%})")

    # 6. перемешать — лор размазывается по файлу равномерно
    random.shuffle(total_pairs)
    lines = []
    for q, a in total_pairs:
        lines.append(f"Чат: {q}")
        lines.append(f"Кшчк: {a}</s>")
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # 7. проверки — обязательные
    rows = out.read_text(encoding="utf-8").splitlines()
    n_chat = sum(1 for r in rows if r.startswith("Чат:"))
    n_bot = sum(1 for r in rows if r.startswith("Кшчк:"))
    ok_alt = all((r.startswith("Чат:")) == (i % 2 == 0) for i, r in enumerate(rows) if r.strip())
    ok_eos = all(r.rstrip().endswith("</s>") for i, r in enumerate(rows) if i % 2 == 1)
    CATRX = re.compile(r"мяу|мур|вискас|лапк|хвост|кошк|усик|коробк|корм|пушист|тыгыдык")
    cat_lines = sum(1 for r in rows if r.startswith("Кшчк:") and CATRX.search(r[6:].casefold()))
    third = len(rows) // 3
    t1 = sum(1 for r in rows[:third] if r.startswith("Кшчк:") and CATRX.search(r[6:].casefold()))
    t3 = sum(1 for r in rows[2 * third:] if r.startswith("Кшчк:") and CATRX.search(r[6:].casefold()))
    print("\n=== ПРОВЕРКИ ===")
    print(f"строк всего {len(rows)} | Чат: {n_chat} | Кшчк: {n_bot} | равны: {n_chat == n_bot}")
    print(f"чередование Чат→Кшчк: {'OK' if ok_alt else 'СЛОМАНО'} | </s> на ответах: {'OK' if ok_eos else 'НЕТ'}")
    print(f"кошачьих реплик ~{cat_lines} ({cat_lines / max(1, n_bot):.0%} ответов), по третям: {t1} / {t3} "
          f"(размазано {'равномерно' if abs(t1 - t3) <= max(3, third // 100) else 'неровно'})")
    if not (n_chat == n_bot and ok_alt and ok_eos):
        print("ОШИБКА: инварианты нарушены, файл НЕ готов к обучению")
        sys.exit(1)
    print(f"\nГотово: {args.out} — {len(total_pairs)} пар / {len(rows)} строк.")


if __name__ == "__main__":
    main()
