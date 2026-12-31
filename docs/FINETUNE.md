# Обучение Кшчк: две модели (ГПТ и Квен)

В проекте два «мозга», оба живут в `model/` и переключаются кнопкой веба (:9999):

| | ГПТ (ruGPT3 Medium) | Квен (Qwen2.5-1.5B) |
|---|---|---|
| файл | `model/kshchk.gguf` | `model/kshchk-qwen.gguf` |
| размер / память стека | ~370 МБ / ~800 МБ | ~1.1 ГБ / ~1.6–1.9 ГБ |
| скорость (Athlon X4 840) | ~1–2 с ответ | ~4–7 с ответ |
| обучение | полное, `tools/train.py` | QLoRA, `tools/train_qwen.py` |
| EOS в датасете | `</s>` | `<|im_end|>` |
| ум | сленг и характер | заметно умнее, лучше держит контекст |

Датасет — один и тот же, отличается только маркер конца ответа.

## 1. Собрать датасет

```powershell
python tools\build_full.py                  # ГПТ: dataset/train_full.txt (EOS </s>)
python tools\build_full.py --format qwen    # Квен: dataset/train_full_qwen.txt (EOS <|im_end|>)
```

Скрипт сам находит в `dataset/` (масками):
- `train*.txt` — старая база готовых пар (режет по `</s>`, пары не рвёт);
- `vod*.json` + `vod*.vtt` — чаты VOD + сабы: фразы стримера ↔ реакция чата **по таймкодам**
  (сопоставление по номеру файла: vodN.json ↔ vodN.vtt; окно 3–15 с), kreo_bot и
  прочие боты выкидываются, @юзернеймы и ссылки чистятся;
- `chat*.json` — экспорты ТГ-чатов (Telegram Desktop → Export → JSON);
- `bugurt*.json` — бугурты-пасты (доля ≤12%);
- `genshin*.json` / `lore*.json` — лор-каналы: жирный заголовок → первый абзац (доля ≤22%);
- `cat_lore*.txt` — кошачий лор: дублируется до ~10% и размазывается равномерно.

Доли (из чата про переезд на Квен): чат+речь ~55-60% | геншин ~22% | бугурты ~12% | кошка ~10%.
Правки: `--cat-target 0.10 --genshin-target 0.22 --bugurt-target 0.12 --seed N`.

Гарантии (проверяются автоматически, при нарушении exit 1): строк «Чат:» = «Кшчк:»,
пары целые (сначала Чат, затем Кшчк, ответ кончается на EOS), лор размазан равномерно.

## 2. Обучить

**ГПТ** (с оригинальной руГПТ3 из `model/`, ~30–50 мин на RTX 2060):

```powershell
python tools\train.py                     # → kshchk-full/
```

**Квен** (QLoRA: база в 4 битах + адаптеры, ~35–60 мин):

```powershell
pip install peft bitsandbytes datasets    # если ещё не стоят
python tools\train_qwen.py                # → kshchk-qwen/ (merge, готов к конверту)
```

## 3. GGUF и переключение

```powershell
.\tools\convert_gguf.ps1                                                    # ГПТ → model\kshchk.gguf
.\tools\convert_gguf.ps1 -Model .\kshchk-qwen -Out .\model\kshchk-qwen.gguf -Quant q4_k_m   # Квен
```

Затем: веб на :9999 → кнопка. config.txt править не нужно — у каждого
контейнера своя модель прописана в docker-compose (KSHCHK_MODEL + KSHCHK_MODEL_KIND).

## Исходники: как пополнить

- **Чат VOD + сабы одной командой**: `python tools\download_vods.py` — качает чат
  (TwitchDownloaderCLI), чистит ботов, тянет аудио (yt-dlp) и распознаёт речь
  faster-whisper на GPU → `vodN.json` + `vodN.vtt` с одинаковыми номерами.
  Впишите ID записей в VOD_IDS внутри скрипта.
- **ТГ-чат / бугурт-канал / лор-канал**: Telegram Desktop → Export chat history → JSON,
  имя файла = тип (`chat3.json`, `bugurt2.json`, `genshin3.json`) — build_full сам поймёт.
- Снова `build_full.py` → обучение → конверт → кнопка.

## Гигиена данных (что решает «кринж/не кринж»)

- Лор-каналы и бугурты не должны перебивать живую речь — держи доли из п.1.
- Один стример = один характер; смесь каналов размывает стиль.
- Маты — ок для стиля; перед отправкой кошку чистит `banwords.txt`.
- Если квена «умная, но не кошка» — подними `--cat-target` до 0.12 и переобучи.
