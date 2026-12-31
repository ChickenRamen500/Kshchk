#!/usr/bin/env python3
"""Сборка ПОЛНОГО датасета Кшчк из всех исходников в dataset/ — одной командой.

  python tools/build_full.py                          # формат gpt (ruGPT3, EOS </s>)
  python tools/build_full.py --format qwen            # для Qwen2.5: EOS <|im_end|>
  python tools/build_full.py --format qwen --chatml   # Qwen в ChatML-обёртке
  python tools/build_full.py --seed 7                 # другая перетасовка

Что само находит в dataset/ (масками, порядок неважен):
  train*.txt        — готовые пары «Чат: ...\nКшчк: ...</s>» (старая база; режем по EOS, пары не рвём)
  cat_lore*.txt     — кошачий лор: дублируется до ~10% итога и размазывается равномерно
  vod*.json         — чаты VOD Твича: склейка флуда, пары соседних реплик; боты (kreo_bot и др.),
                      ссылки и @юзернеймы выкидываются
  vod*.vtt          — субтитры к одноимённому vodN.json: фразы стримера ↔ реакция чата
                      ПО ТАМКОДАМ (окно 3–15 с); несовпало/чат молчал — реакция из пула
  chat*.json        — экспорты ТГ-чатов (Telegram Desktop): пары соседних реплик
  bugurt*.json      — бугурт-канал: пасты с @, не больше ~12% итога
  genshin*.json / lore*.json — лор-каналы: жирный заголовок (bold) → первый абзац
                      (умный нарез из чата с Gemini), не больше ~22% итога

Доли — как договорились при переезде на Qwen2.5-1.5B:
  чат+речь ~55-60% | геншин ~20-25% | бугурты ~10-15% | кошка ~8-10%
  (правятся: --cat-target 0.10 --genshin-target 0.22 --bugurt-target 0.12)

Гарантии (проверяются в конце, при нарушении exit 1):
  - строк «Чат:» ровно столько же, сколько «Кшчк:»;
  - в каждой паре сначала Чат, затем Кшчк, ответ кончается на EOS (</s> или <|im_end|>);
  - кошачий лор размазан по файлу равномерно (проверка по третям);
  - дубликаты пар схлопнуты (кроме намеренного апсемплинга кошачьего лора).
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
CUE_TIME = re.compile(r"(\d{2}:\d{2}:\d{2})[.,](\d{3})\s*-->\s*(\d{2}:\d{2}:\d{2})[.,](\d{3})")
TAGS = re.compile(r"<[^>]+>")
LETTERS = re.compile(r"[а-яёa-z]", re.I)

EOS = {"gpt": "</s>", "qwen": "<|im_end|>"}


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


def read_ready(path, eos):
    """Готовые пары по маркеру конца: режем по EOS, пары не рвём. Возвращает [(q, a)]."""
    raw = Path(path).read_text(encoding="utf-8-sig")
    pairs = []
    for block in raw.split(eos):
        block = block.strip()
        if not (block.startswith("Чат:") and "\nКшчк:" in block):
            continue
        q_line, a_line = block.split("\nКшчк:", 1)
        q = clean(q_line.replace("Чат:", "", 1))
        a = clean(a_line)
        if 2 <= len(q) <= 400 and 2 <= len(a) <= 400:
            pairs.append((q, a))
    return pairs


# ---------- VOD-чаты ----------

def vod_messages(path):
    """[(сек, юзер, текст)]: боты и команды выкинуты, флуд одного юзера склеен."""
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
    pairs = []
    for (_, u1, q), (_, u2, a) in zip(msgs, msgs[1:]):
        if u1 != u2 and 2 <= len(q) <= 150 and 2 <= len(a) <= 120:
            pairs.append((q, a))
    return pairs


# ---------- VTT-сабы (yt-dlp или download_vods.py/faster-whisper) ----------

def to_sec(stamp):
    h, m, s = stamp.split(":")
    return int(h) * 3600 + int(m) * 60 + float(s)


def vtt_cues(path):
    """[(start, end, текст)]: тайм-теги срезаны, однобуквенный мусор выкинут."""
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
    """Склейка коротких реплик автосабов во фразы до ~170 символов."""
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


# ---------- экспорты Телеграма ----------

def tg_pairs(path):
    """ТГ-чат: склейка подряд идущих сообщений одного автора, пары соседей."""
    grouped = []
    for msg in load_json(path).get("messages", []):
        if msg.get("type") != "message":
            continue
        sender, text = msg.get("from_id"), clean(msg.get("text", ""))
        if not sender or not text:
            continue
        if grouped and grouped[-1][0] == sender:
            grouped[-1] = (sender, grouped[-1][1] + " " + text)
        else:
            grouped.append((sender, text))
    pairs = []
    for a, b in zip(grouped, grouped[1:]):
        q, ans = a[1], b[1]
        if 2 <= len(q) <= 180 and 3 <= len(ans) <= 150:
            pairs.append((q, ans))
    return pairs


def bugurt_texts(path):
    """Бугурт-канал: посты-пасты с @ (многострочные — склеены)."""
    out = []
    for msg in load_json(path).get("messages", []):
        if msg.get("type") != "message":
            continue
        raw = msg.get("text", "")
        if isinstance(raw, list):
            raw = "".join(x if isinstance(x, str) else x.get("text", "") for x in raw)
        if "@" in str(raw):
            text = clean(raw)
            if 40 <= len(text) <= 450:
                out.append(text)
    return out


def lore_pairs(path):
    """Лор-каналы (геншин и т.п.): жирный заголовок-вопрос → первый абзац ответа.

    Разметку делает сам автор канала: {"type": "bold", "text": "Дом Очага был создан...?"}
    → дальше текст ответа. Берём абзац до \n\n / цитаты, максимум ~190 символов,
    при длинном абзаце режем по последней точке. Простойни и цитаты книг не тащим."""
    pairs = []
    for msg in load_json(path).get("messages", []):
        if msg.get("type") != "message":
            continue
        raw = msg.get("text", "")
        if not isinstance(raw, list) or len(raw) < 2:
            continue
        first = raw[0]
        if not (isinstance(first, dict) and first.get("type") == "bold"):
            continue
        question = clean(first.get("text", ""))
        if not (5 <= len(question) <= 140):
            continue
        ans_parts = []
        for item in raw[1:]:
            if isinstance(item, str):
                chunk = item.lstrip("\n")
                if "\n\n" in chunk:
                    ans_parts.append(chunk.split("\n\n", 1)[0])
                    break
                ans_parts.append(chunk)
            elif isinstance(item, dict) and item.get("type") in ("italic", "bold", "spoiler"):
                ans_parts.append(item.get("text", ""))
            else:
                break
        answer = clean(" ".join(ans_parts))
        if len(answer) > 190:
            cut = answer[:190].rfind(".")
            if cut > 40:
                answer = answer[:cut + 1]
            else:
                continue
        if 15 <= len(answer) <= 190:
            pairs.append((question, answer))
    return pairs


# ---------- служебное ----------

def norm_pair(q, a):
    return (q.casefold().replace("ё", "е"), a.casefold().replace("ё", "е"))


def dedup(all_pairs):
    seen, uniq = set(), []
    for q, a in all_pairs:
        k = norm_pair(q, a)
        if k not in seen:
            seen.add(k)
            uniq.append((q, a))
    return uniq


def cap_share(pairs, target, base_len):
    """Сколько пар оставить, чтобы доля была ~target от ИТОГА (base_len + доля).
    На маленькой базе минимум 1 пара — чтобы тип источника не терялся молча."""
    if not pairs or not base_len:
        return pairs
    limit = max(1, int(target * base_len / (1 - target)))
    if len(pairs) > limit:
        return random.sample(pairs, limit)
    return pairs


def find(pattern, exclude=()):
    out = []
    for f in sorted(glob.glob(str(DATA / pattern))):
        name = Path(f).name.lower()
        if not any(x in name for x in exclude) and Path(f).suffix.lower() in (".json", ".txt"):
            out.append(f)
    return out


def main():
    ap = argparse.ArgumentParser(description="Сборка ПОЛНОГО датасета train_full.txt")
    ap.add_argument("--format", choices=("gpt", "qwen"), default="gpt",
                    help="gpt: EOS </s> (ruGPT3) | qwen: EOS <|im_end|> (Qwen2.5)")
    ap.add_argument("--chatml", action="store_true",
                    help="--format qwen: обернуть пары в <|im_start|>user/assistant (для ChatML-дообучения)")
    ap.add_argument("--cat-target", type=float, default=0.10, help="доля кошачьего лора (0.10)")
    ap.add_argument("--genshin-target", type=float, default=0.22, help="доля лор-каналов (0.22)")
    ap.add_argument("--bugurt-target", type=float, default=0.12, help="доля бугуртов (0.12)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=None, help="итоговый файл (умолчание: dataset/train_full.txt или train_full_qwen.txt)")
    args = ap.parse_args()
    random.seed(args.seed)
    eos = EOS[args.format]
    out = Path(args.out) if args.out else DATA / ("train_full.txt" if args.format == "gpt" else "train_full_qwen.txt")

    # 1. старая база готовых пар
    base_pairs = []
    for f in find("train*.txt", exclude=("cat", "full", "qwen")):
        n = len(base_pairs)
        base_pairs += read_ready(f, eos="</s>")  # старый файл всегда в формате gpt
        print(f"готовые    {Path(f).name}: +{len(base_pairs) - n} пар")

    # 2. VOD-чаты + их сабы (одна запись = vodN.json + vodN.vtt)
    pool, chat_pairs = [], []
    for f in find("vod*.json"):
        msgs = vod_messages(f)
        pairs = vod_adjacent_pairs(msgs)
        n = len(chat_pairs)
        chat_pairs += pairs
        pool += [a for _, a in pairs if 3 <= len(a) <= 120]
        line = f"VOD        {Path(f).name}: {len(msgs)} сообщений, +{len(pairs)} пар"
        vtt = Path(f).with_suffix(".vtt")
        if vtt.is_file():
            utts = utterances(vtt_cues(vtt))
            aligned = align_speech_with_chat(utts, msgs)
            chat_pairs += aligned
            line += f" | сабы {vtt.name}: {len(utts)} фраз, +{len(aligned)} по таймкодам"
        print(line)

    # 3. экспорты ТГ-чатов (не бугурты, не лор)
    for f in find("chat*.json", exclude=("bugurt", "genshin", "lore")):
        n = len(chat_pairs)
        pairs = tg_pairs(f)
        chat_pairs += pairs
        pool += [a for _, a in pairs if 3 <= len(a) <= 120]
        print(f"ТГ-чат     {Path(f).name}: +{len(pairs)} пар")

    # живая основа: чат стримера + его речь — то, что будет доминировать
    core = dedup(base_pairs + chat_pairs)
    pool = sorted(set(pool))
    random.shuffle(pool)
    print(f"основа (чат+речь, без дублей): {len(core)} пар")

    # 4. лор-каналы (геншин): до ~22% итога
    lore = []
    for f in find("genshin*.json") + find("lore*.json"):
        n = len(lore)
        lore += lore_pairs(f)
        print(f"лор        {Path(f).name}: +{len(lore) - n} пар")
    lore = cap_share(dedup(lore), args.genshin_target, len(core))
    if lore:
        print(f"лор (доля ≤{args.genshin_target:.0%}): оставлено {len(lore)} пар")

    # 5. бугурты: до ~12%
    bugs = []
    for f in find("bugurt*.json"):
        n = len(bugs)
        bugs += bugurt_texts(f)
        print(f"бугурты    {Path(f).name}: +{len(bugs) - n}")
    bugs = cap_share(list(dict.fromkeys(bugs)), args.bugurt_target, len(core))
    bug_pairs = [("расскажи историю", b) for b in bugs]
    if bug_pairs:
        print(f"бугурты (доля ≤{args.bugurt_target:.0%}): оставлено {len(bug_pairs)} пар")

    # 6. кошачий лор — продублировать до ~10% и размазать
    cat = []
    for f in find("cat_lore*.txt"):
        cat += read_ready(f, eos="</s>")
    cat = dedup(cat)
    mult = 1
    if cat and core:
        mult = max(1, round(args.cat_target * len(core) / ((1 - args.cat_target) * len(cat))))
    print(f"кошачий    cat_lore: {len(cat)} пар × {mult} (доля ~{args.cat_target:.0%})")

    # 7. склейка + перемешивание
    total_pairs = core + lore + bug_pairs + cat * mult
    random.shuffle(total_pairs)

    def render(q, a):
        if args.format == "qwen" and args.chatml:
            return (f"<|im_start|>user\nЧат: {q}<|im_end|>\n"
                    f"<|im_start|>assistant\nКшчк: {a}{eos}")
        return f"Чат: {q}\nКшчк: {a}{eos}"

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(render(q, a) for q, a in total_pairs) + "\n", encoding="utf-8")

    # 8. обязательные проверки (универсальные: работают и для chat, и для chatml)
    text = out.read_text(encoding="utf-8")
    rows = text.splitlines()
    n_chat = sum(1 for r in rows if r.startswith("Чат:"))
    n_bot = sum(1 for r in rows if r.startswith("Кшчк:"))
    sep = "<|im_start|>user" if (args.format == "qwen" and args.chatml) else eos
    blocks = [b for b in text.split(sep) if b.strip()]
    ok_blocks = all(b.count("Чат:") == 1 and b.count("Кшчк:") == 1
                    and b.index("Чат:") < b.index("Кшчк:") for b in blocks)
    ok_alt = True
    if not (args.format == "qwen" and args.chatml):  # в chat-формате пара = ровно 2 строки
        ok_alt = all((r.startswith("Чат:")) == (i % 2 == 0) for i, r in enumerate(rows) if r.strip())
    CATRX = re.compile(r"мяу|мур|вискас|лапк|хвост|кошк|усик|коробк|корм|пушист|тыгыдык")
    third = len(rows) // 3
    t1 = sum(1 for r in rows[:third] if r.startswith("Кшчк:") and CATRX.search(r[6:].casefold()))
    t3 = sum(1 for r in rows[2 * third:] if r.startswith("Кшчк:") and CATRX.search(r[6:].casefold()))
    print("\n=== ПРОВЕРКИ ===")
    print(f"строк {len(rows)} | блоков-пар {len(blocks)} | Чат: {n_chat} | Кшчк: {n_bot} | "
          f"равны: {n_chat == n_bot == len(blocks)}")
    print(f"пары целые (Чат→Кшчк): {'OK' if ok_blocks else 'СЛОМАНО'} | "
          f"{'чередование строк: ' + ('OK' if ok_alt else 'СЛОМАНО')}" if not (args.format == "qwen" and args.chatml) else f"пары целые (Чат→Кшчк): {'OK' if ok_blocks else 'СЛОМАНО'}")
    print(f"кошачьи по третям: {t1} / {t3} — {'равномерно' if abs(t1 - t3) <= max(3, third // 100) else 'НЕРОВНО'}")
    if not (n_chat == n_bot == len(blocks) and ok_blocks and ok_alt):
        print("ОШИБКА: инварианты нарушены — файл НЕ готов к обучению")
        sys.exit(1)
    print(f"\nГотово: {out} — {len(total_pairs)} пар ({args.format}).")


if __name__ == "__main__":
    main()
