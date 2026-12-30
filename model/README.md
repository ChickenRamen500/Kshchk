# Папка model/ — что здесь лежит (новая структура)

```
model/
├── <файлы оригинальной руГПТ3>   ← для обучения: скачай ai-forever/rugpt3medium_based_on_gpt2
│                                    (config.json, model.safetensors, vocab.json, merges.txt, …)
├── kshchk.gguf                    ← мозг для бота: конвертируется из kshchk-full
│                                    (tools/convert_gguf.ps1), ~380 МБ
├── en-ru-uk.tzf.gz                ← уши: ASR-модель Telegram TinyASR (для прослушки стрима)
└── silero_vad.onnx.gz             ← детектор речи

kshchk-medium/   (в корне проекта) ← старая дообучённая модель — откат, если новая хуже
kshchk-full/     (в корне проекта) ← новая модель, создаст tools/train.py
```

## 1. Оригинальная руГПТ3 (для обучения)

Скачай файлы модели `ai-forever/rugpt3medium_based_on_gpt2` с Hugging Face (кнопка
Download) и положи их прямо в `model/`. Нужны: `config.json`,
`model.safetensors`, `generation_config.json`, `vocab.json`, `merges.txt`,
`tokenizer_config.json`, `special_tokens_map.json` (~1.4 ГБ).

## 2. kshchk.gguf — мозг для запуска

Конвертируется из дообученной модели (`kshchk-full/`) один раз на ПК:
`.\tools\convert_gguf.ps1` — детали в `docs/FINETUNE.md`.

> Формат промпта при обучении: `Чат: ...\nКшчк: ...</s>` — бот собирает промпт так же,
> метки меняются в config.txt (HUMAN_TAG/BOT_TAG).

## 3. Уши: ASR-модель Telegram TinyASR + Silero VAD

Нужны только для прослушки стрима (для Телеграма — не нужны):

```powershell
git clone --depth 1 https://github.com/dkaraush/tinyasr.git
copy tinyasr\models\en-ru-uk.tzf.gz model\
copy tinyasr\models\silero_vad.onnx.gz model\
```

Или с Hugging Face (TelegramMessenger/TinyASR): `models/en-ru-uk.tzf.gz` и
`models/silero_vad.onnx.gz` (~34 МБ + ~2 МБ).

Боту достаточно `kshchk.gguf` + ушей; оригинальная руГПТ3 в `model/` нужна только
для обучения на ПК и на работу кота не влияет (Docker монтирует папку только чтения).
