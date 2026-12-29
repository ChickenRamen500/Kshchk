# Конвертация дообученной Кшчк в GGUF — запускать на ПК (Windows, PowerShell).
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
#   .\tools\convert_gguf.ps1 -Model .\model\kshchk-medium-cat -Quant q4_k_m
param(
    [string]$Model = ".\model\kshchk-medium-cat",
    [string]$Llama = ".\llama.cpp",
    [string]$Out = ".\model\kshchk.gguf",
    [string]$Quant = "q8_0"
)

python .\tools\convert_gguf.py --llama $Llama --model $Model --out $Out --quant $Quant
if ($LASTEXITCODE -eq 0) {
    Write-Host "Готово: $Out — клади его в папку model/ проекта на сервере."
}
