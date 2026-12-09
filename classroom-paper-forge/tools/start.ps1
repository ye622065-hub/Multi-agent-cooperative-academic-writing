<#
    PaperForge 启动脚本（供 开启.bat 调用）
    检查环境 → 启动服务 → 等待就绪 → 后台检查知网会话 → 打开界面
    注意：知网检查以独立进程后台执行，不阻塞启动。
#>
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$env:PYTHONIOENCODING = "utf-8"

Write-Host "============================================================"
Write-Host "  PaperForge 论文工厂 - 启动"
Write-Host "============================================================"

# ---------- 1. Python ----------
if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    Write-Host "[错误] 未找到 python，请安装 Python 3.10+ 并加入 PATH"
    Read-Host "按回车退出"
    exit 1
}
$pyver = (& python --version 2>&1) -replace "Python ", ""
Write-Host "[1/4] Python $pyver"

# ---------- 2. 依赖 ----------
& python -c "import fastapi, uvicorn, httpx, docx, matplotlib" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[2/4] 缺少依赖，正在安装（首次较慢）"
    & python -m pip install -q -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
} else {
    Write-Host "[2/4] 依赖完整"
}

# ---------- 3. 端口 ----------
$conn = Get-NetTCPConnection -LocalPort 8848 -State Listen -ErrorAction SilentlyContinue
if ($conn) {
    $procId = ($conn | Select-Object -First 1).OwningProcess
    Write-Host "[3/4] 端口 8848 被 PID=$procId 占用，先结束"
    Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 1
} else {
    Write-Host "[3/4] 端口 8848 空闲"
}

# ---------- 4. 启动服务 ----------
Write-Host "[4/4] 启动后端服务"
$logOut = Join-Path $Root "data\server.log"
$logErr = Join-Path $Root "data\server.err"
# 用 WMI 创建完全脱离的进程，避免 stdout 句柄让父进程挂住
$cmdLine = 'cmd /c python -m uvicorn app.main:app --host 127.0.0.1 --port 8848 >> "' + $logOut + '" 2>&1'
$null = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{
    CommandLine      = $cmdLine
    CurrentDirectory = $Root
}

$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 700
    try {
        $r = Invoke-WebRequest "http://127.0.0.1:8848/api/health" -UseBasicParsing -TimeoutSec 2
        if ($r.StatusCode -eq 200) { $ready = $true; break }
    } catch { }
}
if ($ready) {
    Write-Host "      服务就绪: http://127.0.0.1:8848"
} else {
    Write-Host "      [警告] 启动超时，请查看 data\server.err"
}

# ---------- 知网会话：后台独立进程，不等待 ----------
$cred = Join-Path $Root "data\cnki.json"
if (Test-Path $cred) {
    Write-Host "[知网] 后台检查登录状态（失效会自动重登，结果写入 data\cnki_session.log）"
    Start-Process -FilePath "python" `
        -ArgumentList "tools\cnki_session.py","--ensure","--quiet" `
        -WindowStyle Hidden `
        -RedirectStandardOutput (Join-Path $Root "data\cnki_out.log") `
        -RedirectStandardError (Join-Path $Root "data\cnki_out.err")
} else {
    Write-Host "[知网] 未配置凭据，跳过自动登录（首次配置：python tools\cnki_session.py）"
}

# ---------- 打开界面 ----------
Start-Process "http://127.0.0.1:8848"
Write-Host ""
Write-Host "============================================================"
Write-Host "  已在浏览器打开 http://127.0.0.1:8848"
Write-Host "  关闭服务请运行：关闭.bat"
Write-Host "============================================================"
