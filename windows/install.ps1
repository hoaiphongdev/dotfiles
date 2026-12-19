#Requires -Version 5.1
<#
  Windows terminal setup: zoxide + Oh My Posh + Nerd Font + fzf + PSReadLine/Terminal-Icons/PSFzf
  + Windows Terminal (Catppuccin Mocha, acrylic, padding) as the default terminal.

  Run from a normal (non-admin) PowerShell:
      powershell -ExecutionPolicy Bypass -File .\windows\install.ps1
  Safe to re-run. Backups go to ~\terminal-setup-backup\<timestamp>\
#>
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$profileScript = Join-Path $here 'powershell\profile.ps1'
$wtSettings = "$env:LOCALAPPDATA\Packages\Microsoft.WindowsTerminal_8wekyb3d8bbwe\LocalState\settings.json"
$docs = [Environment]::GetFolderPath('MyDocuments')
$hostProfiles = @(
    (Join-Path $docs 'WindowsPowerShell\Microsoft.PowerShell_profile.ps1'),  # Windows PowerShell 5.1
    (Join-Path $docs 'PowerShell\Microsoft.PowerShell_profile.ps1')          # PowerShell 7
)

function Step($msg) { Write-Host "==> $msg" -ForegroundColor Magenta }

# ---------- 0. Backup ----------
$backup = Join-Path $HOME "terminal-setup-backup\$(Get-Date -Format yyyyMMdd-HHmmss)"
New-Item -ItemType Directory -Force $backup | Out-Null
if (Test-Path $wtSettings) { Copy-Item $wtSettings (Join-Path $backup 'wt-settings.json') }
foreach ($p in $hostProfiles) {
    if (Test-Path $p) { Copy-Item $p (Join-Path $backup ((Split-Path (Split-Path $p) -Leaf) + '_profile.ps1')) }
}
& reg.exe export 'HKCU\Console\%%Startup' (Join-Path $backup 'console-startup.reg') /y 2>$null | Out-Null
"ExecutionPolicy CurrentUser before: $(Get-ExecutionPolicy -Scope CurrentUser)" | Set-Content (Join-Path $backup 'notes.txt')
Step "Backup: $backup"

# ---------- 1. CLI tools (winget, per-user) ----------
foreach ($id in 'ajeetdsouza.zoxide', 'JanDeDobbeleer.OhMyPosh', 'junegunn.fzf') {
    Step "winget $id"
    winget list -e --id $id --accept-source-agreements *> $null
    if ($LASTEXITCODE -ne 0) {
        winget install -e --id $id --scope user --accept-package-agreements --accept-source-agreements --disable-interactivity -h
    }
}
$env:Path = [Environment]::GetEnvironmentVariable('Path', 'User') + ';' + [Environment]::GetEnvironmentVariable('Path', 'Machine')

# ---------- 2. Nerd Font ----------
if (-not (Test-Path "$env:LOCALAPPDATA\Microsoft\Windows\Fonts\CaskaydiaCoveNerdFont-Regular.ttf")) {
    Step 'Nerd Font: CaskaydiaCove NF'
    oh-my-posh --plain font install CascadiaCode
}

# ---------- 3. PowerShell modules ----------
Step 'PowerShell modules: PSReadLine (>=2.2), Terminal-Icons, PSFzf'
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
if (-not (Get-PackageProvider -ListAvailable NuGet -ErrorAction SilentlyContinue | Where-Object Version -ge 2.8.5.201)) {
    Install-PackageProvider NuGet -MinimumVersion 2.8.5.201 -Scope CurrentUser -Force | Out-Null
}
Set-PSRepository PSGallery -InstallationPolicy Trusted
if (-not (Get-Module -ListAvailable PowerShellGet | Where-Object Version -ge 2.2)) {
    Install-Module PowerShellGet -Scope CurrentUser -Force -AllowClobber
}
if (-not (Get-Module -ListAvailable PSReadLine | Where-Object Version -ge 2.2)) {
    Install-Module PSReadLine -Scope CurrentUser -Force -SkipPublisherCheck -AllowClobber
}
foreach ($m in 'Terminal-Icons', 'PSFzf') {
    if (-not (Get-Module -ListAvailable $m)) { Install-Module $m -Scope CurrentUser -Force }
}

# ---------- 4. Execution policy (profile must be allowed to run) ----------
# Without it, Windows PowerShell also prompts "untrusted publisher" for the new PSReadLine format file.
Step 'ExecutionPolicy CurrentUser = RemoteSigned'
try { Set-ExecutionPolicy RemoteSigned -Scope CurrentUser -Force } catch { }  # warns when Process scope overrides; still saved

# ---------- 5. Profile stubs ----------
foreach ($p in $hostProfiles) {
    New-Item -ItemType Directory -Force (Split-Path $p) | Out-Null
    Set-Content -Path $p -Value ". `"$profileScript`"" -Encoding UTF8
    Step "Profile stub: $p"
}

# ---------- 6. Windows Terminal = default terminal ----------
Step 'Windows Terminal as default terminal application'
$k = 'HKCU:\Console\%%Startup'
if (-not (Test-Path $k)) { New-Item $k -Force | Out-Null }
Set-ItemProperty $k DelegationConsole '{2EACA947-7F5F-4CFA-BA87-8F7FBEEFBE69}'
Set-ItemProperty $k DelegationTerminal '{E12CFF52-A866-4C77-9A90-F570A7AA2C6B}'

# ---------- 7. Windows Terminal settings (merge, keeps your own profiles) ----------
if (Test-Path $wtSettings) {
    Step 'Windows Terminal settings: Catppuccin Mocha, CaskaydiaCove NF, acrylic, padding'
    $j = Get-Content $wtSettings -Raw -Encoding UTF8 | ConvertFrom-Json
    function Set-Prop($obj, $name, $value) {
        if ($obj.PSObject.Properties[$name]) { $obj.$name = $value } else { $obj | Add-Member -NotePropertyName $name -NotePropertyValue $value }
    }
    $mocha = Get-Content (Join-Path $here 'windows-terminal\catppuccin-mocha.scheme.json') -Raw | ConvertFrom-Json
    $mochaTheme = Get-Content (Join-Path $here 'windows-terminal\catppuccin-mocha.theme.json') -Raw | ConvertFrom-Json
    $defaults = Get-Content (Join-Path $here 'windows-terminal\profile-defaults.json') -Raw | ConvertFrom-Json

    if (-not $j.PSObject.Properties['schemes']) { Set-Prop $j 'schemes' @() }
    if (-not $j.PSObject.Properties['themes']) { Set-Prop $j 'themes' @() }
    $j.schemes = @(@($j.schemes | Where-Object { $_.name -ne $mocha.name }) + $mocha)
    $j.themes = @(@($j.themes | Where-Object { $_.name -ne $mochaTheme.name }) + $mochaTheme)
    Set-Prop $j 'theme' $mochaTheme.name
    Set-Prop $j 'useAcrylicInTabRow' $true
    Set-Prop $j 'initialCols' 130
    Set-Prop $j 'initialRows' 34
    Set-Prop $j 'centerOnLaunch' $true
    Set-Prop $j.profiles 'defaults' $defaults

    $ps = $j.profiles.list | Where-Object { $_.guid -eq '{61c54bbd-c2c6-5271-96e7-009a87ff44bf}' }
    if ($ps) {
        Set-Prop $ps 'commandline' '%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe -NoLogo'
        Set-Prop $ps 'startingDirectory' '%USERPROFILE%'
    }
    [IO.File]::WriteAllText($wtSettings, ($j | ConvertTo-Json -Depth 20), (New-Object Text.UTF8Encoding $false))
} else {
    Write-Warning "Windows Terminal settings not found. Install it: winget install Microsoft.WindowsTerminal, open it once, then re-run."
}

Step 'Done. Open a new Windows Terminal window.'
