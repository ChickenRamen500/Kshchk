#!/usr/bin/env python3
"""Сборка ПОЛНОГО датасета Кшчк из курируемых txt-файлов в dataset/ — одной командой.

  python tools/build_full.py                          # формат qwen (Qwen2.5, EOS <|im_end|>)
  python tools/build_full.py --format qwen --chatml   # Qwen в ChatML-обёртке
  python tools/build_full.py --format gpt             # старый ruGPT3 (EOS </s>) — на всякий случай
  python tools/build_full.py --seed 7                 # другая перетасовка

Баланс 70/10/10/10 (как договорились после тестов Квен на стриме):
  основа ~70%   — train_vods*.txt + train_tg_chat*.txt: чат стримов + тг-чат.
                  Берётся ЦЕЛИКОМ — это «живая» часть, она и задаёт характер.
  геншин ~10%   — train_genshin_kshchk*.txt: мемы, гача-скам, жиза комьюнити.
  кошка ~10%    — cat_lore*.txt: кошачий лор.
  бугурты ~10%  — train_bugurt*.txt: паста + реакция Кшчк.

Каждая корзина доводится до target = len(основа) * 10/70 пар: лишнее сэмплируется
вниз, недостающее добирается дублями (максимум x3, дальше — как есть).

Сырые исходники (vod*.json/.vtt, chat*.json, bugurt*.json, genshin*.json) сборкой
БОЛЬШЕ НЕ ЧИТАЮТСЯ — в дело идут только курируемые train_*.txt (vod- и genshin-исходники
лежат в dataset/raw_backup/, chat/bugurt-исходники остаются в dataset/ — их читает агент).
Старые train_genshin*.txt (без «_kshchk») в сборку не входят.

Гарантии (проверяются в конце, при нарушении exit 1):
  - строк «Чат:» ровно столько же, сколько «Кшчк:»;
  - в каждой паре сначала Чат, затем Кшчк, ответ кончается на EOS (</s> или <|im_end|>);
  - доли корзин печатаются в === ПРОВЕРКИ === (цель 70/10/10/10);
  - дубликаты внутри корзин схлопнуты (кроме намеренного добора коротких корзин);
  - кошачий лор размазан по файлу равномерно (проверка по третям).
"""
import argparse
import glob
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "dataset"

EOS = {"gpt": "</s>", "qwen": "<|im_end|>"}

CORE_SHARE = 0.70     # доля основы в итоге
BASKET_SHARE = 0.10   # доля каждой тематической корзины
MAX_DUP = 3           # во сколько раз максимум дублировать короткую корзину

# — маршрутизация масок: какие файлы в какую корзину —
CORE_MASKS = ("train_vods*.txt", "train_tg_chat*.txt")   # живое: стримы + тг-чат
GENSHIN_MASKS = ("train_genshin_kshchk*.txt",)           # НОВЫЙ геншин (старый train_genshin*.txt не читаем)
CAT_MASKS = ("cat_lore*.txt",)
BUGURT_MASKS = ("train_bugurt*.txt",)


def clean(text):
    text = re.sub(r"http\S+", "", text)       # ссылки
    text = re.sub(r"@[\w\d_]+", "", text)     # @юзернеймы — не тегаем чужих
    text = re.sub(r"\s+", " ", text).strip()
    return text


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


def norm_pair(q, a):
    return (q.casefold().replace("ё", "е"), a.casefold().replace("ё", "е"))


def dedup(pairs):
    seen, uniq = set(), []
    for q, a in pairs:
        k = norm_pair(q, a)
        if k not in seen:
            seen.add(k)
            uniq.append((q, a))
    return uniq


def load_basket(masks, label):
    """Все txt по маскам корзины → уникальные пары [(q, a)]."""
    pairs = []
    for pattern in masks:
        for f in sorted(glob.glob(str(DATA / pattern))):
            n = len(pairs)
            pairs += read_ready(f, eos="</s>")  # исходники всегда в формате gpt (</s>)
            print(f"{label:<9} {Path(f).name}: +{len(pairs) - n} пар")
    return dedup(pairs)


def fit_basket(pairs, target):
    """Довести корзину до target пар: лишнее сэмплируем вниз, недостающее дублируем."""
    if not pairs or target <= 0:
        return []
    if len(pairs) >= target:
        return random.sample(pairs, target)
    out = list(pairs)
    while len(out) < target and len(out) < MAX_DUP * len(pairs):
        out += random.sample(pairs, min(len(pairs), target - len(out)))
    return out


def main():
    ap = argparse.ArgumentParser(description="Сборка ПОЛНОГО датасета train_full*.txt, баланс 70/10/10/10")
    ap.add_argument("--format", choices=("qwen", "gpt"), default="qwen",
                    help="qwen: EOS <|im_end|> (Qwen2.5) | gpt: EOS </s> (старый ruGPT3)")
    ap.add_argument("--chatml", action="store_true",
                    help="--format qwen: обернуть пары в <|im_start|>user/assistant (для ChatML-дообучения)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default=None, help="итоговый файл (умолчание: dataset/train_full_qwen.txt или train_full.txt)")
    args = ap.parse_args()
    random.seed(args.seed)
    eos = EOS[args.format]
    out = Path(args.out) if args.out else DATA / ("train_full_qwen.txt" if args.format == "qwen" else "train_full.txt")

    # 1. основа (~70%): стримы + тг-чат — целиком
    core = load_basket(CORE_MASKS, "основа")
    if not core:
        print("ОШИБКА: основа пуста — нет файлов по маскам " + ", ".join(CORE_MASKS))
        sys.exit(1)
    print(f"основа (стримы + тг-чат, без дублей): {len(core)} пар — берётся целиком")

    # 2. тематические корзины (~10% итога каждая)
    target = max(1, round(len(core) * BASKET_SHARE / CORE_SHARE))
    genshin = fit_basket(load_basket(GENSHIN_MASKS, "геншин"), target)
    cat = fit_basket(load_basket(CAT_MASKS, "кошачий"), target)
    bugs = fit_basket(load_basket(BUGURT_MASKS, "бугурты"), target)
    print(f"корзины: цель — по {target} пар (~10% итога каждая)")

    # сырые исходники в dataset/ сборкой не читаются (это исходники для курируемых txt)
    leftovers = sorted(p.name for p in DATA.glob("*.json"))
    if leftovers:
        print(f"напоминание: {', '.join(leftovers)} сборкой не читаются — "
              f"это исходники для курируемых train_*.txt")

    # 3. склейка + перемешивание
    total_pairs = core + genshin + cat + bugs
    random.shuffle(total_pairs)

    def render(q, a):
        if args.format == "qwen" and args.chatml:
            return (f"<|im_start|>user\nЧат: {q}<|im_end|>\n"
                    f"<|im_start|>assistant\nКшчк: {a}{eos}")
        return f"Чат: {q}\nКшчк: {a}{eos}"

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(render(q, a) for q, a in total_pairs) + "\n", encoding="utf-8")

    # 4. обязательные проверки (универсальные: работают и для chat, и для chatml)
    text = out.read_text(encoding="utf-8")
    rows = [r for r in text.splitlines() if r.strip()]
    n_chat = sum(1 for r in rows if r.startswith("Чат:"))
    n_bot = sum(1 for r in rows if r.startswith("Кшчк:"))
    sep = "<|im_start|>user" if (args.format == "qwen" and args.chatml) else eos
    blocks = [b for b in text.split(sep) if b.strip()]
    ok_blocks = all(b.count("Чат:") == 1 and b.count("Кшчк:") == 1
                    and b.index("Чат:") < b.index("Кшчк:") for b in blocks)
    ok_alt = True
    if not (args.format == "qwen" and args.chatml):  # в chat-формате пара = ровно 2 строки
        ok_alt = all(r.startswith("Чат:") == (i % 2 == 0) for i, r in enumerate(rows))
    CATRX = re.compile(r"мяу|мур|вискас|лапк|хвост|кошк|усик|коробк|корм|пушист|тыгыдык")
    third = len(rows) // 3
    t1 = sum(1 for r in rows[:third] if r.startswith("Кшчк:") and CATRX.search(r[6:].casefold()))
    t3 = sum(1 for r in rows[2 * third:] if r.startswith("Кшчк:") and CATRX.search(r[6:].casefold()))

    total = len(total_pairs)

    def pct(n):
        return f"{100 * n / total:.1f}%" if total else "—"

    print("\n=== ПРОВЕРКИ ===")
    print(f"строк {len(rows)} | блоков-пар {len(blocks)} | Чат: {n_chat} | Кшчк: {n_bot} | "
          f"равны: {n_chat == n_bot == len(blocks)}")
    if args.format == "qwen" and args.chatml:
        print(f"пары целые (Чат→Кшчк): {'OK' if ok_blocks else 'СЛОМАНО'}")
    else:
        print(f"пары целые (Чат→Кшчк): {'OK' if ok_blocks else 'СЛОМАНО'} | "
              f"чередование строк: {'OK' if ok_alt else 'СЛОМАНО'}")
    print(f"баланс: основа {pct(len(core))} (цель 70%) | геншин {pct(len(genshin))} (10%) | "
          f"кошачий {pct(len(cat))} (10%) | бугурты {pct(len(bugs))} (10%)")
    for label, pairs, masks in (("геншин", genshin, GENSHIN_MASKS),
                                ("кошачий", cat, CAT_MASKS),
                                ("бугурты", bugs, BUGURT_MASKS)):
        if not pairs:
            print(f"  ⚠ корзина «{label}» ПУСТАЯ — создай файл по маске: {' / '.join(masks)}")
        elif len(pairs) < target:
            print(f"  ⚠ «{label}»: только {len(pairs)} пар из {target} — доля ниже 10%")
    print(f"кошачьи по третям: {t1} / {t3} — "
          f"{'равномерно' if abs(t1 - t3) <= max(3, third // 100) else 'НЕРОВНО'}")
    if not (n_chat == n_bot == len(blocks) and ok_blocks and ok_alt):
        print("ОШИБКА: инварианты нарушены — файл НЕ готов к обучению")
        sys.exit(1)
    print(f"\nГотово: {out} — {total} пар ({args.format}).")


if __name__ == "__main__":
    main()
