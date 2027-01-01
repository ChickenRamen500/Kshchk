# Очистка проекта от ruGPT3 и веб-переключателя kshchk-web
$targets = @(
    "kshchk-medium",
    "kshchk-full",
    "model\kshchk.gguf",
    "tools\train.py",
    "dataset\train_full.txt",
    "docker\stager"
)

foreach ($item in $targets) {
    if (Test-Path $item) {
        Remove-Item -Path $item -Recurse -Force
        Write-Host "Удалено: $item" -ForegroundColor Green
    } else {
        Write-Host "Уже отсутствует: $item" -ForegroundColor DarkGray
    }
}

# Проверка базовой модели ruGPT3 в папке model/ (если там лежат pytorch_model.bin / model.safetensors от ruGPT3)
$rugptFiles = Get-ChildItem -Path "model" -ErrorAction SilentlyContinue | Where-Object {
    $_.Name -match "rugpt|pytorch_model|vocab\.json|merges\.txt|config\.json|tokenizer"
}
if ($rugptFiles) {
    Write-Host "`nВ папке model/ найдены файлы базовой ruGPT3:" -ForegroundColor Yellow
    $rugptFiles | ForEach-Object { Write-Host " - $($_.Name)" }
    Write-Host "Удали их вручную, если в model/ больше не нужна база для ruGPT3." -ForegroundColor Yellow
}
