<#
.SYNOPSIS
    Starts Sim Pilot and opens it in your browser. Ctrl+C stops it.
.DESCRIPTION
    The first time, it asks which repository holds your flights. The app remembers it.
.PARAMETER Repo
    The repository you use the sim-pilot skill in. Only needed once, or to change it.
.PARAMETER Skill
    The folder of the sim-pilot skill, if the app doesn't find it.
.PARAMETER Port
    The port on this computer (4391).
.PARAMETER NoOpen
    Prints the address and doesn't open the browser.
.EXAMPLE
    .\start.ps1 -Repo C:\Projects\my-repository
#>
[CmdletBinding()]
param(
    [string]$Repo,
    [string]$Skill,
    [ValidateRange(0, 65535)][int]$Port = 4391,
    [switch]$NoOpen
)

function Stop-WithMessage([string]$Message) {
    Write-Host $Message -ForegroundColor Red
    exit 1
}

# The first Python that really runs: Windows has a "python" that only opens the Store.
$python = $null
foreach ($try in @(@('py', '-3'), @('python'), @('python3'))) {
    if (-not (Get-Command $try[0] -CommandType Application -ErrorAction SilentlyContinue)) { continue }
    $before = @($try | Select-Object -Skip 1)
    try { & $try[0] @before -c 'import sys; sys.exit(sys.version_info < (3, 10))' *> $null } catch { continue }
    if ($LASTEXITCODE -eq 0) { $python = $try[0]; break }
}
if (-not $python) {
    Stop-WithMessage 'Sim Pilot needs Python 3.10 or later. Get it from https://www.python.org/downloads/, then run this again.'
}

if (-not (Get-Command claude -ErrorAction SilentlyContinue)) {
    Write-Host 'Claude Code was not found. You can plan by hand, but ideas and the steps need it: https://code.claude.com/docs' -ForegroundColor Yellow
}

# Ask for the repository only when none was given and none is remembered.
if (-not $Repo) {
    $data = if ($env:SIM_PILOT_DATA) { $env:SIM_PILOT_DATA } elseif ($env:LOCALAPPDATA) { Join-Path $env:LOCALAPPDATA 'sim-pilot' } else { Join-Path $HOME '.local/share/sim-pilot' }
    $last = $null
    try { $last = (Get-Content -LiteralPath (Join-Path $data 'settings.json') -Raw -Encoding UTF8 -ErrorAction Stop | ConvertFrom-Json).repo } catch { $last = $null }
    if (-not $last -or -not (Test-Path -LiteralPath $last -PathType Container)) {
        $Repo = (Read-Host 'Folder of the repository you use the sim-pilot skill in').Trim().Trim('"')
        if (-not $Repo) { Stop-WithMessage 'No folder was given.' }
    }
}

$options = @('-B', (Join-Path $PSScriptRoot 'app.py'), '--port', "$Port")
foreach ($pair in @(@('--repo', $Repo), @('--skill', $Skill))) {
    if (-not $pair[1]) { continue }
    if (-not (Test-Path -LiteralPath $pair[1] -PathType Container)) { Stop-WithMessage "There is no folder $($pair[1])." }
    # Without the last backslash, which would swallow the closing quote of a path with spaces.
    $options += $pair[0], (Resolve-Path -LiteralPath $pair[1]).ProviderPath.TrimEnd('\')
}
if ($NoOpen) { $options += '--no-open' }

& $python @before @options
exit $LASTEXITCODE
