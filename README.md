# Кшчк — кошка на твоём Твич-канале

Текстовая глупая кошка, которая читает чат, **слушает стрим через Telegram TinyASR**
и пукает в чат своей глупостью. Мозг — твоя дообученная ruGPT3 Medium
(355M) в GGUF через llama.cpp. Всё локально, без платных API.

Продолжение идей [cryzzone/Kashka](https://github.com/cryzzone/Kashka)
(анти-кринж фильтры оттуда) — но для Твича, с ушами и под слабое железо.

```
чат Твича ──IRC──▶┐
                  ├──▶ Кшчк (python) ──► llama-server (твоя модель в GGUF)
стрим ─ streamlink ┴─ ffmpeg ─ tinyasr-cli (уши)   ▲           │
                                                     └── фильтры, заготовки, банворды
```

Память в контейнере: ~800 МБ из 2–3 ГБ лимита. Процессор без AVX2
(Athlon X4 840 и старше) — учтено: llama.cpp собран с `GGML_NATIVE=OFF`.

## Состав

| Папка | Что это |
|---|---|
| `bot/` | кошка: Twitch IRC, генерация, уши, фильтры, заготовки, банворды |
| `listener/` | уши на Rust: TinyASR (файл/поток) — `tinyasr-cli` |
| `tools/` | конвертация твоей модели в GGUF (один раз, на ПК) |
| `docker/` | Dockerfile + compose для сервера |
| `model/` | **куда класть веса** — см. `model/README.md` |
| `replies.json` | заготовки («кто стример», «кто ты»…) — правь без кода |
| `banwords.txt` | банворды перед отправкой в чат |

## Шаг 0. Что уже готово у тебя

По чату с Gemini: на ПК (i5-13400 + RTX 2060) уже дообучена
`E:\kashka-bot\model\kshchk-medium-cat` — ruGPT3 Medium на чатах,
бугуртах и кошачьем лоре. Здесь она становится мозгом Кшчк.
Голая модель не нужна — только сконвертированная.

## Шаг 1. На ПК (Windows): конвертируем модель в GGUF

1. Клонируй рядом с папкой проекта и этот репозиторий:
   ```powershell
   git clone https://github.com/ggml-org/llama.cpp
   git clone https://github.com/ChickenRamen500/Kshchk.git
   cd Kshchk
   ```
2. Один раз — окружение:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\activate
   pip install -r llama.cpp\requirements\requirements-convert_hf_to_gguf.txt
   pip install torch --index-url https://download.pytorch.org/whl/cpu
   ```
3. Конвертация (твой путь к модели можно поправить параметром `-Model`):
   ```powershell
   .\tools\convert_gguf.ps1 -Model E:\kashka-bot\model\kshchk-medium-cat
   ```
   Получится `model/kshchk.gguf` (~380 МБ, q8_0 — без потери качества).

> Скрипт сам обходит известную проблему: pre-tokenizer ruGPT3
> отсутствует в таблице convert_hf_to_gguf.py (у ruGPT3 своя регулярка
> с кириллицей). Для ru/en текста она эквивалентна gpt-2 — скрипт
> подставляет её. Обычный convert_hf_to_gguf.py упадёт с ошибкой
> «BPE pre-tokenizer was not recognized» — это оно самое.

## Шаг 2. Качаем уши (ASR-модели)

```powershell
git clone --depth 1 https://github.com/dkaraush/tinyasr.git
copy tinyasr\models\en-ru-uk.tzf.gz model\
copy tinyasr\models\silero_vad.onnx.gz model\
```

Итог в папке `model/` (см. `model/README.md`):

```
model/
├── kshchk.gguf          ← мозг (твоя модель)
├── en-ru-uk.tzf.gz      ← уши: ASR Telegram TinyASR (34 МБ)
└── silero_vad.onnx.gz   ← детектор речи (2 МБ)
```

## Шаг 3. Токен Твича

1. Зайди на [twitch.tv/twitchapps/tmi](https://twitchapps.com/tmi/) под
   **аккаунтом бота** (заведи отдельный, если жалко основной) — получишь
   строку `oauth:xxxxxxxx`.
2. Дай боту право писать в чат: он должен быть обычным пользователем
   (модератор не обязателен; лимит без мода — 20 сообщений в 30 сек).

## Шаг 4. Конфиг

```powershell
copy config.example.txt config.txt
notepad config.txt
```

```text
TWITCH_CHANNEL=имя_твоего_канала
TWITCH_OAUTH=oauth:...         # из шага 3
BOT_NICK=имя_бота              # ник аккаунта бота, например kshchk_bot
STREAM_URL=https://twitch.tv/имя_твоего_канала   # уши включены; пусто = не слушать
```

## Шаг 5. Сервер: Docker

Скопируй папку проекта на сервер (или `git pull` там же) и:

```bash
cd Kshchk/docker
docker compose up --build -d
docker logs -f kshchk
```

Первая сборка долгая (на Athlon X4 840 — до часа: Rust + llama.cpp
компилируются под его инструкции). Дальше — мгновенно.

- Память: лимит 3 ГБ (запас).
- `config.txt`, `model/`, `replies.json`, `banwords.txt` монтируются
  из папки проекта — правишь файл, делаешь `docker restart kshchk`.
- Переменные окружения `KSHCHK_ИМЯ_КЛЮЧА` переопределяют config.txt.

## Поведение кошки

- **Когда отвечает**: позвали по имени («кшчк …», «кошка …»),
  упомянули ника бота, или случайно — 7% сообщений (REPLY_CHANCE).
- **Услышала стримера**: раз в 45 секунд (SPEECH_EVERY) реагирует на
  последнюю фразу со стрима. Между репликами минимум 30 сек (REPLY_COOLDOWN).
- **Заготовки** на частые вопросы («кто стример», «кто ты») — файл
  `replies.json`, правится без кода. Приоритет: заготовка → генерация.
- **Анти-кринж**: ответы на непонятном языке, с повторами, банвордами
  и ссылками отбраковываются (до 4 попыток), затем одна из запасных фраз
  («а?», «погоди»…). Логика — адаптация Kashka.
- `/reset` (позвав кошку) — забывает недавние ответы.

## Проверка без Твича (на ПК или в контейнере)

```bash
# нужен llama-server рядом: собери llama.cpp на ПК и положи путь в LLAMA_BIN,
# или запускай внутри docker: docker run --rm -it kshchk python3 bot/kshchk.py --test
python3 bot/kshchk.py --check            # проверить конфиг и файлы
python3 bot/kshchk.py --test             # болталка в терминале
python3 bot/kshchk.py --test-asr звук.wav   # как слышит Кшчк (wav 16 кГц)
```

Пример слушания без бота целиком:

```bash
ffmpeg -i любое_видео -ar 16000 -ac 1 -f f32le pipe:1 \
  | ./listener/target/release/tinyasr-cli --stream --asr model/en-ru-uk.tzf.gz \
      --vad model/silero_vad.onnx.gz --lang ru
```

## Неполадки

- **«Нет файла модели»** — не сделан шаг 1 (GGUF) или шаг 2 (уши). См. `model/README.md`.
- **Бот молчит** — проверь токен (`--check`), «Кшчк в чате» в логах, включены ли
  упоминания в настройках канала (не обязательно), ну и REPLY_COOLDOWN.
- **Уши молчат** — стрим офлайн (переподключается каждую минуту),
  в `STREAM_URL` пусто, или Twitch вставил рекламу (аудио замерает — это нормально).
- **Illegal instruction** — такого быть не должно (сборка без AVX2);
  если проявилось — собери образ на самом сервере, не перекладывай бинарники с ПК.
- **Twitch IRC упал в логах** — соединение переподнимается само.

## Настройки (config.txt)

| Ключ | Что делает | По умолчанию |
|---|---|---|
| TWITCH_CHANNEL / TWITCH_OAUTH / BOT_NICK | канал, токен, ник бота | — |
| STREAM_URL | стрим для прослушки; пусто = уши выключены | — |
| REPLY_COOLDOWN | минимум секунд между репликами | 30 |
| REPLY_CHANCE | шанс ответить на обычное сообщение | 0.07 |
| SPEECH_EVERY | раз в сколько секунд реагировать на стримера | 45 |
| TEMPERATURE | температура генерации | 0.72 |
| HUMAN_TAG / BOT_TAG | метки промпта (как при дообучении) | Чат / Кшчк |
| BOT_NAMES | как звать в чате | кшчк,кошка |
| MODEL / LLAMA_THREADS | файл GGUF и потоки генерации | model/kshchk.gguf / 2 |
| ASR_MODEL / ASR_VAD / ASR_LANG | файлы ушей и язык | en-ru-uk / ru |
| MAX_TOKENS / TOP_K / TOP_P / REPEAT_PENALTY | параметры генерации | 40 / 40 / 0.9 / 1.2 |

Полный список с пояснениями — в `bot/config.py`.

## Авторы и лицензии

- Идея и анти-кринж фильтры — [cryzzone/Kashka](https://github.com/cryzzone/Kashka) (адаптация его dialog/variety/language).
- Уши — [Telegram TinyASR](https://huggingface.co/TelegramMessenger/TinyASR),
  библиотека [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) (Apache-2.0).
- Мозг — [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT) и ruGPT3 от [ai-forever](https://huggingface.co/ai-forever).
- Твоя дообученная модель — твоя; датасеты, на которых она училась, не опубликованы здесь.

Кошка может ругаться и выдумывать факты — как и оригинальная Кашка.
