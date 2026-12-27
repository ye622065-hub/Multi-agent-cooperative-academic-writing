<#
    PaperForge 启动脚本（供 开启.bat 调用）
    检查环境 → 启动服务 → 等待就绪 → 打开界面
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
& python -c "import fastapi, uvicorn, httpx, docx, matplotlib, pandas, pptx" 2>$null
if ($LASTEXITCODE -ne 0) {
    Write-Host "[2/4] 缺少依赖，正在安装（首次较慢）"
    $ok = $false
    foreach ($idx in @("https://pypi.tuna.tsinghua.edu.cn/simple",
                       "https://mirrors.aliyun.com/pypi/simple/",
                       "https://pypi.org/simple")) {
        Write-Host "      尝试镜像：$idx"
        & python -m pip install -q -r requirements.txt -i $idx
        if ($LASTEXITCODE -eq 0) { $ok = $true; break }
    }
    if (-not $ok) {
        Write-Host "      [错误] 依赖安装失败（多为网络/镜像不可达）。请手动执行："
        Write-Host "      python -m pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple/"
        Read-Host "按回车退出"
        exit 1
    }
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
    Write-Host "      [警告] 服务未在 20 秒内就绪，下面是 data\server.log 最后 30 行："
    if (Test-Path $logOut) {
        Get-Content $logOut -Tail 30 -ErrorAction SilentlyContinue |
            ForEach-Object { Write-Host "      $_" }
    }
    Write-Host "      常见原因：依赖没装全、Python 版本过低（需 3.10+）、端口被占用。"
    Write-Host "      请把上面这些行发出来以便定位；修好后重新运行 开启.bat。"
    Read-Host "按回车退出"
    exit 1
}

# ---------- 打开界面 ----------
Start-Process "http://127.0.0.1:8848"
Write-Host ""
Write-Host "============================================================"
Write-Host "  已在浏览器打开 http://127.0.0.1:8848"
Write-Host "  关闭服务请运行：关闭.bat"
Write-Host "============================================================"
