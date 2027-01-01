"""Минимальный Twitch IRC: читать чат, слать сообщения, держать соединение."""
import asyncio
import re
import ssl

HOST, PORT = "irc.chat.twitch.tv", 6697
SEND_INTERVAL = 1.6  # Твич: ~20 сообщений за 30 секунд


class IRC:
    def __init__(self, cfg, on_message):
        self.cfg = cfg
        self.channel = cfg["TWITCH_CHANNEL"].lstrip("#").lower()
        self.oauth = cfg["TWITCH_OAUTH"]
        self.nick = cfg["BOT_NICK"].lower()
        self.on_message = on_message
        self.reader = None
        self.writer = None
        self.queue = asyncio.Queue()
        self.sender_task = None

    async def run(self):
        while True:
            try:
                await self._connect()
                await self._read_loop()
            except SystemExit:
                raise
            except (OSError, asyncio.IncompleteReadError, ConnectionError) as e:
                print("IRC обрыв:", e)
            await asyncio.sleep(5)

    async def _connect(self):
        if self.sender_task:
            self.sender_task.cancel()
        self.reader, self.writer = await asyncio.open_connection(
            HOST, PORT, ssl=ssl.create_default_context()
        )
        self.writer.write(
            f"CAP REQ :twitch.tv/membership twitch.tv/commands\r\n"
            f"PASS {self.oauth}\r\nNICK {self.nick}\r\n".encode("utf-8")
            )
        await self.writer.drain()
        self.writer.write(f"JOIN #{self.channel}\r\n".encode("utf-8"))
        await self.writer.drain()
        self.sender_task = asyncio.create_task(self._sender())
        print(f"Кшчк в чате #{self.channel}")

    async def _read_loop(self):
        while True:
            raw = await self.reader.readline()
            if not raw:
                raise ConnectionResetError("соединение закрыто")
            line = raw.decode("utf-8", "replace").rstrip("\r\n")
            if not line:
                continue
            if line.startswith("PING"):
                self.writer.write(b"PONG :tmi.twitch.tv\r\n")
                await self.writer.drain()
                continue
            if "NOTICE" in line and "Login authentication failed" in line:
                raise SystemExit("Токен не принят. Проверь TWITCH_OAUTH (oauth:...) и BOT_NICK в config.txt.")
            m = re.match(r":([^!\s]+)!\S+ PRIVMSG #\w+ :(.*)$", line)
            if m:
                nick, text = m.group(1), m.group(2)
                if nick.lower() != self.nick:
                    asyncio.create_task(self.on_message(nick, text))

    async def _sender(self):
        while True:
            text = await self.queue.get()
            if self.writer is None:
                continue
            self.writer.write(f"PRIVMSG #{self.channel} :{text}\r\n".encode("utf-8"))
            await self.writer.drain()
            await asyncio.sleep(SEND_INTERVAL)

    def send(self, text):
        text = " ".join(text.split())[:480]
        #if text:
        #    self.queue.put_nowait(text)
