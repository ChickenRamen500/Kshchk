# Конвертация обученной модели Кшчк в GGUF. Запускать на ПК (Windows, PowerShell).
#
#   .\tools\convert_gguf.ps1                 # kshchk-full (ГПТ)  → model\kshchk.gguf (q8_0)
#   .\tools\convert_gguf.ps1 -Model .\kshchk-qwen -Out .\model\kshchk-qwen.gguf -Quant q4_k_m
#
# Структура:
#   model\kshchk.gguf       — мозг ГПТ (ruGPT3 из kshchk-full)
#   model\kshchk-qwen.gguf  — мозг Квен (Qwen2.5-1.5B из kshchk-qwen, после train_qwen.py)
#
# Подготовка один раз:
#   1) git clone https://github.com/ggml-org/llama.cpp   (рядом с папкой проекта)
#      ВАЖНО: ветка main llama.cpp нестабильна — если конвертер падает, возьми
#      релизный тег: git clone --depth 1 --branch v1.3.0 ...
#   2) python -m venv .venv
#      .\.venv\Scripts\activate
#   3) pip install -r llama.cpp\requirements\requirements-convert_hf_to_gguf.txt
#      pip install torch --index-url https://download.pytorch.org/whl/cpu
param(
    [string]$Model = ".\kshchk-full",
    [string]$Llama = ".\llama.cpp",
    [string]$Out = ".\model\kshchk.gguf",
    [string]$Quant = "q8_0"
)

python .\tools\convert_gguf.py --llama $Llama --model $Model --out $Out --quant $Quant
if ($LASTEXITCODE -eq 0) {
    Write-Host "Готово: $Out — положи в model/ и перезапусти кошку (кнопка в вебе или docker restart)."
}
