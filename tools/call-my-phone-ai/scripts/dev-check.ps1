# Checks local environment readiness for AI Caller.
$ErrorActionPreference = "Continue"

Write-Host "=== AI Caller Environment Check ===" -ForegroundColor Cyan

$node = Get-Command node -ErrorAction SilentlyContinue
Write-Host ("Node.js:        " + $(if ($node) { node -v } else { "MISSING" }))

$py311 = & py -3.11 --version 2>&1
Write-Host ("Python 3.11:    " + $(if ($LASTEXITCODE -eq 0) { $py311 } else { "MISSING (run py -0p)" }))

$agy = Get-Command agy -ErrorAction SilentlyContinue
Write-Host ("Antigravity CLI:" + $(if ($agy) { " " + $agy.Source } else { " NOT INSTALLED (needed for agy-hybrid voice mode)" }))

$java = Get-Command java -ErrorAction SilentlyContinue
Write-Host ("Java (JDK):     " + $(if ($java) { (java -version 2>&1 | Select-Object -First 1) } else { "MISSING" }))

$android = Get-Command android -ErrorAction SilentlyContinue
Write-Host ("Android CLI:    " + $(if ($android) { android --version 2>&1 } else { "MISSING" }))

$sdkPath = Join-Path $env:LOCALAPPDATA "Android\Sdk"
Write-Host ("Android SDK:    " + $(if (Test-Path $sdkPath) { "OK ($sdkPath)" } else { "MISSING" }))

$prof = Get-NetConnectionProfile | ForEach-Object { "$($_.InterfaceAlias)=$($_.NetworkCategory)" }
Write-Host ("Network Profile:" + " " + ($prof -join "; "))

$fw1 = Get-NetFirewallRule -DisplayName "AI Caller Signaling (TCP)" -ErrorAction SilentlyContinue
$fw2 = Get-NetFirewallRule -DisplayName "AI Caller WebRTC Audio (UDP)" -ErrorAction SilentlyContinue
Write-Host ("Firewall Rules: " + $(if ($fw1 -and $fw2) { "OK (scoped to LocalSubnet)" } else { "NOT ADDED (run scripts/setup-firewall.ps1 as Admin)" }))
