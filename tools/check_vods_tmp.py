#!/usr/bin/env python3
"""Проверка файла с парами из VOD'ов: формат, длины, мусор.

  python tools/check_vods_tmp.py dataset/train_vods1.txt

Правила пары:
  Чат: <вопрос 5–140 симв.>
  Кшчк: <ответ 5–180 симв.></s>
— без пустых строк, без @юзернеймов, ссылок и t.me; пары чередуются.
"""
import sys
from pathlib import Path

Q_MIN, Q_MAX = 5, 140
A_MIN, A_MAX = 5, 180


def check(path):
    raw = Path(path).read_text(encoding="utf-8-sig")
    lines = raw.splitlines()
    errs = []
    if len(lines) % 2:
        errs.append(f"нечётное число строк: {len(lines)}")
    for i, line in enumerate(lines):
        n = i + 1
        if not line.strip():
            errs.append(f"стр {n}: пустая строка")
            continue
        if i % 2 == 0:
            if not line.startswith("Чат: "):
                errs.append(f"стр {n}: нет префикса 'Чат: ': {line[:40]!r}")
                continue
            body = line[5:]
            if not (Q_MIN <= len(body) <= Q_MAX):
                errs.append(f"стр {n}: длина вопроса {len(body)} вне [{Q_MIN},{Q_MAX}]: {body[:40]!r}")
        else:
            if not line.startswith("Кшчк: "):
                errs.append(f"стр {n}: нет префикса 'Кшчк: ': {line[:40]!r}")
                continue
            if not line.endswith("</s>"):
                errs.append(f"стр {n}: нет </s> в конце")
                continue
            body = line[6:-4]
            if not (A_MIN <= len(body) <= A_MAX):
                errs.append(f"стр {n}: длина ответа {len(body)} вне [{A_MIN},{A_MAX}]: {body[:40]!r}")
        seg = line[6:-4] if (i % 2 and line.endswith("</s>")) else line[5:]
        for bad in ("@", "http", "t.me"):
            if bad in seg:
                errs.append(f"стр {n}: содержит {bad!r}")
    print(f"строк: {len(lines)} (пар: {len(lines) // 2})")
    if errs:
        for e in errs[:40]:
            print("ОШИБКА:", e)
        sys.exit(1)
    print("ФОРМАТ OK")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("использование: python tools/check_vods_tmp.py <файл>")
        sys.exit(2)
    check(sys.argv[1])
