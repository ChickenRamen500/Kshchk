#!/usr/bin/env python3
"""Проверка Кшчк перед запуском: что на месте, чего не хватает и куда класть.

  python tools/preflight.py

Выход: 0 — всё готово, 1 — сначала доложи недостающее.
Совпадает с docker/entrypoint.sh по строгости, но рассказывает подробнее.
"""
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bot"))

try:
    sys.stdout.reconfigure(errors="replace")
except Exception:
    pass

OK, NO, INFO = "✔", "✘", "•"
rows = []
missing = 0


def ok(text):
    rows.append((OK, text, ""))


def no(text, hint):
    global missing
    missing += 1
    rows.append((NO, text, hint))


def info(text):
    rows.append((INFO, text, ""))


def human(size):
    return f"{size / 2**20:.0f} МБ" if size >= 2**20 else f"{size / 2**10:.0f} КБ"


def rel(p):
    try:
        return str(p.relative_to(ROOT)).replace("\\", "/")
    except ValueError:
        return str(p)


def finish():
    print()
    for mark, text, hint in rows:
        print(f" [{mark}] {text}")
        if hint:
            print(f"      → {hint}")
    print()
    if missing:
        print(f"Итог: не хватает {missing}. Сначала доложи недостающее, потом запускай.")
        print("      (из docker/: docker compose up --build -d, либо python bot/kshchk.py)")
        sys.exit(1)
    print("Итог: всё на месте — можно запускать (из docker/: docker compose up --build -d).")


def main():
    print("Проверка Кшчк перед запуском\n" + "=" * 26 + "\n")

    # 1. настройки
    cfg_file = ROOT / "config.txt"
    if not cfg_file.is_file():
        no("config.txt — нет",
           "скопируй config.example.txt в config.txt и заполни (README, «Конфиг»)")
        finish()
        return
    ok("config.txt — найден")
    try:
        from config import load, path
        cfg = load()
    except SystemExit as e:
        no("config.txt не читается", str(e))
        finish()
        return
    ok("config.txt — читается")

    # 2. модель (мозг)
    model = path(cfg, "MODEL")
    if model.is_file():
        ok(f"{rel(model)} — {human(model.stat().st_size)}")
    else:
        no(f"{rel(model)} — нет",
           "сконвертируй Квен: .\\tools\\convert_gguf.ps1 -Model .\\kshchk-qwen -Out .\\model\\kshchk-qwen.gguf -Quant q4_k_m")

    # 3. платформы
    twitch = cfg["TWITCH_CHANNEL"] or cfg["TWITCH_OAUTH"] or cfg["BOT_NICK"]
    tg = cfg["TG_TOKEN"]
    if not (twitch or tg):
        no("платформа не выбрана",
           "заполни TG_TOKEN (Телеграм) или TWITCH_* (Твич) в config.txt")
    if twitch:
        if cfg["TWITCH_CHANNEL"] and cfg["TWITCH_OAUTH"] and cfg["BOT_NICK"]:
            ok(f"Твич: #{cfg['TWITCH_CHANNEL']}")
        else:
            no("Твич настроен не полностью",
               "нужны все три: TWITCH_CHANNEL, TWITCH_OAUTH, BOT_NICK")
        if cfg["TWITCH_OAUTH"] and not cfg["TWITCH_OAUTH"].startswith("oauth:"):
            no("TWITCH_OAUTH не того вида", "токен вида oauth:... с twitchapps.com/tmi")
    if tg:
        if re.fullmatch(r"\d+:[\w-]{30,}", tg):
            extra = f", чаты: {cfg['TG_CHATS']}" if cfg["TG_CHATS"] else " (все чаты и ЛС)"
            ok("Телеграм: токен заполнен" + extra)
        else:
            no("TG_TOKEN не похож на токен", "возьми у @BotFather (вида 123456789:AA...)")

    # 4. уши (нужны, только если слушаем стрим)
    if cfg["STREAM_URL"]:
        for key in ("ASR_MODEL", "ASR_VAD"):
            f = path(cfg, key)
            if f.is_file():
                ok(f"{rel(f)} — {human(f.stat().st_size)}")
            else:
                no(f"{rel(f)} — нет (нужна для прослушки стрима)",
                   "git clone --depth 1 https://github.com/dkaraush/tinyasr.git и скопируй "
                   "tinyasr/models/en-ru-uk.tzf.gz и silero_vad.onnx.gz в model/")
    else:
        info("уши выключены (STREAM_URL пусто) — ASR-файлы не нужны")

    # 5. мелочи из репозитория
    for name, hint in (("replies.json", "файл есть в репозитории — git pull"),
                       ("banwords.txt", "файл есть в репозитории — git pull")):
        f = ROOT / name
        if f.is_file():
            ok(f"{name} — {human(f.stat().st_size)}")
        else:
            no(f"{name} — нет", hint)

    # 6. докер
    if (ROOT / "docker" / "docker-compose.yml").is_file():
        ok("docker/docker-compose.yml — на месте")
    if shutil.which("docker"):
        ok("docker — установлен")
    else:
        info("docker не найден в PATH — для контейнера нужен Docker Desktop "
             "(можно и без докера: python bot/kshchk.py, но нужен llama-server)")

    # 7. подсказки
    info("config.txt не коммить и не пересылай — там токены")
    info("данные кошки (юзеры Телеграма) пишутся в data/tg_users.txt — создастся сама")

    finish()


if __name__ == "__main__":
    main()
