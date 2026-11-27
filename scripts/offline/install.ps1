# PayTick 離線安裝（Windows）：只用同資料夾 wheelhouse\ 裡的檔案，完全不連網。
# 直接按兩下 install.bat 即可；或在 PowerShell 執行：
#   powershell -ExecutionPolicy Bypass -File install.ps1
# 指定 Python：$env:PYTHON = "C:\Python312\python.exe"
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

function Test-Python([string[]]$cmd) {
    # 回傳 $true 代表這個指令可以用，而且是 3.11 以上
    # （Microsoft Store 的 python 捷徑在沒安裝時會開商店、回傳錯誤碼，這裡會被當成不能用）
    try {
        $exe = $cmd[0]; $rest = @($cmd | Select-Object -Skip 1)
        & $exe @rest -c "import sys; sys.exit(sys.version_info < (3, 11))" 2>$null | Out-Null
        return $LASTEXITCODE -eq 0
    } catch { return $false }
}

function Find-Python {
    if ($env:PYTHON) { return ,@($env:PYTHON) }
    $supported = (Get-Content PYTHON_VERSIONS.txt -ErrorAction SilentlyContinue) -split " "
    if (-not $supported) { $supported = @("3.14", "3.13", "3.12", "3.11") }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        # py 啟動器：依序找安裝包支援的版本，新的優先
        foreach ($v in ($supported | Sort-Object -Descending)) {
            if (Test-Python @("py", "-$v")) { return ,@("py", "-$v") }
        }
    }
    foreach ($name in @("python", "python3")) {
        if ((Get-Command $name -ErrorAction SilentlyContinue) -and (Test-Python @($name))) { return ,@($name) }
    }
    return $null
}

$py = Find-Python
if (-not $py) {
    Write-Host "找不到 Python 3.11 以上。請先安裝 Python（https://www.python.org/downloads/windows/）" -ForegroundColor Red
    Write-Host "安裝時記得勾選「Add python.exe to PATH」，裝好後再執行一次 install.bat。"
    exit 1
}
$exe = $py[0]; $rest = @($py | Select-Object -Skip 1)
Write-Host ("使用 Python：" + (& $exe @rest -V))

if (-not (Test-Path "venv\Scripts\python.exe")) {
    & $exe @rest -m venv venv   # venv 與 pip 都是 Python 內建的，不需要網路
    if ($LASTEXITCODE -ne 0) { throw "建立 venv 失敗" }
}
# --no-index：不去網路找；--find-links：只從 wheelhouse\ 安裝
& "venv\Scripts\python.exe" -m pip install --no-index --find-links wheelhouse --upgrade --quiet paytick
if ($LASTEXITCODE -ne 0) {
    Write-Host "安裝失敗：這個安裝包支援的 Python 版本是 $(Get-Content PYTHON_VERSIONS.txt)" -ForegroundColor Red
    exit 1
}

# 啟動檔：之後在這個資料夾按兩下 paytick.bat，或在終端機執行 paytick.bat
Set-Content -Path "paytick.bat" -Encoding ASCII -Value "@echo off`r`n`"%~dp0venv\Scripts\paytick.exe`" %*"

Write-Host ""
Write-Host "✔ 安裝完成。執行：$PSScriptRoot\paytick.bat" -ForegroundColor Green
Write-Host "  建議在 Windows Terminal 執行，中文與 emoji 顯示最完整。第一次執行會以問答方式建立設定檔。"
