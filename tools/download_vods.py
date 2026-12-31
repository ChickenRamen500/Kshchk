import os
import sys
from pathlib import Path

# --- Windows: подсовываем ctranslate2 пути к DLL от nvidia-cublas/nvidia-cudnn из .venv ---
# Python на Windows не ищет CUDA-библиотеки внутри site-packages\nvidia\..., поэтому без этого
# ctranslate2 (движок faster-whisper) молча падает обратно на CPU (0% GPU, ~7 ГБ ОЗУ).
# Обязательно ДО импорта faster_whisper/ctranslate2.
_venv_nvidia = Path(sys.prefix) / "Lib" / "site-packages" / "nvidia"
if _venv_nvidia.exists():
    for _bin_dir in _venv_nvidia.glob("*/bin"):
        os.add_dll_directory(str(_bin_dir))
        os.environ["PATH"] = str(_bin_dir) + os.pathsep + os.environ.get("PATH", "")

import json
import subprocess
from faster_whisper import WhisperModel, BatchedInferencePipeline

# Впиши сюда ID нужных записей стримов (цифры из ссылки twitch.tv/videos/XXXXXXX)
VOD_IDS = [
    "2972354333",
    "2972181194",
    "2971454203",
    "2970434673",
    "2968232955",
    "2966857541",
    "2965911382",
    "2964875478",
    "2963573889",
    "2962083919"
]

OUT_DIR = Path("dataset")
OUT_DIR.mkdir(exist_ok=True)

# Пути к утилитам (если лежат в dataset/ или в PATH)
YT_DLP = str(OUT_DIR / "yt-dlp.exe") if (OUT_DIR / "yt-dlp.exe").exists() else "yt-dlp"
TWITCH_DL = str(OUT_DIR / "TwitchDownloaderCLI.exe") if (OUT_DIR / "TwitchDownloaderCLI.exe").exists() else "TwitchDownloaderCLI"

# Системные боты, чьи сообщения вырезаем из чата сразу при скачивании
IGNORE_USERS = {"kreo_bot", "nightbot", "streamelements", "moobot", "fossabot", "wizebot"}

# Стоп-лист галлюцинаций Whisper на границах тишины/мьютов
BAD_WHISPER = (
    "субтитры",
    "dimatorzok",
    "продолжение следует",
    "подписывайтесь на канал",
    "благодарю за просмотр",
)

def format_vtt_time(seconds: float) -> str:
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"

def strip_bots(chat_file: Path) -> None:
    """Вырезает из скачанного JSON сообщения системных ботов (kreo_bot и др.)."""
    with open(chat_file, "r", encoding="utf-8") as f:
        chat_data = json.load(f)

    before = len(chat_data.get("comments", []))
    chat_data["comments"] = [
        c for c in chat_data.get("comments", [])
        if (c.get("commenter") or {}).get("name", "").lower() not in IGNORE_USERS
        and (c.get("commenter") or {}).get("display_name", "").lower() not in IGNORE_USERS
    ]

    with open(chat_file, "w", encoding="utf-8") as f:
        json.dump(chat_data, f, ensure_ascii=False)
    print(f"Чат очищен от ботов: удалено {before - len(chat_data['comments'])} сообщений")

print("Загружаю Faster-Whisper на RTX 2060...")
# large-v3-turbo отлично распознаёт русский сленг и укладывается в 6 ГБ VRAM в int8_float16
model = WhisperModel("large-v3-turbo", device="cuda", compute_type="int8_float16")
# Батчевый пайплайн — грузит GPU на 90–100% вместо 20%, ускоряет 5-часовой VOD до ~1.5–2 мин
batched_model = BatchedInferencePipeline(model=model)

for idx, vod_id in enumerate(VOD_IDS, start=1):
    chat_file = OUT_DIR / f"vod{idx}.json"
    audio_file = OUT_DIR / f"vod{idx}.m4a"
    vtt_file = OUT_DIR / f"vod{idx}.vtt"
    url = f"https://twitch.tv/videos/{vod_id}"

    print(f"\n=== [{idx}/{len(VOD_IDS)}] Обработка VOD {vod_id} ===")

    # 1. Скачиваем чат (с поддержкой BTTV/FFZ/7TV смайлов)
    if not chat_file.exists():
        print("Скачиваю чат...")
        subprocess.run([TWITCH_DL, "chatdownload", "--id", vod_id, "-o", str(chat_file)], check=True)
        strip_bots(chat_file)

    # 2. Скачиваем только аудиодорожку
    if not vtt_file.exists():
        if not audio_file.exists():
            print("Скачиваю аудиодорожку...")
            subprocess.run([YT_DLP, "-f", "audio_only/bestaudio", "-o", str(audio_file), url], check=True)

        # 3. Распознаём речь с VAD-фильтром (пропускаем тишину и музыку)
        print("Распознаю речь стримера (Whisper, batched на GPU)...")
        segments, _ = batched_model.transcribe(
            str(audio_file),
            batch_size=8,                      # Идеально под 6 ГБ VRAM на RTX 2060
            language="ru",
            vad_filter=True,
            vad_parameters=dict(min_silence_duration_ms=700),
            condition_on_previous_text=False,  # Не даёт модели зацикливаться после длинной тишины (мьюта)
            no_speech_threshold=0.65           # Строже отсеивает куски без речи
        )

        with open(vtt_file, "w", encoding="utf-8") as f:
            f.write("WEBVTT\n\n")
            f.flush()
            for seg in segments:
                text = seg.text.strip()
                if text and not any(bad in text.lower() for bad in BAD_WHISPER):
                    start = format_vtt_time(seg.start)
                    end = format_vtt_time(seg.end)
                    f.write(f"{start} --> {end}\n{text}\n\n")
                    f.flush()                                  # Не терять уже распознанное при Ctrl+C
                    print(f"[{start}] {text}", flush=True)     # Живой вывод прогресса в консоль

        # Удаляем временный аудиофайл после распознавания
        audio_file.unlink(missing_ok=True)
        print(f"Готово: {chat_file.name} + {vtt_file.name}")

print("\nВсе стримы обработаны! Теперь можно запускать tools/prepare_data.py.")