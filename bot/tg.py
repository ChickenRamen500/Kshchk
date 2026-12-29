"""Телеграм-кошка: клиент Bot API на чистом stdlib (long polling).

- работает в группах и в ЛС;
- помнит @юзернеймы всех, кто писал в чате, и админов чата
  (data/tg_users.txt — можно монтировать в контейнер);
- перед отправкой выкидывает @упоминания людей, которых в этом чате нет:
  модель училась на другом чате и может тегать чужих, а Телеграм
  пингует любого существующего @юзера, поэтому незнакомцев вырезаем.
"""
import asyncio
import json
import re
import urllib.error
import urllib.request
from collections import namedtuple

from config import path

API = "https://api.telegram.org/bot{token}/{method}"
POLL = 25  # сколько секунд держит long poll
MAX_LEN = 3900  # лимит Телеграма 4096 — с запасом

# @юзернейм в тексте (не в середине слова и не часть email)
MENTION = re.compile(r"(?<![\w@])@([A-Za-z0-9_]{3,32})\b")

Msg = namedtuple("Msg", "chat_id chat_type username text reply_to_bot message_id")


def strip_unknown_mentions(text, known, own):
    """Убирает @юзернеймы, которых нет в чате. known — set без «@», own — ник кошки."""
    def keep(m):
        name = m.group(1).lower()
        return m.group(0) if name in known or name == own else ""
    cleaned = MENTION.sub(keep, text)
    return " ".join(cleaned.split()) or "мяу"


class TgError(Exception):
    pass


class TgPoster:
    """Адаптер для Brain: у Твича очередь, у Телеграма — конкретный чат."""

    def __init__(self, tg, chat_id, reply_to=None):
        self.tg = tg
        self.chat_id = chat_id
        self.reply_to = reply_to

    def send(self, text):
        asyncio.get_running_loop().create_task(self.tg.send(self.chat_id, text, self.reply_to))


class Telegram:
    def __init__(self, cfg, on_message):
        self.cfg = cfg
        self.token = cfg["TG_TOKEN"]
        self.on_message = on_message  # async (Msg)
        self.username = ""  # @ник кошки, узнаётся из getMe
        self.known = set()  # @юзернеймы без «@», кого можно тегать
        self.admins_asked = set()
        self.chats = self._parse_chats(cfg["TG_CHATS"])
        self.users_file = path(cfg, "TG_USERS_FILE")
        self._load_seeds()

    @staticmethod
    def _parse_chats(raw):
        if not raw:
            return None  # пусто = все чаты, куда добавили кошку
        ids = set()
        for part in raw.split(","):
            part = part.strip()
            if not part:
                continue
            if not re.fullmatch(r"-?\d+", part):
                raise SystemExit("TG_CHATS: числовые ID чатов через запятую (ID группы отрицательный).")
            ids.add(int(part))
        return ids or None

    def _load_seeds(self):
        try:
            self.users_file.parent.mkdir(parents=True, exist_ok=True)
            if not self.users_file.exists():
                self.users_file.write_text(
                    "# @юзернеймы, которых кошке можно тегать (по одному на строку).\n"
                    "# Кошка сама дописывает сюда всех, кто пишет в её чатах.\n",
                    encoding="utf-8")
            for line in self.users_file.read_text(encoding="utf-8").splitlines():
                line = line.strip().lstrip("@").lower()
                if line and not line.startswith("#"):
                    self.known.add(line)
        except OSError as e:
            print("Не смог открыть", self.users_file, "—", e)

    def _remember(self, username):
        if not username or username in self.known:
            return
        self.known.add(username)
        try:  # дописываем в конец: файл спокойно монтируется в контейнер
            with self.users_file.open("a", encoding="utf-8") as f:
                f.write(f"@{username}\n")
        except OSError:
            pass

    # — Bot API —

    def _api(self, method, params):
        url = API.format(token=self.token, method=method)
        req = urllib.request.Request(
            url, data=json.dumps(params).encode(),
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=POLL + 15) as r:
                return json.loads(r.read().decode())["result"]
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:200]
            if e.code == 401:
                raise SystemExit("Токен Телеграма не принят. Проверь TG_TOKEN в config.txt (от @BotFather).")
            if e.code == 409:
                raise SystemExit("Токен уже занят: запущена вторая копия Кшчк или стоит вебхук. Одна копия на токен.")
            raise TgError(f"HTTP {e.code}: {body}")
        except (urllib.error.URLError, OSError) as e:
            raise TgError(str(e))

    async def run(self):
        me = await asyncio.to_thread(self._api, "getMe", {})
        self.username = (me.get("username") or "").lower()
        if not self.username:
            raise SystemExit("getMe не вернул username бота — странный токен.")
        print(f"Кшчк в Телеграме: @{self.username}")
        offset = 0
        while True:
            try:
                updates = await asyncio.to_thread(self._api, "getUpdates", {
                    "offset": offset, "timeout": POLL, "allowed_updates": ["message"]})
            except TgError as e:
                print("Телеграм обрыв:", e)
                await asyncio.sleep(5)
                continue
            for u in updates:
                offset = u["update_id"] + 1
                msg = u.get("message")
                if msg:
                    await self._handle(msg)

    async def _handle(self, msg):
        chat = msg.get("chat") or {}
        chat_id, chat_type = chat.get("id"), chat.get("type", "")
        if self.chats is not None and chat_id not in self.chats:
            return
        user = msg.get("from") or {}
        if user.get("is_bot"):  # чужие боты нам не интересны
            return
        text = (msg.get("text") or "").strip()
        if not text:
            return
        username = (user.get("username") or "").lower() or None
        self._remember(username)
        if chat_type in ("group", "supergroup"):
            await self._remember_admins(chat_id)
        reply = msg.get("reply_to_message") or {}
        reply_bot = ((reply.get("from") or {}).get("username") or "").lower() == self.username
        await self.on_message(
            Msg(chat_id, chat_type, username, text, reply_bot, msg.get("message_id")))

    async def _remember_admins(self, chat_id):
        if chat_id in self.admins_asked:
            return
        self.admins_asked.add(chat_id)
        try:
            admins = await asyncio.to_thread(self._api, "getChatAdministrators", {"chat_id": chat_id})
            for member in admins:
                name = ((member.get("user") or {}).get("username") or "").lower()
                if name:
                    self._remember(name)
        except (TgError, SystemExit):
            pass

    async def send(self, chat_id, text, reply_to=None):
        text = strip_unknown_mentions(text, self.known, self.username)[:MAX_LEN]
        if not text:
            return
        params = {"chat_id": chat_id, "text": text}
        if reply_to:
            params["reply_to_message_id"] = reply_to
        try:
            await asyncio.to_thread(self._api, "sendMessage", params)
        except TgError as e:
            print("Телеграм не отправил:", e)
