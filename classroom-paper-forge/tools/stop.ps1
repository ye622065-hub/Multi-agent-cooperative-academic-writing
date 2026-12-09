<#
    PaperForge 关闭脚本（供 关闭.bat 调用）
#>
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

Write-Host "============================================================"
Write-Host "  PaperForge 论文工厂 - 关闭"
Write-Host "============================================================"

$killed = 0
$conns = Get-NetTCPConnection -LocalPort 8848 -State Listen -ErrorAction SilentlyContinue
if ($conns) {
    foreach ($c in ($conns | Select-Object -ExpandProperty OwningProcess -Unique)) {
        Write-Host "  结束服务进程 PID=$c"
        Stop-Process -Id $c -Force -ErrorAction SilentlyContinue
        $killed++
    }
} else {
    Write-Host "  端口 8848 未被占用"
}

# 兜底：结束由本目录启动的 uvicorn
Get-CimInstance Win32_Process -Filter "Name='python.exe'" -ErrorAction SilentlyContinue |
    Where-Object { $_.CommandLine -like "*uvicorn*app.main:app*" } |
    ForEach-Object {
        Write-Host "  结束残留 uvicorn PID=$($_.ProcessId)"
        Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
        $killed++
    }

Start-Sleep -Milliseconds 800
$still = Get-NetTCPConnection -LocalPort 8848 -State Listen -ErrorAction SilentlyContinue
if ($still) {
    Write-Host "  [警告] 8848 仍被占用，请手动检查"
} else {
    Write-Host "  端口 8848 已释放"
}

Write-Host ""
Write-Host "============================================================"
Write-Host "  已关闭。数据保存在 data\ 目录，不会丢失。"
Write-Host "============================================================"
Start-Sleep -Seconds 1
