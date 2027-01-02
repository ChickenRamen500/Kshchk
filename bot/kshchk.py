#!/usr/bin/env python3
"""Кшчк — глупая кошка: чат Твича и/или Телеграма, уши TinyASR, мозг в llama.cpp.

Запуск:
  python3 bot/kshchk.py                — что заполнено в config.txt, то и работает
  python3 bot/kshchk.py --test         — болталка в терминале, без Твича и ТГ
  python3 bot/kshchk.py --test-asr ф.wav  — проверить распознавание файла
  python3 bot/kshchk.py --check        — проверить настройки и файлы
  python3 bot/kshchk.py --print КЛЮЧ   — значение из config.txt (для скриптов)
"""
import argparse
import asyncio
import random
import re
import sys
import time
from collections import deque

import banwords
import filters
from asr import Listener, recognize_file
from config import check, load
from irc import IRC
from llm import Llama
from tg import Telegram, TgPoster
from triggers import TriggerBook

MAX_LEN = 400  # максимальная длина реплики в чат


class Brain:
    """Мозг: генерирует и чистит ответ. Платформо-независимый — Твич и Телеграм."""

    # Разогрев: 2 фирменные реплики Кшчк. llm.generate оборачивает переданный
    # текст в «Чат: {text}\nКшчк:», поэтому WARM_UP заканчивается на «Чат: » —
    # получается цепочка «Чат: …\nКшчк: …\nЧат: <вопрос>\nКшчк:».
    WARM_UP = (
        "Чат: кто ты и че ты тут делаешь?\n"
        "Кшчк: я тупая кошка после лоботомии, пускаю слюни с чата Kreocore, чуть шарю за геншин и кручусь на старом калькуляторе.\n"
        "Чат: а кто стример?\n"
        "Кшчк: зелёная ящерица, у меня лапки и две извилины, не душни.\n"
        "Чат: "
    )

    def __init__(self, cfg, llama):
        self.cfg = cfg
        self.llama = llama
        self.triggers = TriggerBook()
        self.answers = deque(maxlen=60)   # недавние реплики Кшчк
        self.last_reply = {}              # ведро (чат) → время последней реплики

    @staticmethod
    def _trim(answer: str) -> str:
        """Обрезать ответ: конец последнего предложения или последнее слово."""
        answer = answer.split("\n")[0].split("Чат:")[0].strip()
        matches = list(re.finditer(r'[.!?](?=\s|$)', answer))
        if matches and matches[-1].end() >= 4:
            return answer[:matches[-1].end()].strip()
        if len(answer) > 15:
            return re.sub(r'[,\s]+[^\s,]*$', '', answer).strip()
        return answer

    def cooldown_ok(self, bucket="общий"):
        return time.monotonic() - self.last_reply.get(bucket, 0) >= self.cfg["REPLY_COOLDOWN"]

    async def say(self, text, poster, source, bucket="общий", reply_to=None):
        text = " ".join(text.split())[:MAX_LEN]
        self.answers.append(text)
        self.last_reply[bucket] = time.monotonic()
        if poster:
            if reply_to:
                poster.send(text, reply_to=reply_to)
            else:
                poster.send(text)
        print(f"Кшчк ({source}): {text}")

    async def respond(self, text, poster, source, bucket="общий", reply_to=None):
        """Ответить: заготовкой или сгенерированным."""
        text = text.strip()
        if not text:
            return
        canned = self.triggers.match(text)
        if canned:
            await self.say(canned, poster, source, bucket, reply_to=reply_to)
            return
        # Разогрев: llm.generate обернёт «Чат: {prompt}\nКшчк:», поэтому
        # WARM_UP (с «Чат: » на конце) + текст даёт цепочку из двух примеров
        # + вопрос пользователя. Держит стиль и сбивает базовые ответы Qwen.
        prompt = self.WARM_UP + text
        for _ in range(self.cfg["ATTEMPTS"]):
            try:
                answer = await asyncio.to_thread(self.llama.generate, prompt)
            except Exception as e:
                print("llama-server ошибка:", e)
                return
            answer = self._trim(answer)
            if not answer or not filters.readable(answer):
                continue
            if any(filters.repeated(answer, a) for a in self.answers):
                continue
            if banwords.banworded(answer) or banwords.has_link(answer):
                continue
            await self.say(answer, poster, source, bucket, reply_to=reply_to)
            return
        await self.say(filters.fallback(self.answers), poster, source, bucket, reply_to=reply_to)


class App:
    def __init__(self, cfg):
        self.cfg = cfg
        self.brain = None
        self.irc = None
        self.tg = None
        self.speech = deque(maxlen=20)  # последние фразы стримера
        self.new_speech = 0
        self.names = [n.strip().lower() for n in cfg["BOT_NAMES"].split(",") if n.strip()]
        if cfg["BOT_NICK"]:
            self.names.append(cfg["BOT_NICK"].lower())

    def mentioned(self, text):
        t = text.casefold()
        return any(n in t for n in self.names if n)

    # ---------- Твич ----------

    async def on_chat(self, nick, text, msg_id=None):
        print(f"{nick}: {text}")
        if nick.lower() == self.cfg["BOT_NICK"].lower():
            return
        if self.mentioned(text) and "/reset" in text.casefold():
            self.brain.answers.clear()
            await self.brain.say("забыла", self.irc, "твич", reply_to=msg_id)
            return
        if self.brain.cooldown_ok("твич") and (
            self.mentioned(text) or random.random() < self.cfg["REPLY_CHANCE"]
        ):
            await self.brain.respond(text, self.irc, "твич", "твич", reply_to=msg_id)

    async def on_sentence(self, text):
        self.speech.append(text.strip())
        self.new_speech += 1
        print("Стример:", text)

    async def speech_timer(self):
        """Раз в SPEECH_EVERY секунд реагирует на 2–3 последние фразы стримера."""
        while True:
            await asyncio.sleep(self.cfg["SPEECH_EVERY"])
            if self.new_speech and self.speech and self.brain.cooldown_ok("твич"):
                take = min(self.new_speech, 3)  # берём до 3 последних новых реплик
                context = ". ".join(list(self.speech)[-take:])
                self.new_speech = 0
                await self.brain.respond(context, self.irc, "услышала", "твич")

    # ---------- Телеграм ----------

    async def on_tg(self, m):
        who = f"@{m.username}" if m.username else "аноним"
        print(f"ТГ: {who}: {m.text}")
        poster = TgPoster(self.tg, m.chat_id, m.message_id)
        bucket = f"тг:{m.chat_id}"
        private = m.chat_type == "private"
        if m.text.startswith("/reset"):
            if private or self.mentioned(m.text) or m.reply_to_bot:
                self.brain.answers.clear()
                await self.brain.say("забыла", poster, "тг", bucket)
            return
        tagged = bool(self.tg.username) and f"@{self.tg.username}" in m.text.lower()
        triggered = private or m.reply_to_bot or self.mentioned(m.text) or tagged
        if not triggered and random.random() >= self.cfg["REPLY_CHANCE"]:
            return
        if self.brain.cooldown_ok(bucket):
            await self.brain.respond(m.text, poster, "тг", bucket)

    # ---------- запуск ----------

    async def run(self):
        tasks = []
        twitch = self.cfg["TWITCH_CHANNEL"] and self.cfg["TWITCH_OAUTH"] and self.cfg["BOT_NICK"]
        if twitch:
            self.irc = IRC(self.cfg, self.on_chat)
            tasks.append(asyncio.create_task(self.irc.run()))
            if self.cfg["STREAM_URL"]:
                tasks.append(asyncio.create_task(Listener(self.cfg).run(self.on_sentence)))
                tasks.append(asyncio.create_task(self.speech_timer()))
        if self.cfg["TG_TOKEN"]:
            self.tg = Telegram(self.cfg, self.on_tg)
            tasks.append(asyncio.create_task(self.tg.run()))
        if not tasks:
            raise SystemExit("Нечего запускать: заполни TWITCH_* или TG_TOKEN в config.txt.")
        print("Кшчк проснулась.")
        await asyncio.gather(*tasks)

    async def test_chat(self):
        print("Кшчк в терминале. Пиши сообщения (/reset — очистить память, Ctrl+C — выход).")
        loop = asyncio.get_event_loop()
        while True:
            line = await loop.run_in_executor(None, input, "Ты: ")
            if "/reset" in line.casefold():
                self.brain.answers.clear()
                await self.brain.say("забыла", None, "терминал")
                continue
            await self.brain.respond(line, None, "терминал")


def main():
    ap = argparse.ArgumentParser(description="Кшчк — кошка в Твиче и Телеграме")
    ap.add_argument("--test", action="store_true", help="болталка в терминале, без Твича и ТГ")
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
        print("\n".join(errors) if errors else "Всё на месте. Запускай без --check. (Подробнее: python tools/preflight.py)")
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