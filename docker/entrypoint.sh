#!/usr/bin/env bash
#  онтейнер  шчк: проверка > llama-server > бот.
set -euo pipefail
cd /app

MODELPATH="$(python3 bot/kshchk.py --print MODEL)"
PORT="$(python3 bot/kshchk.py --print LLAMA_PORT)"
THREADS="$(python3 bot/kshchk.py --print LLAMA_THREADS)"

# проверим конфиг и файлы заранее, с пон€тной ошибкой
if ! python3 bot/kshchk.py --check; then
  echo "[ шчк] ѕроверка не прошла Ч смотри сообщение выше."
  exit 1
fi

echo "[ шчк] стартую llama-server: порт $PORT, потоков $THREADS, модель $MODELPATH"
/app/bin/llama-server -m "$MODELPATH" --host 127.0.0.1 --port "$PORT" \
  -t "$THREADS" -c 1024 --no-webui &
LLAMA_PID=$!

for i in $(seq 1 300); do
  if curl -fsS "http://127.0.0.1:$PORT/health" > /dev/null 2>&1; then break; fi
  if ! kill -0 "$LLAMA_PID" 2>/dev/null; then
    echo "[ шчк] llama-server упал при старте Ч проверь модель в model/."
    exit 1
  fi
  sleep 1
done

echo "[ шчк] модель загружена, просыпаюсьЕ"
exec python3 bot/kshchk.py
