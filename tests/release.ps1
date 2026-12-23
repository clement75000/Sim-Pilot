# Checks a built release zip as Windows would run it: every program in it signed, and its launcher able to install.
# CI runs it after installer/build.py. The install part runs only in CI (it writes a Start menu shortcut and an
# entry in Settings, Apps for the user, and removes them).
param([Parameter(Mandatory)][string]$Zip)
$ErrorActionPreference = 'Stop'
$temp = Join-Path ([IO.Path]::GetTempPath()) "sim pilot release $([guid]::NewGuid())"
Expand-Archive -LiteralPath $Zip -DestinationPath $temp
$top = Join-Path $temp 'Sim Pilot'

# Smart App Control runs signed programs: Python's are, and there must be no other.
$programs = @(Get-ChildItem -LiteralPath $top -Recurse -File | Where-Object { $_.Extension -in ".exe", ".dll", ".pyd" })
if ($programs.Count -lt 5) { throw "Only $($programs.Count) programs: is Python there?" }
foreach ($p in $programs) {
    $s = Get-AuthenticodeSignature -LiteralPath $p.FullName
    if ($s.Status -ne 'Valid') { throw "$($p.Name) is not signed ($($s.Status)): Smart App Control would block it." }
    if ($p.DirectoryName -ne (Join-Path $top 'python')) { throw "$($p.FullName) is a program outside python\." }
}
"signed: $($programs.Count) programs"

$env:SIM_PILOT_HOME = Join-Path $temp 'home'
$env:SIM_PILOT_DATA = Join-Path $temp 'data'
$out = Join-Path $temp 'out.txt'
$launcher = Start-Process (Join-Path $top 'python\python.exe') "-B `"$(Join-Path $top 'launch.py')`" --no-window" -PassThru -RedirectStandardOutput $out -RedirectStandardError "$out.err"
try {
    $url = $null
    foreach ($i in 1..60) {
        Start-Sleep -Milliseconds 500
        $text = Get-Content -LiteralPath $out -Raw -ErrorAction SilentlyContinue
        if ($text -match 'Open: (\S+)') { $url = $Matches[1]; break }
    }
    if (-not $url) { throw "The launcher did not start: $(Get-Content -LiteralPath "$out.err" -Raw)" }
    Invoke-WebRequest $url -UseBasicParsing -SessionVariable session | Out-Null
    $base = $url -replace '\?.*', ''
    $view = (Invoke-WebRequest "${base}api/state" -UseBasicParsing -WebSession $session).Content | ConvertFrom-Json
    if ($view.mode -ne 'setup' -or -not $view.can_install) { throw "The zip's launcher can't install: $($view | ConvertTo-Json -Depth 2)" }
    "launcher: $($view.version), ready to install"
    if (-not $env:CI) { 'not in CI: the install is not tried'; return }
    Invoke-WebRequest "${base}api/install" -Method Post -ContentType 'application/json' -Body '{"desktop": false}' -UseBasicParsing -WebSession $session | Out-Null
    foreach ($i in 1..120) {
        Start-Sleep -Milliseconds 500
        $view = (Invoke-WebRequest "${base}api/state" -UseBasicParsing -WebSession $session).Content | ConvertFrom-Json
        if ($view.job.state -ne 'running') { break }
    }
    if ($view.job.state -ne 'done') { throw "The install failed: $($view.job.error)" }
    $link = Join-Path ([Environment]::GetFolderPath('Programs')) 'Sim Pilot.lnk'
    $target = (New-Object -ComObject WScript.Shell).CreateShortcut($link).TargetPath
    if ($target -ne (Join-Path $env:SIM_PILOT_HOME 'python\pythonw.exe')) { throw "The shortcut runs $target" }
    $entry = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\SimPilot'
    if ($entry.DisplayVersion -ne $view.version) { throw "Settings, Apps shows $($entry.DisplayVersion)" }
    "installed: shortcut and Settings, Apps entry"
    Remove-Item -LiteralPath $link
    Remove-Item 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\SimPilot'
} finally {
    Stop-Process -Id $launcher.Id -ErrorAction SilentlyContinue
    Start-Sleep 1
    Remove-Item -LiteralPath $temp -Recurse -Force -ErrorAction SilentlyContinue
}
