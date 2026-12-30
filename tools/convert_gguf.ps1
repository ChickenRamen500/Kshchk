# Конвертация обученной Кшчк в GGUF — запускать на ПК (Windows, PowerShell).
#
# Новая структура:
#   model/         — оригинальная руГПТ3 (для обучения) + kshchk.gguf (для бота) + уши ASR
#   kshchk-full/   — результат tools/train.py (новая модель, конвертируем её)
#   kshchk-medium/ — старая дообучённая (можно откатиться)
#
# Подготовка один раз:
#   1) git clone https://github.com/ggml-org/llama.cpp   (рядом с папкой проекта)
#   2) python -m venv .venv
#      .\.venv\Scripts\activate
#   3) pip install -r llama.cpp\requirements\requirements-convert_hf_to_gguf.txt
#      pip install torch --index-url https://download.pytorch.org/whl/cpu
#
# Запуск (в папке проекта, с активированным venv):
#   .\tools\convert_gguf.ps1
#   .\tools\convert_gguf.ps1 -Model .\kshchk-medium -Quant q4_k_m
param(
    [string]$Model = ".\kshchk-full",
    [string]$Llama = ".\llama.cpp",
    [string]$Out = ".\model\kshchk.gguf",
    [string]$Quant = "q8_0"
)

python .\tools\convert_gguf.py --llama $Llama --model $Model --out $Out --quant $Quant
if ($LASTEXITCODE -eq 0) {
    Write-Host "Готово: $Out — модель для кошки. Перезапусти бота (docker restart kshchk / python bot/kshchk.py)."
}
