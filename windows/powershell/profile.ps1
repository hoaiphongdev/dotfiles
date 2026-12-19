# ===== Terminal setup (zoxide + Oh My Posh + PSReadLine + Terminal-Icons + fzf) =====
# Lives in dotfiles/windows/powershell. Shared by Windows PowerShell 5.1 and PowerShell 7:
# each host's $PROFILE is a one-line stub that dot-sources this file (written by install.ps1).
# Undo: dotfiles/windows/uninstall.ps1

[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

# Make sure winget-installed tools are on PATH even in shells started before install
$__cur = $env:Path -split ';'
foreach ($p in ([Environment]::GetEnvironmentVariable('Path','User') -split ';')) {
    if ($p -and ($__cur -notcontains $p)) { $env:Path += ";$p" }
}
Remove-Variable __cur, p -ErrorAction SilentlyContinue

# --- Prompt: Oh My Posh (Catppuccin Mocha style theme) ---
# Terminals without a Nerd Font (the Claude desktop Terminal panel) get the icon-free variant
$ompName = if ($env:TERM_PROGRAM -eq 'claude-desktop') { 'h-mocha-lite.omp.json' } else { 'h-mocha.omp.json' }
$ompTheme = Join-Path (Split-Path $PSScriptRoot) "ohmyposh/$ompName"
if (Get-Command oh-my-posh -ErrorAction SilentlyContinue) {
    oh-my-posh init pwsh --config $ompTheme | Invoke-Expression
}

# --- PSReadLine: history prediction as ListView + colors ---
if (Get-Module -ListAvailable PSReadLine | Where-Object { $_.Version -ge [version]'2.2.0' }) {
    Import-Module PSReadLine -MinimumVersion 2.2.0
    try {
        # Fails harmlessly when output is redirected (non-interactive shells)
        Set-PSReadLineOption -PredictionSource History -ErrorAction Stop
        Set-PSReadLineOption -PredictionViewStyle ListView -ErrorAction Stop
    } catch { }
    Set-PSReadLineOption -HistorySearchCursorMovesToEnd
    Set-PSReadLineOption -BellStyle None
    Set-PSReadLineOption -Colors @{
        Command                = '#89b4fa'
        Parameter              = '#f5c2e7'
        Operator               = '#94e2d5'
        Variable               = '#cba6f7'
        String                 = '#a6e3a1'
        Number                 = '#fab387'
        Type                   = '#f9e2af'
        Comment                = '#6c7086'
        Keyword                = '#cba6f7'
        Member                 = '#b4befe'
        Error                  = '#f38ba8'
        InlinePrediction       = '#6c7086'
        ListPrediction         = '#cba6f7'
        ListPredictionSelected = "$([char]27)[48;2;69;71;90m"
    }
    Set-PSReadLineKeyHandler -Key UpArrow   -Function HistorySearchBackward
    Set-PSReadLineKeyHandler -Key DownArrow -Function HistorySearchForward
    Set-PSReadLineKeyHandler -Key Tab       -Function MenuComplete
    Set-PSReadLineKeyHandler -Chord 'Ctrl+d' -Function DeleteCharOrExit
    Set-PSReadLineKeyHandler -Key F2        -Function SwitchPredictionView
}

# --- Icons for ls / dir ---
if (($env:TERM_PROGRAM -ne 'claude-desktop') -and (Get-Module -ListAvailable Terminal-Icons)) { Import-Module Terminal-Icons }

# --- fzf: Ctrl+T = find file, Ctrl+R = fuzzy history ---
if ((Get-Command fzf -ErrorAction SilentlyContinue) -and (Get-Module -ListAvailable PSFzf)) {
    Import-Module PSFzf
    Set-PsFzfOption -PSReadlineChordProvider 'Ctrl+t' -PSReadlineChordReverseHistory 'Ctrl+r'
    $env:FZF_DEFAULT_OPTS = '--height 40% --layout=reverse --border=rounded --color=bg+:#313244,bg:#1e1e2e,spinner:#f5e0dc,hl:#f38ba8,fg:#cdd6f4,header:#f38ba8,info:#cba6f7,pointer:#f5e0dc,marker:#f5e0dc,fg+:#cdd6f4,prompt:#cba6f7,hl+:#f38ba8'
}

# --- zoxide: z <dir> jumps, zi = interactive (fzf) ---
# Must come after oh-my-posh init (zoxide hooks the prompt to learn directories).
if (Get-Command zoxide -ErrorAction SilentlyContinue) {
    Invoke-Expression (& { (zoxide init powershell | Out-String) })
}

# --- Mac-like helpers ---
function ll { Get-ChildItem -Force @args }
function .. { Set-Location .. }
function ... { Set-Location ..\.. }
function which($name) { (Get-Command $name -ErrorAction SilentlyContinue).Source }
function touch($file) { if (Test-Path $file) { (Get-Item $file).LastWriteTime = Get-Date } else { New-Item -ItemType File $file | Out-Null } }
function open($path = '.') { Invoke-Item $path }
