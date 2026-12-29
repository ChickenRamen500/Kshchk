# Дообучение Кшчк на новых VOD (и не только)

Скрипты в `tools/` повторяют то, что ты уже делал в чате с Gemini, но собраны
в репозиторий: тот же формат данных (`Чат: ... / Кшчк: ...</s>`), те же
настройки обучения (adafactor + gradient checkpointing — влезает в 6 ГБ VRAM
RTX 2060).

Скрипты работают и в папке репозитория, и в твоей `E:\kashka-bot` —
скопируй туда `tools\*.py`, если датасет и модели живут там.

## 1. Скачать чаты с новых стримов

1. Возьми [TwitchDownloaderCLI](https://github.com/laylavital/TwitchDownloaderW/releases)
   (раздел Releases → `TwitchDownloaderCLI-...-Windows-x64.zip`) и распакуй
   `TwitchDownloaderCLI.exe` в папку с датасетом.
2. ID записи — цифры из адреса `twitch.tv/videos/1234567890`. Качаем 5–10 VOD
   того же стримера:

```powershell
cd E:\kashka-bot\dataset
.\TwitchDownloaderCLI.exe chatdownload --id 1234567890 -o vod1.json -E
.\TwitchDownloaderCLI.exe chatdownload --id 1234567891 -o vod2.json -E
```

Флаг `-E` подтягивает сторонние смайлы (BTTV/FFZ/7TV) — модель будет знать
локальные мемы.

## 2. Собрать датасет

Всё в одну строку: телеграм-экспорты (если хочешь освежить), новые VOD,
бугурт-канал — и **обязательно подмешай старый train.txt**:

```powershell
python tools\prepare_data.py `
    --vod "dataset\vod*.json" `
    --bugurt dataset\chat2.json `
    --mix dataset\train.txt --mix-frac 0.35 `
    --out dataset\train_new.txt
```

- `--tg dataset\chat1.json` — если надо добавить свежие сообщения из ТГ-чата
  (снова выгрузи Export chat history → JSON).
- `--mix-frac 0.35` — треть итогового файла будет старыми строками. Без этого
  кошка перезапишет старый стиль новым и «забудет» первый чат.
- Бугуртов в итоге не больше 25% — скрипт урежет сам.

Скрипт печатает, сколько пар дал каждый файл. Здоровый объём для чека —
3–10 тысяч строк.

## 3. Дообучение — продолжение, не с нуля

База — **твоя уже обученная модель**, LR низкий:

```powershell
python tools\train.py `
    --base model\kshchk-medium-cat `
    --data dataset\train_new.txt `
    --out model\kshchk-v2 `
    --epochs 4 --lr 2e-5
```

- `--base` — что продолжаем (сначала `kshchk-medium-cat`, потом её же
  версии v2, v3…).
- `--epochs 3–5`: новых данных мало — больше не надо.
- `--lr 2e-5`: как во «вживлении лора» — не стереть старый стиль.
- Ориентиры по loss: к концу ~1.5–2.2 — норм; ниже 1.0 — зазубрила
  датасет, повтори с меньшим числом эпох.
- Учись в том же venv, где первый раз (там уже стоит torch+transformers).
  Напоминание: в новом окне PowerShell — `.\venv\Scripts\activate`.

## 4. Проверка в терминале

```powershell
python tools\test_chat.py model\kshchk-v2
```

Поспрашивай её: не стала ли суше старой, хватает ли сленга, не несёт ли
чушь. Старые папки (`kshchk-medium`, `kshchk-medium-cat`) остаются на диске —
всегда можно сравнить.

## 5. GGUF и перезапуск кошки

```powershell
.\tools\convert_gguf.ps1 -Model model\kshchk-v2 -Out model\kshchk.gguf
```

Файл ляжет в `model/kshchk.gguf` — то, что монтируется в контейнер.
Осталось перезапустить:

```bash
docker restart kshchk        # на сервере
# или на ПК, если тестил без докера: просто перезапусти python bot/kshchk.py
```

## Гигиена данных (то, что решает «кринж/не кринж»)

- Выкидывай односложные ответы («ок», «лол», «+») и простыни > 150 символов —
  скрипт уже режет по длине, но мусор вида «KEKW KEKW KEKW» лучше добить руками.
- Пропорция: 70–80% живых диалогов, остальное — бугурты/пасты.
- Один стример = один характер. Смесь чатов разных стримеров размывает стиль:
  лучше дообучай поверх узкого набора.
- Маты в датасете — ок для стиля, но помни: перед отправкой в чат кошку
  всё равно чистит `banwords.txt`.
