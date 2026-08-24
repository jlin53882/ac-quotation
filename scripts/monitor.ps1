# monitor.ps1
# 自癒監控：每 10 分鐘检查 8001 埠 + 自動重啟 + 通知
param(
    [int]$Port = 8001,
    [int]$CheckInterval = 600,
    [string]$ProjectDir = $PSScriptRoot + "\..",
    [string]$FunnelHost = "quote.tail13203e.ts.net"
)

$ErrorActionPreference = "Continue"
$logFile = "$ProjectDir\logs\monitor.log"

# 確保 logs 目錄存在
New-Item -ItemType Directory -Force -Path "$ProjectDir\logs" | Out-Null

function Write-Log($msg) {
    $ts = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    "$ts $msg" | Out-File -FilePath $logFile -Append -Encoding utf8
    Write-Host "$ts $msg"
}

Write-Log "=== 監控啟動（埠 $Port, 間隔 ${CheckInterval}s）==="

while ($true) {
    $listening = netstat -ano | Select-String ":$Port" | Select-String "LISTENING"

    if (-not $listening) {
        Write-Log "⚠️ 埠 $Port 未偵測到 LISTENING，嘗試重啟..."

        # 啟動 uvicorn
        $batPath = "$ProjectDir\start.bat"
        if (Test-Path $batPath) {
            Start-Process -FilePath "cmd.exe" -ArgumentList "/c `"$batPath`"" -WindowStyle Minimized
            Start-Sleep -Seconds 10

            $retry = netstat -ano | Select-String ":$Port" | Select-String "LISTENING"
            if ($retry) {
                Write-Log "✓ 重啟成功，埠 $Port 已恢復"
            } else {
                Write-Log "❌ 重啟失敗，埠 $Port 仍未偵測到"
            }
        } else {
            Write-Log "❌ 找不到 start.bat"
        }
    } else {
        Write-Log "✓ 埠 $Port 正常運作"
    }

    Start-Sleep -Seconds $CheckInterval
}
