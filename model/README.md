# Папка model — сюда кладём три файла, всё остальное код уже умеет сам.

## 1. kshchk.gguf — твоя дообученная модель (мозг)

Это твоя папка `kshchk-medium-cat` (ruGPT3 Medium, дообученная на чатах),
конвертированная в GGUF. Конвертация делается один раз на ПК:
см. `tools/convert_gguf.ps1` (Windows) или `tools/convert_gguf.py` (Linux/macOS).

После конвертации: `model/kshchk.gguf` (~380 МБ при q8_0).

> Формат промпта при обучении был `Чат: ...
Кшчк: ...</s>` — бот собирает промпт точно так же,
> метки можно поменять в config.txt (HUMAN_TAG/BOT_TAG).

## 2–3. Уши: ASR-модель Telegram TinyASR и Silero VAD

Оба файла лежат в репозитории библиотеки:

```bash
git clone --depth 1 https://github.com/dkaraush/tinyasr.git
cp tinyasr/models/en-ru-uk.tzf.gz tinyasr/models/silero_vad.onnx.gz model/
```

Или с Hugging Face (TelegramMessenger/TinyASR): файлы `models/en-ru-uk.tzf.gz`
и `models/silero_vad.onnx.gz` (~34 МБ + ~2 МБ).

## Итог

```
model/
├── kshchk.gguf          ← мозг (твоя модель, конвертированная в GGUF)
├── en-ru-uk.tzf.gz      ← уши: ASR-модель (русский/английский/украинский)
└── silero_vad.onnx.gz   ← детектор речи
```
