"""Временный: проверка формата пар перед дописыванием в train_genshin.txt."""
import io
import re
import sys

sys.stdout.reconfigure(encoding="utf-8")
path = sys.argv[1]
lines = [l for l in io.open(path, encoding="utf-8").read().splitlines() if l.strip()]
errs = []
if len(lines) % 2:
    errs.append(f"нечётное число строк: {len(lines)}")
n = 0
for i, l in enumerate(lines):
    q = i % 2 == 0
    if q and not l.startswith("Чат: "):
        errs.append(f"стр {i+1}: ожидалась 'Чат:', {l[:40]!r}")
        continue
    if not q and not l.startswith("Кшчк: "):
        errs.append(f"стр {i+1}: ожидалась 'Кшчк:', {l[:40]!r}")
        continue
    body = l[5:].strip()
    if not q and not body.endswith("</s>"):
        errs.append(f"стр {i+1}: нет </s> в конце")
    body = body[:-4] if not q and body.endswith("</s>") else body
    lo, hi = (10, 120) if q else (20, 220)
    if not (lo <= len(body) <= hi):
        errs.append(f"стр {i+1}: длина {len(body)} вне [{lo},{hi}]: {body[:60]!r}")
    if "@" in body or "http" in body or "t.me" in body:
        errs.append(f"стр {i+1}: мусор @/ссылка")
    n += 1
print(f"строк: {len(lines)} (пар: {len(lines)//2})")
for e in errs:
    print("ОШИБКА:", e)
if not errs:
    print("ФОРМАТ OK")
else:
    sys.exit(1)
