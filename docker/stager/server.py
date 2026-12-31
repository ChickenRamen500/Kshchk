#!/usr/bin/env python3
"""Веб-переключатель Кшчк: две кнопки — ГПТ или Квен.

Живёт на :9999. При старте останавливает контейнеры кошек (entrypoint),
после выбора кнопкой — запускает нужный и гасит сам себя. Снова появляется,
когда его запустят вручную в Portainer — и снова гасит всех кошек.
"""
import os
import subprocess
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse

PORT = int(os.getenv("STAGER_PORT", "9999"))
GPT = os.getenv("KSHCHK_GPT_CONTAINER", "kshchk-gpt")
QWEN = os.getenv("KSHCHK_QWEN_CONTAINER", "kshchk-qwen")
SELF = os.getenv("STAGER_CONTAINER", "kshchk-web")

PAGE = """<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Кшчк выбирает мозг</title>
<style>
  body {{ font-family: system-ui, sans-serif; background: #16181d; color: #eee;
         display: flex; min-height: 100vh; align-items: center; justify-content: center;
         flex-direction: column; gap: 18px; }}
  h1 {{ font-size: 22px; margin: 0; }}
  p {{ color: #9aa; margin: 0; }}
  .row {{ display: flex; gap: 16px; flex-wrap: wrap; justify-content: center; }}
  a.btn {{ display: block; min-width: 220px; padding: 18px 22px; border-radius: 14px;
          text-decoration: none; text-align: center; font-size: 18px; font-weight: 600; }}
  .gpt {{ background: #2d5b27; color: #eaffea; }}
  .qwen {{ background: #5b2d7a; color: #f7eaff; }}
  a.btn small {{ display: block; font-size: 12px; font-weight: 400; opacity: .8; margin-top: 6px; }}
  .foot {{ color: #667; font-size: 12px; }}
</style></head>
<body>
  <h1>Кшчк спит. Каким мозгом разбудить?</h1>
  <div class="row">
    <a class="btn gpt" href="/start/gpt">ГПТ (ruGPT3)
      <small>проверенная, ~370 МБ</small></a>
    <a class="btn qwen" href="/start/qwen">Квен (Qwen2.5-1.5B)
      <small>поумнее, ~1.1 ГБ</small></a>
  </div>
  <div class="foot">запущенный сейчас контейнер кшчки остановится, этот веб погаснет</div>
</body></html>"""

STARTING = """<!doctype html><html lang="ru"><head><meta charset="utf-8">
<meta http-equiv="refresh" content="4;url=/"></head>
<body style="font-family:system-ui;background:#16181d;color:#eee;display:flex;
min-height:100vh;align-items:center;justify-content:center">
<div><h2>{msg}</h2><p style="color:#9aa">страница скоро закроется сама — веб погаснет</p></div></body></html>"""


class DockerResult:
    def __init__(self, returncode, err=""):
        self.returncode = returncode
        self.stderr = err.encode() if isinstance(err, str) else err


def docker(*args, wait=True):
    """docker CLI через смонтированный сокет; wait=False — не ждать завершения.
    Ошибки (нет CLI/сокета) не роняют сервер — показываются на странице."""
    cmd = ["docker", *args]
    try:
        if wait:
            return subprocess.run(cmd, capture_output=True, timeout=120)
        subprocess.Popen(cmd, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError) as e:
        print(f"[стейджер] docker {' '.join(args)}: {e}")
        if wait:
            return DockerResult(1, str(e))
    return DockerResult(0)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass  # тише в логах

    def _page(self, body, code=200):
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body.encode())))
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._page(PAGE)
            return
        if path == "/start/gpt" or path == "/start/qwen":
            container = GPT if path == "/start/gpt" else QWEN
            name = "ГПТ" if path == "/start/gpt" else "Квен"
            res = docker("start", container)
            ok = res.returncode == 0
            print(f"[стейджер] запуск {container}: {'ок' if ok else res.stderr.decode()[:200]}")
            if ok:
                # стопаем и вторую кошку (если крутится), и себя — после отдачи страницы
                other = QWEN if container == GPT else GPT
                docker("stop", other, wait=False)
                docker("stop", SELF, wait=False)
            self._page(STARTING.format(
                msg=f"Запускаю {name} ({container})…" if ok
                else f"Не вышло запустить {name}: {res.stderr.decode()[:120]}"))
            return
        self._page("не туда", 404)


if __name__ == "__main__":
    print(f"[стейджер] слушаю :{PORT}; кошки: {GPT} / {QWEN}")
    HTTPServer((0.0.0.0", PORT), Handler).serve_forever()
