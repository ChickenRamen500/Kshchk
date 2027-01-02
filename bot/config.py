"""Чтение config.txt и переменных окружения (KSHCHK_ИМЯ_КЛЮЧА)."""
import os
import re
from pathlib import Path

# папка проекта: там config.txt, model/, replies.json
ROOT = Path(__file__).resolve().parent.parent

DEFAULTS = {
    # — Твич —
    "TWITCH_CHANNEL": "",      # имя канала без решётки, например beefarmer
    "TWITCH_OAUTH": "",        # токен вида oauth:... (twitch.tv/twitchapps/tmi)
    "BOT_NICK": "",            # ник аккаунта бота, например kshchk_bot
    # — Телеграм —
    "TG_TOKEN": "",            # токен от @BotFather (вида 123456789:AA...)
    "TG_CHATS": "",            # ID чатов через запятую; пусто = все чаты, где сидит кошка
    "TG_USERS_FILE": "data/tg_users.txt",  # @юзеры, которых можно тегать (кошка дописывает сама)
        # — мозг (llama.cpp) —
    "MODEL": "model/kshchk-qwen.gguf",  # GGUF-файл Qwen2.5-1.5B
    "MODEL_KIND": "qwen",               # auto (по имени файла: есть "qwen" → qwen) | qwen
    "PROMPT_STYLE": "chat", # chat: «Чат: ...\nКшчк:» | chatml: <|im_start|>user/assistant (для Qwen-инструктивок)
    "LLAMA_HOST": "127.0.0.1",
    "LLAMA_PORT": "8080",
    "LLAMA_THREADS": "2",      # потоков под генерацию (на 4 ядрах — 2)
    "LLAMA_BIN": "",           # путь к llama-server; пусто = авто (Docker / llama.cpp/build)
    # — уши (TinyASR) —
    "ASR_MODEL": "model/en-ru-uk.tzf.gz",
    "ASR_VAD": "model/silero_vad.onnx.gz",
    "ASR_LANG": "ru",
    "ASR_BIN": "",             # путь к tinyasr-cli; пусто = авто (Docker / listener/target)
    "ASR_THREADS": "2",
    "STREAM_URL": "",          # https://twitch.tv/канал; пусто = стрим не слушать
    # — характер —
    "HUMAN_TAG": "Чат",        # метка человека (как при дообучении)
    "BOT_TAG": "Кшчк",         # метка кошки (как при дообучении)
    "BOT_NAMES": "кшчк,кошка,кашка,блоховоз",  # как звать кошку в чате
    # — поведение —
    "REPLY_COOLDOWN": "25",    # минимум секунд между репликами (в каждом чате отдельно)
    "REPLY_CHANCE": "0.08",    # шанс ответить на случайное сообщение чата
    "SPEECH_EVERY": "60",      # раз в N секунд реагировать на услышанное со стрима
    # — генерация —
    "MAX_TOKENS": "45",
    "TEMPERATURE": "0.6",
    "TOP_K": "40",
    "TOP_P": "0.9",
    "REPEAT_PENALTY": "1.05",  # строго ≤ ~1.08: выше — у Qwen лезут иероглифы в ответах
    "ATTEMPTS": "4",           # попыток сгенерить нормальный ответ
}

_NUM = {"REPLY_COOLDOWN", "SPEECH_EVERY", "MAX_TOKENS", "ATTEMPTS", "LLAMA_THREADS", "ASR_THREADS", "TOP_K"}
_FLOAT = {"REPLY_CHANCE", "TEMPERATURE", "TOP_P", "REPEAT_PENALTY"}


def parse(path):
    values = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            key, sep, value = line.partition("=")
            key = key.strip()
            if not sep or key not in DEFAULTS or key in values:
                raise SystemExit(
                    f"Ошибка config.txt: строка «{line[:60]}». Разрешённые ключи: {', '.join(DEFAULTS)}."
                )
            values[key] = value.strip()
    out = dict(DEFAULTS)
    out.update(values)
    for key in DEFAULTS:  # переменные окружения KSHCHK_ИМЯ_КЛЮЧА имеют приоритет
        env = os.getenv("KSHCHK_" + key)
        if env is not None and env.strip():
            out[key] = env.strip()
    return out


def typed(cfg):
    for key in _NUM:
        cfg[key] = int(cfg[key])
    for key in _FLOAT:
        cfg[key] = float(cfg[key])
    return cfg


def load():
    return typed(parse(ROOT / "config.txt"))


def path(cfg, key):
    """Путь из конфига относительно папки проекта."""
    p = Path(cfg[key])
    return p if p.is_absolute() else (ROOT / p)


def check(cfg):
    """Проверка настроек. Возвращает список ошибок."""
    errors = []
    twitch = cfg["TWITCH_CHANNEL"] or cfg["TWITCH_OAUTH"] or cfg["BOT_NICK"]
    tg = cfg["TG_TOKEN"]
    if not (twitch or tg):
        errors.append("Нечего запускать: заполни TG_TOKEN (Телеграм) или TWITCH_CHANNEL/OAUTH/NICK (Твич) в config.txt.")
    if twitch and not (cfg["TWITCH_CHANNEL"] and cfg["TWITCH_OAUTH"] and cfg["BOT_NICK"]):
        errors.append("Твич: нужны все три — TWITCH_CHANNEL, TWITCH_OAUTH и BOT_NICK.")
    if cfg["TWITCH_OAUTH"] and not cfg["TWITCH_OAUTH"].startswith("oauth:"):
        errors.append("TWITCH_OAUTH должен быть вида oauth:... (токен с twitch.tv/twitchapps/tmi).")
    if tg and not re.fullmatch(r"\d+:[\w-]{30,}", tg):
        errors.append("TG_TOKEN не похож на токен от @BotFather (вида 123456789:AA...).")
    if cfg["TG_CHATS"] and not re.fullmatch(r"\s*-?\d+(?:\s*,\s*-?\d+)*\s*", cfg["TG_CHATS"]):
        errors.append("TG_CHATS: числовые ID чатов через запятую (ID группы — отрицательный).")   
    if not path(cfg, "MODEL").is_file():
        errors.append(f"Нет файла модели {path(cfg, 'MODEL')} — клади kshchk-qwen.gguf в model/ (см. model/README.md).")
    if cfg["STREAM_URL"]:
        for key in ("ASR_MODEL", "ASR_VAD"):
            if not path(cfg, key).is_file():
                errors.append(f"Нет файла {path(cfg, key)} — нужен для прослушки стрима (см. model/README.md).")
    return errors
