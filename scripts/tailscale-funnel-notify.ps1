# tailscale-funnel-notify.ps1
# Tailscale Funnel 固定網址啟動 + Discord 推播
# 用法：在 ac-quotation 專案根目錄執行

param(
    # $FunnelHost no longer used (port 8443 instead of sub-path)
    [int]$Port = 8001,
    [string]$ProjectName = "空調報價系統"
)

$ErrorActionPreference = "Stop"

Write-Host "`n=== $ProjectName 外網連線 ===" -ForegroundColor Cyan
Write-Host "網址：https://node.tail13203e.ts.net:8443"
Write-Host "埠號：$Port"

# 1. 確認 Tailscale 狀態
Write-Host "`n[1/3] 檢查 Tailscale..."
$tsStatus = tailscale status 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "  ❌ Tailscale 未運行，請先啟動 Tailscale" -ForegroundColor Red
    exit 1
}
Write-Host "  ✓ Tailscale 運行中"

# 2. 設定 Funnel
Write-Host "`n[2/3] 設定 Funnel..."
$funnelResult = tailscale funnel --bg --https=8443 http://127.0.0.1:$Port 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host "  ⚠️  Funnel 設定可能已有（非致命）：$funnelResult" -ForegroundColor Yellow
} else {
    Write-Host "  ✓ Funnel 設定完成"
}

# 3. 驗證連線
Write-Host "`n[3/3] 驗證連線..."
Start-Sleep -Seconds 3
try {
    $response = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/" -UseBasicParsing -TimeoutSec 10
    if ($response.StatusCode -eq 200) {
        Write-Host "  ✓ 連線成功！" -ForegroundColor Green
        Write-Host "`n🌐 外網網址：https://node.tail13203e.ts.net:8443" -ForegroundColor Green
    }
} catch {
    Write-Host "  ⚠️  連線驗證失敗（Funnel 可能還在建立中）：$_" -ForegroundColor Yellow
}

Write-Host "`n完成。關閉此視窗不影響服務。"

# 4. Discord 通知（若有 webhook URL）
$webhookUrl = "$PSScriptRoot\..\webhook.local.ps1"
if (Test-Path $webhookUrl) {
    . $webhookUrl
    if ($env:DISCORD_WEBHOOK_URL) {
        $body = @{ content = "**$ProjectName** https://node.tail13203e.ts.net:8443" } | ConvertTo-Json
        try {
            $bytes = [System.Text.Encoding]::UTF8.GetBytes($body)
            Invoke-RestMethod -Uri $env:DISCORD_WEBHOOK_URL -Method Post -Body $bytes -ContentType "application/json; charset=utf-8"
            Write-Host "📱 Discord 已通知" -ForegroundColor Green
        } catch {
            Write-Host "⚠️ Discord 通知失敗（非致命）" -ForegroundColor Yellow
        }
    }
}
