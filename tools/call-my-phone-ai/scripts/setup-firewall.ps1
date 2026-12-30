# Scoped Windows Firewall rule for AI Caller (LocalSubnet ONLY — never exposed to the internet).
# Run this script in an Administrator PowerShell terminal when testing over home Wi-Fi.

param(
    [int]$SignalingPort = 8787,
    [int]$UdpMin = 49152,
    [int]$UdpMax = 49252
)

#Requires -RunAsAdministrator
$ErrorActionPreference = "Stop"

Write-Host "Adding scoped LocalSubnet firewall rules for AI Caller..." -ForegroundColor Cyan

# Remove old rules with the same name so re-running is idempotent
Remove-NetFirewallRule -DisplayName "AI Caller Signaling (TCP)" -ErrorAction SilentlyContinue
Remove-NetFirewallRule -DisplayName "AI Caller WebRTC Audio (UDP)" -ErrorAction SilentlyContinue

New-NetFirewallRule `
    -DisplayName "AI Caller Signaling (TCP)" `
    -Direction Inbound `
    -Protocol TCP `
    -LocalPort $SignalingPort `
    -RemoteAddress LocalSubnet `
    -Action Allow `
    -Profile Any | Out-Null

New-NetFirewallRule `
    -DisplayName "AI Caller WebRTC Audio (UDP)" `
    -Direction Inbound `
    -Protocol UDP `
    -LocalPort "$UdpMin-$UdpMax" `
    -RemoteAddress LocalSubnet `
    -Action Allow `
    -Profile Any | Out-Null

Write-Host "Done! Allowed from LocalSubnet only: TCP $SignalingPort, UDP $UdpMin-$UdpMax" -ForegroundColor Green
