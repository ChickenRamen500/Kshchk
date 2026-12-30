# Кшчк — кошка в Твиче и Телеграме

Глупая текстовая кошка: читает чат Твича, **отвечает в группах и ЛС Телеграма**, слушает стрим через Telegram TinyASR и пукает в чат своей глупостью. Мозг — твоя дообученная ruGPT3 Medium (355M) в GGUF через llama.cpp. Всё локально, без платных API.

Продолжение идей [cryzzone/Kashka](https://github.com/cryzzone/Kashka) (анти-кринж фильтры оттуда) — но с ушами, Телеграмом и под слабое железо.

```
Телеграм (группы + ЛС) ──Bot API──▶┐
                                   ├──▶ Кшчк (python) ──► llama-server (твоя модель в GGUF)
чат Твича ──IRC─────────────────────┤         ▲                │
стрим ─ streamlink + ffmpeg ────────┴─ tinyasr-cli (уши)         └─ фильтры, заготовки, банворды
```

Память в контейнере: ~800 МБ из 2–3 ГБ лимита. Процессор без AVX2 (Athlon X4 840 и старше) — учтено: llama.cpp собран с `GGML_NATIVE=OFF`.

## Дерево проекта

```
Kshchk/
├── README.md               этот файл
├── config.example.txt      шаблон настроек → скопируй в config.txt
├── replies.json            заготовки на «кто стример», «кто ты»… (правь без кода)
├── banwords.txt            банворды перед отправкой в чат
├── bot/                    кошка
│   ├── kshchk.py             главный вход: Твич + Телеграм + --test
│   ├── config.py             чтение config.txt / KSHCHK_* переменных
│   ├── tg.py                 Телеграм: Bot API + фильтр @упоминаний чужих
│   ├── irc.py                Твич IRC (чат)
│   ├── llm.py                клиент llama-server (мозг)
│   ├── asr.py                прослушка стрима (уши)
│   ├── filters.py            анти-кринж фильтры (порт Kashka)
│   ├── triggers.py           заготовки из replies.json
│   └── banwords.py           проверка банвордов
├── listener/               уши на Rust: tinyasr-cli (Telegram TinyASR)
├── tools/
│   ├── preflight.py          ПРОВЕРКА ФАЙЛОВ ПЕРЕД ЗАПУСКОМ ← начни с неё
│   ├── build_full.py         ПОЛНЫЙ датасет одной командой (train+cat_lore+vod+сабы)
│   ├── convert_gguf.ps1/.py  модель → GGUF (kshchk-full → model/kshchk.gguf)
│   ├── prepare_data.py       сборка базы из экспортов ТГ/VOD (train.txt)
│   ├── train.py              обучение: model/ (оригинал руГПТ3) + train_full.txt
│   └── test_chat.py          поболтать с моделью в терминале
├── docs/FINETUNE.md        гайд: полный датасет и обучение
├── docker/                 Dockerfile, docker-compose.yml, entrypoint.sh
├── dataset/                train_full.txt (итог сборки) + исходники
├── model/                  оригинальная руГПТ3 + kshchk.gguf + уши ASR — см. model/README.md
├── kshchk-medium/         старая дообучённая (откат) — на ПК, не в Гите
├── kshchk-full/           новая модель (создаст train.py) — на ПК, не в Гите
└── data/tg_users.txt       @юзеры Телеграма, которых можно тегать (заведёт кошка)
```

## Шаг 0. Модель и уши (общие для всех платформ)

Детали в [model/README.md](model/README.md):

1. **Мозг**: на ПК сконвертируй свою модель в GGUF — `.\tools\convert_gguf.ps1 -Model .\kshchk-full` → в `model/` появится `kshchk.gguf` (~380 МБ).
2. **Уши** (нужны только для прослушки стрима Твича; для Телеграма не нужны): `git clone --depth 1 https://github.com/dkaraush/tinyasr.git` и скопируй `models/en-ru-uk.tzf.gz` + `models/silero_vad.onnx.gz` в `model/`.

## Шаг 1. Телеграм

1. В Телеграме открой [@BotFather](https://t.me/botfather) → `/newbot` → имя и @ник (например `kshchk_cat_bot`). Получишь токен вида `123456789:AA...` — это `TG_TOKEN`.
2. **Чтобы кошка видела ВСЕ сообщения в группе** (а не только обращения к ней): у @BotFather → `/setprivacy` → выбери бота → `Disable`. Альтернатива: сделать кошку админом группы — эффект тот же. В ЛС бот и так видит всё.
3. Добавь бота в группу (или напиши ему в ЛС).
4. В `config.txt`:

```text
TG_TOKEN=123456789:AA...
# TG_CHATS=   ← пусто = все чаты, куда добавили кошку; или ID через запятую
```

5. Проверка и запуск:

```bash
python tools/preflight.py     # что на месте / чего не хватает
python bot/kshchk.py           # или docker compose up --build -d
```

**Кошка отвечает**, когда: в ЛС написали; в группе позвали (`кшчк/кошка/кашка/блоховоз`, прямой `@ник_бота`, ответ на её сообщение); ну и иногда случайно (REPLY_CHANCE, требует выключенный privacy). `Кшчк /reset` (или `/reset` в ЛС) — забывает недавние ответы.

**Фильтр юзернеймов**: модель училась на одном чате и тегает его людей — в другом чате таких нет, а Телеграм пингует любого существующего @юзера. Поэтому перед отправкой кошка вырезает все @упоминания, чьих авторов она не видела в этом чате (пишущие в чат + админы + ручной список `data/tg_users.txt`, который кошка сама пополняет). Знакомых тегает спокойно.

## Шаг 2. Твич (когда вернёшься к нему)

1. Токен: [twitchapps.com/tmi](https://twitchapps.com/tmi/) под аккаунтом бота → `oauth:...`. 2. В `config.txt` — `TWITCH_CHANNEL`, `TWITCH_OAUTH`, `BOT_NICK`. 3. Уши: `STREAM_URL=https://twitch.tv/канал` (нужны файлы из шага 0.2).

## Запуск

- **В Docker (ПК или сервер)**: `cd docker && docker compose up --build -d`, логи — `docker logs -f kshchk`. Первая сборка долгая (Rust + llama.cpp компилируются), дальше мгновенно. Работают все заполненные платформы.
- **Без Docker (на ПК)**: нужен llama-server (`LLAMA_BIN` в config.txt или собранный `llama.cpp/build/bin/llama-server`) → `python bot/kshchk.py`.
- **Проверить всё перед запуском**: `python tools/preflight.py` — напишет, что на месте, чего не хватает и куда положить.

Память: контейнер ≤ 3 ГБ. `config.txt`, `model/`, `replies.json`, `banwords.txt`, `data/` монтируются из папки проекта — правка файла + `docker restart kshchk`. Переменные `KSHCHK_ИМЯ_КЛЮЧА` переопределяют config.txt.

## Поведение кошки

- **Заготовки** на частые вопросы («кто стример», «кто ты», «как дела») — `replies.json`, правится без кода. Приоритет: заготовка → генерация.
- **Анти-кринж**: ответы на чужом языке, с повторами, банвордами и ссылками отбраковываются (до 4 попыток), затем запасная фраза («а?», «погоди»…).
- **Кулдаун** `REPLY_COOLDOWN` — свой на каждый чат (и каждый канал Твича).
- **Услышала стримера**: раз в `SPEECH_EVERY` секунд реагирует на последнюю фразу со стрима (Твич, при включённых ушах).

## Полный датасет и обучение

Гайд — [docs/FINETUNE.md](docs/FINETUNE.md). Коротко: `python tools\build_full.py` собирает ПОЛНЫЙ датасет (train.txt + cat_lore.txt + чаты vod*.json + субтитры *.vtt; кошачий лор размазывается до ~12%) → `python tools\train.py` учит с нуля от оригинальной руГПТ3 (`model/`) → `tools\convert_gguf.ps1` → перезапуск кошки. Новые стримы: закинь vod5.json и сабы в dataset/ и повтори сборку.

## Настройки (config.txt)

| Ключ | Что делает | По умолчанию |
|---|---|---|
| TG_TOKEN | токен от @BotFather; пусто = ТГ выключен | — |
| TG_CHATS | ID чатов через запятую; пусто = все чаты + ЛС | — |
| TWITCH_CHANNEL / TWITCH_OAUTH / BOT_NICK | Твич; пусто = выключен | — |
| STREAM_URL | стрим для прослушки; пусто = уши выключены | — |
| REPLY_COOLDOWN | минимум секунд между репликами (на чат) | 30 |
| REPLY_CHANCE | шанс ответить на обычное сообщение | 0.07 |
| SPEECH_EVERY | раз в сколько секунд реагировать на стримера | 45 |
| TEMPERATURE | температура генерации | 0.72 |
| HUMAN_TAG / BOT_TAG | метки промпта (как при дообучении) | Чат / Кшчк |
| BOT_NAMES | как звать в чате | кшчк,кошка,кашка,блоховоз |
| MODEL / LLAMA_THREADS | файл GGUF и потоки генерации | model/kshchk.gguf / 2 |
| ASR_MODEL / ASR_VAD / ASR_LANG | файлы ушей и язык | en-ru-uk / ru |
| MAX_TOKENS / TOP_K / TOP_P / REPEAT_PENALTY | параметры генерации | 40 / 40 / 0.9 / 1.2 |

Полный список с пояснениями — в `bot/config.py`.

## Проверка и неполадки

- **Перед запуском**: `python tools/preflight.py` — проверит config.txt, модель, уши, заготовки и подскажет, чего не хватает и куда класть.
- **Бот молчит в ТГ-группе** — privacy-режим: `/setprivacy` у @BotFather → Disable (или сделай бота админом). В ЛС работает всегда.
- **«Токен уже занят»** — запущена вторая копия кошки с тем же токеном.
- **ТГ не стартует** — в логе «Токен Телеграма не принят» → перепроверь TG_TOKEN.
- **Бот молчит в Твиче** — токен, «Кшчк в чате» в логах, REPLY_COOLDOWN.
- **Уши молчат** — стрим офлайн (переподключается каждую минуту) или реклама.
- **Illegal instruction** — быть не должно (сборка без AVX2); если проявилось — собери образ на самом сервере.
- **«Нет файла модели»** — шаг 0 (GGUF) не сделан. `--check` и preflight подскажут.

## Авторы и лицензии

- Идея и анти-кринж фильтры — [cryzzone/Kashka](https://github.com/cryzzone/Kashka).
- Уши — [Telegram TinyASR](https://huggingface.co/TelegramMessenger/TinyASR), библиотека [dkaraush/tinyasr](https://github.com/dkaraush/tinyasr) (Apache-2.0).
- Мозг — [llama.cpp](https://github.com/ggml-org/llama.cpp) (MIT) и ruGPT3 от [ai-forever](https://huggingface.co/ai-forever).
- Твоя дообученная модель — твоя; датасеты, на которых она училась, не опубликованы.

Кошка может ругаться и выдумывать факты — как и оригинальная Кашка.
