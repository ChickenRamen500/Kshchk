#!/usr/bin/env python3
"""Кшчк — глупая кошка в чате Твича.

Читает чат, слушает стрим через Telegram TinyASR и пукает в чат своей глупостью.
Мозг — дообученная ruGPT3 в GGUF, работает через llama.cpp (llama-server).

Запуск:
  python3 kshchk.py                   — бот в чате (нужен config.txt)
  python3 kshchk.py --test           — болталка в терминале, без Твича
  python3 kshchk.py --test-asr ф.wav  — проверить распознавание файла
  python3 kshchk.py --check          — проверить настройки и файлы
"""
import argparse
import asyncio
import random
import sys
import time
from collections import deque

import banwords
import filters
from asr import Listener, recognize_file
from config import check, load, path
from irc import IRC
from llm import Llama
from triggers import TriggerBook

MAX_LEN = 400  # максимальная длина реплики в чат


class Brain:
    """Мозг: решает когда ответить, генерирует и чистит ответ."""

    def __init__(self, cfg, llama):
        self.cfg = cfg
        self.llama = llama
        self.triggers = TriggerBook()
        self.answers = deque(maxlen=60)  # недавние реплики Кшчк
        self.last_reply = 0.0

    def cooldown_ok(self):
        return time.monotonic() - self.last_reply >= self.cfg["REPLY_COOLDOWN"]

    async def say(self, text, poster, source):
        text = " ".join(text.split())[:MAX_LEN]
        self.answers.append(text)
        self.last_reply = time.monotonic()
        if poster:
            poster.send(text)
        print(f"Кшчк ({source}): {text}")

    async def respond(self, text, poster, source):
        """Ответить на реплику: заготовкой или сгенерированным."""
        text = text.strip()
        if not text:
            return
        canned = self.triggers.match(text)
        if canned:
            await self.say(canned, poster, source)
            return
        for _ in range(self.cfg["ATTEMPTS"]):
            try:
                answer = await asyncio.to_thread(self.llama.generate, text)
            except Exception as e:
                print("llama-server ошибка:", e)
                return
            answer = answer.strip().split("\n")[0].strip()
            if not answer or not filters.readable(answer):
                continue
            if any(filters.repeated(answer, a) for a in self.answers):
                continue
            if banwords.banworded(answer) or banwords.has_link(answer):
                continue
            await self.say(answer, poster, source)
            return
        await self.say(filters.fallback(self.answers), poster, source)


class App:
    def __init__(self, cfg):
        self.cfg = cfg
        self.brain = None
        self.irc = None
        self.speech = deque(maxlen=20)  # последние фразы стримера
        self.new_speech = 0
        self.names = [n.strip().lower() for n in cfg["BOT_NAMES"].split(",") if n.strip()]
        if cfg["BOT_NICK"]:
            self.names.append(cfg["BOT_NICK"].lower())

    def mentioned(self, text):
        t = text.casefold()
        return any(n in t for n in self.names if n)

    async def on_chat(self, nick, text):
        print(f"{nick}: {text}")
        if nick.lower() == self.cfg.get("BOT_NICK", "").lower():
            return
        if self.mentioned(text) and "/reset" in text.casefold():
            self.brain.answers.clear()
            await self.brain.say("забыла", self.irc, "чат")
            return
        if self.brain.cooldown_ok() and (
            self.mentioned(text) or random.random() < self.cfg["REPLY_CHANCE"]
        ):
            await self.brain.respond(text, self.irc, "чат")

    async def on_sentence(self, text):
        self.speech.append(text)
        self.new_speech += 1
        print("Стример:", text)

    async def speech_timer(self):
        """Раз в SPEECH_EVERY секунд реагирует на услышанное со стрима."""
        while True:
            await asyncio.sleep(self.cfg["SPEECH_EVERY"])
            if self.new_speech and self.speech and self.brain.cooldown_ok():
                self.new_speech = 0
                await self.brain.respond(self.speech[-1], self.irc, "услышала")

    async def run(self):
        self.irc = IRC(self.cfg, self.on_chat)
        tasks = [asyncio.create_task(self.irc.run())]
        if self.cfg["STREAM_URL"]:
            listener = Listener(self.cfg)
            tasks.append(asyncio.create_task(listener.run(self.on_sentence)))
            tasks.append(asyncio.create_task(self.speech_timer()))
        print("Кшчк проснулась.")
        await asyncio.gather(*tasks)

    async def test_chat(self):
        print("Кшчк в терминале. Пиши сообщения (/reset — очистить память, Ctrl+C — выход).")
        loop = asyncio.get_event_loop()
        while True:
            line = await loop.run_in_executor(None, input)
            if "/reset" in line.casefold():
                self.brain.answers.clear()
                await self.brain.say("забыла", None, "терминал")
                continue
            await self.brain.respond(line, None, "терминал")


def main():
    ap = argparse.ArgumentParser(description="Кшчк — кошка в чате Твича")
    ap.add_argument("--test", action="store_true", help="болталка в терминале, без Твича")
    ap.add_argument("--test-asr", metavar="FILE", help="распознать wav-файл через TinyASR")
    ap.add_argument("--check", action="store_true", help="проверить настройки и файлы")
    ap.add_argument("--print", metavar="KEY", help="выдать значение ключа из config.txt (для скриптов)")
    args = ap.parse_args()

    cfg = load()
    if args.print:
        print(cfg.get(args.print, ""), end="")
        return
    if args.check:
        errors = check(cfg)
        print("\n".join(errors) if errors else "Всё на месте. Запускай без --check.")
        sys.exit(1 if errors else 0)
    if args.test_asr:
        asyncio.run(recognize_file(cfg, args.test_asr))
        return

    llama = Llama(cfg)
    llama.ensure_running()
    app = App(cfg)
    app.brain = Brain(cfg, llama)
    if args.test:
        asyncio.run(app.test_chat())
        return
    errors = check(cfg)
    if errors:
        print("\n".join(errors))
        sys.exit(1)
    asyncio.run(app.run())


if __name__ == "__main__":
    main()
