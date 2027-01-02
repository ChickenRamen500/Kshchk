param(
    [string]$Model = ".\kshchk-qwen",
    [string]$Llama = ".\llama.cpp",
    [string]$Out = ".\model\kshchk-qwen.gguf",
    [string]$Quant = "q8_0"
)

python .\tools\convert_gguf.py --llama $Llama --model $Model --out $Out --quant $Quant
if ($LASTEXITCODE -eq 0) {
    Write-Host "Done: $Out -> run: docker restart kshchk-qwen"
}
