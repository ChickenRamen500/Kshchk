# Папка model/ — что здесь лежит

```
model/
├── <файлы оригинальной руГПТ3>   ← для обучения ГПТ-ветки (ai-forever/rugpt3medium_based_on_gpt2)
├── kshchk.gguf                    ← мозг «ГПТ»:  ruGPT3 (из kshchk-full),  ~370 МБ, q8_0
├── kshchk-qwen.gguf               ← мозг «Квен»: Qwen2.5-1.5B (из kshchk-qwen), ~1.1 ГБ, q4_k_m
├── en-ru-uk.tzf.gz                ← уши: ASR-модель Telegram TinyASR (прослушка стрима)
└── silero_vad.onnx.gz             ← детектор речи

kshchk-medium/  (в корне проекта)  ← старая дообучённая — откат
kshchk-full/    (в корне проекта)  ← ГПТ-модель после tools/train.py
kshchk-qwen/    (в корне проекта)  ← Квен-модель после tools/train_qwen.py (QLoRA merge)
```

## Какой файл какой кошке

В docker-compose сервисы уже сконфигурированы:
- `kshchk-gpt` → `MODEL=model/kshchk.gguf`, `MODEL_KIND=gpt` (стоп-токен `</s>`);
- `kshchk-qwen` → `MODEL=model/kshchk-qwen.gguf`, `MODEL_KIND=qwen` (стоп-токен `<|im_end|>`).

Какой контейнер поднимать — выбирается кнопкой на вебе (http://192.168.0.103:9999),
см. README → «Две модели и веб-переключатель». Вручную (без Docker) достаточно
указать в config.txt `MODEL` и, при желании, `MODEL_KIND` (auto определяет по слову
«qwen» в имени файла).

## Оригинальная руГПТ3 (для ГПТ-ветки обучения)

Файлы `ai-forever/rugpt3medium_based_on_gpt2` с Hugging Face прямо в `model/`:
`config.json`, `model.safetensors`, `generation_config.json`, `vocab.json`,
`merges.txt`, `tokenizer_config.json`, `special_tokens_map.json` (~1.4 ГБ).

## Квен (база для QLoRA)

Скачивается сама при первом запуске `tools/train_qwen.py` с Hugging Face
(`Qwen/Qwen2.5-1.5B`, base — не Instruct).

## Уши: ASR Telegram TinyASR + Silero VAD

Только для прослушки стрима Твича (для Телеграма не нужны):

```powershell
git clone --depth 1 https://github.com/dkaraush/tinyasr.git
copy tinyasr\models\en-ru-uk.tzf.gz model\
copy tinyasr\models\silero_vad.onnx.gz model\
```

Боту достаточно GGUF-мозга + ушей; исходные модели в `model/` нужны только для
обучения на ПК и на работу кота не влияют.
