# Safe Windows Firewall configuration for Scribble LAN Multiplayer (TCP 8050, Private networks only).
# Run this script once in an elevated PowerShell ("Run as Administrator") if phones/devices on your
# home Wi-Fi cannot connect to http://<LAN-IP>:8050.

$ErrorActionPreference = "Stop"

$ruleName = "Scribble LAN 8050 (Private)"
$port = 8050

$isAdmin = ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator
)
if (-not $isAdmin) {
    Write-Host "[ERROR] Administrator privileges are required to update Windows Firewall rules." -ForegroundColor Red
    Write-Host "Right-click PowerShell -> 'Run as Administrator', then run:" -ForegroundColor Yellow
    Write-Host "  powershell -ExecutionPolicy Bypass -File `"$PSCommandPath`"" -ForegroundColor Cyan
    exit 1
}

$existing = Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue
if ($existing) {
    Remove-NetFirewallRule -DisplayName $ruleName
}

New-NetFirewallRule `
    -DisplayName $ruleName `
    -Direction Inbound `
    -Protocol TCP `
    -LocalPort $port `
    -Action Allow `
    -Profile Private `
    -EdgeTraversalPolicy Block `
    -Description "Allow local Wi-Fi devices on Private networks to reach Scribble server on TCP port 8050." | Out-Null

Write-Host "[OK] Firewall rule '$ruleName' added for TCP port $port (Private profile ONLY)." -ForegroundColor Green

$profiles = Get-NetConnectionProfile
foreach ($p in $profiles) {
    Write-Host ("Network: {0} ({1}) -> Profile: {2}" -f $p.Name, $p.InterfaceAlias, $p.NetworkCategory)
    if ($p.NetworkCategory -eq "Public") {
        Write-Host "  [NOTE] This network is currently marked 'Public'. Windows blocks Private rules on Public networks." -ForegroundColor Yellow
        Write-Host "         If this is your trusted home Wi-Fi, open Windows Settings -> Network & internet -> Properties" -ForegroundColor Yellow
        Write-Host "         and switch 'Network profile type' from Public to Private (do NOT expose Scribble on public Wi-Fi)." -ForegroundColor Yellow
    }
}
