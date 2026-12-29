"""Прослушка стрима: streamlink → ffmpeg → tinyasr-cli; предложения в очередь."""
import asyncio
import os
import shlex
from pathlib import Path

from config import ROOT, path

RESTART_DELAY = 60  # стрим может быть офлайн — пробуем снова через минуту


def binary(cfg):
    guesses = [cfg["ASR_BIN"]] if cfg["ASR_BIN"] else []
    guesses += [
        "/app/bin/tinyasr-cli",
        str(ROOT / "listener" / "target" / "release" / "tinyasr-cli"),
    ]
    for g in guesses:
        if g and os.path.isfile(g):
            return g
    raise SystemExit(
        "Не нашёл tinyasr-cli. Собери прослушку (cd listener && cargo build --release) "
        "или укажи ASR_BIN в config.txt."
    )


class Listener:
    def __init__(self, cfg):
        self.cfg = cfg
        self.bin = binary(cfg)

    def command(self):
        url = self.cfg["STREAM_URL"]
        asr = shlex.quote(self.bin)
        model = shlex.quote(str(path(self.cfg, "ASR_MODEL")))
        vad = shlex.quote(str(path(self.cfg, "ASR_VAD")))
        lang = shlex.quote(self.cfg["ASR_LANG"])
        threads = self.cfg["ASR_THREADS"]
        return " | ".join([
            f"streamlink --twitch-disable-ads --stdout {shlex.quote(url)} audio_only",
            "ffmpeg -hide_banner -loglevel error -i pipe:0 -ar 16000 -ac 1 -f f32le pipe:1",
            f"{asr} --stream --asr {model} --vad {vad} --lang {lang} --threads {threads}",
        ])

    async def run(self, on_sentence):
        """Вечный цикл: перезапуск, если стрим кончился или упал."""
        while True:
            try:
                proc = await asyncio.create_subprocess_shell(
                    self.command(),
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                print("Слушаю стрим:", self.cfg["STREAM_URL"])
                while True:
                    line = await proc.stdout.readline()
                    if not line:
                        break
                    text = line.decode("utf-8", "replace").strip()
                    if text:
                        await on_sentence(text)
                code = await proc.wait()
                print(f"Прослушка остановилась (код {code}). Переподключение через {RESTART_DELAY}с.")
            except OSError as e:
                print("Прослушка сломалась:", e)
            await asyncio.sleep(RESTART_DELAY)


async def recognize_file(cfg, file):
    """Разовое распознавание файла (--test-asr): печатает предложения."""
    asr = binary(cfg)
    proc = await asyncio.create_subprocess_exec(
        asr,
        "--asr", str(path(cfg, "ASR_MODEL")),
        "--vad", str(path(cfg, "ASR_VAD")),
        "--lang", cfg["ASR_LANG"],
        "--threads", str(cfg["ASR_THREADS"]),
        str(file),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    out, err = await proc.communicate()
    for line in out.decode("utf-8", "replace").splitlines():
        if line.strip():
            print("Стример:", line.strip())
    if proc.returncode not in (0, None):
        print(err.decode("utf-8", "replace")[:500])
