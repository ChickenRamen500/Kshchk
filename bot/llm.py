"""Клиент llama-server: генерация ответа Кшчк через /completion."""
import json
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

from config import ROOT, path

WAIT_READY = 300  # секунд: на слабом железе модель грузится небыстро


class Llama:
    def __init__(self, cfg):
        self.cfg = cfg
        self.url = f"http://{cfg['LLAMA_HOST']}:{cfg['LLAMA_PORT']}"
        self.proc = None

    # — авто-запуск (для запуска без Docker, например --test на ПК) —

    def _binaries(self):
        guesses = [self.cfg["LLAMA_BIN"]] if self.cfg["LLAMA_BIN"] else []
        guesses += [
            "/app/bin/llama-server",
            str(ROOT / "llama.cpp" / "build" / "bin" / "llama-server"),
        ]
        return [g for g in guesses if g and Path(g).is_file()]

    def healthy(self):
        try:
            with urllib.request.urlopen(self.url + "/health", timeout=5) as r:
                return r.status == 200
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def ensure_running(self):
        if self.healthy():
            return
        candidates = self._binaries()
        if not candidates:
            raise SystemExit(
                "llama-server не отвечает на " + self.url + ", и бинарник не найден.\n"
                "Запусти llama-server сам (README, раздел «Проверка без Твича») или укажи LLAMA_BIN в config.txt."
            )
        model = path(self.cfg, "MODEL")
        cmd = [
            candidates[0], "-m", str(model),
            "--host", self.cfg["LLAMA_HOST"], "--port", str(self.cfg["LLAMA_PORT"]),
            "-t", str(self.cfg["LLAMA_THREADS"]), "-c", "1024", "--no-webui",
        ]
        print("Запускаю llama-server:", " ".join(cmd))
        self.proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        deadline = time.time() + WAIT_READY
        while time.time() < deadline:
            if self.healthy():
                return
            if self.proc.poll() is not None:
                raise SystemExit("llama-server упал при старте. Проверь файл модели " + str(model))
            time.sleep(1)
        raise SystemExit(f"llama-server не поднялся за {WAIT_READY}с.")

    def stop(self):
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    # — генерация —

    def generate(self, question, temperature=None):
        """Один вопрос — один ответ. Формат как при дообучении: Чат: ...\nКшчк: ..."""
        prompt = f"{self.cfg['HUMAN_TAG']}: {question}\n{self.cfg['BOT_TAG']}:"
        body = {
            "prompt": prompt,
            "n_predict": self.cfg["MAX_TOKENS"],
            "temperature": temperature if temperature is not None else self.cfg["TEMPERATURE"],
            "top_k": self.cfg["TOP_K"],
            "top_p": self.cfg["TOP_P"],
            "repeat_penalty": self.cfg["REPEAT_PENALTY"],
            "stop": ["</s>", "\n"],
        }
        req = urllib.request.Request(
            self.url + "/completion",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=180) as r:
            answer = json.loads(r.read().decode())["content"]
        return answer.strip()
