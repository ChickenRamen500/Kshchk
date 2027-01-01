#!/bin/sh
# Стейджер при старте (в т.ч. вручную через Portainer) гасит обеих кошек —
# чтобы никогда не бежали две Кшчк на одном токене Телеграма.
docker stop kshchk-gpt kshchk-qwen >/dev/null 2>&1 || true
echo "[стейджер] кошки остановлены, открываю страницу выбора"
exec python3 /app/server.py
