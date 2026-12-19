<#
  Undo windows/install.ps1.
      powershell -ExecutionPolicy Bypass -File .\windows\uninstall.ps1 [-Backup <folder>] [-RemoveApps]
  -Backup     : a ~\terminal-setup-backup\<timestamp> folder to restore (default: the oldest one = state before first install)
  -RemoveApps : also uninstall zoxide / Oh My Posh / fzf and the PowerShell modules
#>
param([string]$Backup, [switch]$RemoveApps)
$root = Join-Path $HOME 'terminal-setup-backup'
if (-not $Backup) { $Backup = (Get-ChildItem $root -Directory | Sort-Object Name | Select-Object -First 1).FullName }
Write-Host "Restoring from $Backup"
$docs = [Environment]::GetFolderPath('MyDocuments')
$wt = "$env:LOCALAPPDATA\Packages\Microsoft.WindowsTerminal_8wekyb3d8bbwe\LocalState\settings.json"

# Windows Terminal settings
if (Test-Path "$Backup\wt-settings.json") { Copy-Item "$Backup\wt-settings.json" $wt -Force }

# Profiles: restore old ones, or remove the stubs if there were none
foreach ($d in 'WindowsPowerShell', 'PowerShell') {
    $p = Join-Path $docs "$d\Microsoft.PowerShell_profile.ps1"
    $old = Join-Path $Backup "${d}_profile.ps1"
    if (Test-Path $old) { Copy-Item $old $p -Force } elseif (Test-Path $p) { Remove-Item $p }
}

# Default terminal back to "Let Windows decide"
Remove-ItemProperty 'HKCU:\Console\%%Startup' -Name DelegationConsole, DelegationTerminal -ErrorAction SilentlyContinue

if ($RemoveApps) {
    foreach ($id in 'ajeetdsouza.zoxide', 'JanDeDobbeleer.OhMyPosh', 'junegunn.fzf') { winget uninstall -e --id $id }
    Uninstall-Module Terminal-Icons, PSFzf -AllVersions -ErrorAction SilentlyContinue
    Uninstall-Module PSReadLine -AllVersions -ErrorAction SilentlyContinue  # built-in 2.0.0 stays
}
Write-Host 'Done. ExecutionPolicy (CurrentUser=RemoteSigned) and the Nerd Font were left in place; see README to remove them.'
