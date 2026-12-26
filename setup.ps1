# Installs Stream Dock Soundboard in this folder. Run it by double-clicking setup.cmd.
# Safe to run again at any time. -Yes answers every question with the default (for tests and automation).
# Plain ASCII on purpose: Windows PowerShell 5.1 misreads anything else in a script without a BOM.
param([switch]$Yes)

# 'Stop' would turn any line a program writes to stderr into a crash; exit codes are checked by hand instead.
$ErrorActionPreference = 'Continue'
# Newer Python launchers can download a Python on their own when asked for one that isn't there
$env:PYTHON_MANAGER_AUTOMATIC_INSTALL = 'false'

$root = $PSScriptRoot
$venv = Join-Path $root '.venv'
$venvPython = Join-Path $venv 'Scripts\python.exe'
$marker = Join-Path $venv 'made-for.txt'

function Stop-Setup([string]$sentence) {
    Write-Host ''
    Write-Host "Setup stopped: $sentence" -ForegroundColor Red
    exit 1
}

function Write-Step([string]$text) {
    Write-Host ''
    Write-Host $text -ForegroundColor Cyan
}

function Request-YesNo([string]$question, [bool]$default) {
    $hint = if ($default) { '[Y/n]' } else { '[y/N]' }
    if ($Yes) {
        $word = if ($default) { 'yes' } else { 'no' }
        Write-Host "$question $hint $word"
        return $default
    }
    $answer = "$(Read-Host "$question $hint")".Trim().ToLower()
    if (-not $answer) { return $default }
    return $answer.StartsWith('y')
}

# The version of a Python that can be used here, or $null (too old, 32-bit, broken, or the Store's empty stand-in)
function Get-PythonInfo([string]$exe, [string[]]$before = @()) {
    $code = "import sys,struct,venv,ensurepip; print('sbpy|%d|%d|%d' % (sys.version_info[0], sys.version_info[1], struct.calcsize('P') * 8))"
    try { $output = & $exe @before -c $code 2>$null } catch { return $null }
    if ($LASTEXITCODE -ne 0) { return $null }
    $line = @($output) | Where-Object { "$_".StartsWith('sbpy|') } | Select-Object -First 1
    if (-not $line) { return $null }
    $parts = "$line".Split('|')
    $major = [int]$parts[1]
    $minor = [int]$parts[2]
    if ($major -ne 3 -or $minor -lt 12 -or [int]$parts[3] -ne 64) { return $null }
    # 3.12 to 3.14 are tested; anything newer is only used if there is nothing else
    $score = if ($minor -le 14) { 100 + $minor } else { $minor }
    return [pscustomobject]@{ Exe = $exe; Before = $before; Version = "$major.$minor"; Score = $score }
}

function Find-Python {
    $candidates = New-Object System.Collections.ArrayList
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        foreach ($v in '-3.14', '-3.13', '-3.12', '-3') { [void]$candidates.Add(@('py.exe', $v)) }
    }
    foreach ($command in @(Get-Command python.exe, python3.exe -All -ErrorAction SilentlyContinue)) {
        [void]$candidates.Add(@($command.Source))
    }
    $folders = @("$env:LOCALAPPDATA\Programs\Python\Python3*", "$env:ProgramFiles\Python3*", "$env:SystemDrive\Python3*")
    foreach ($found in @(Get-Item -Path $folders -ErrorAction SilentlyContinue)) {
        [void]$candidates.Add(@((Join-Path $found.FullName 'python.exe')))
    }
    foreach ($hive in 'HKCU:\SOFTWARE\Python\PythonCore', 'HKLM:\SOFTWARE\Python\PythonCore') {
        foreach ($entry in @(Get-ChildItem -Path $hive -ErrorAction SilentlyContinue)) {
            $install = Get-ItemProperty -Path "$($entry.PSPath)\InstallPath" -ErrorAction SilentlyContinue
            if (-not $install) { continue }
            if ($install.ExecutablePath) { [void]$candidates.Add(@($install.ExecutablePath)) }
            elseif ($install.'(default)') { [void]$candidates.Add(@((Join-Path $install.'(default)' 'python.exe'))) }
        }
    }

    $best = $null
    $tried = @{}
    foreach ($candidate in $candidates) {
        $exe = $candidate[0]
        $before = @($candidate | Select-Object -Skip 1)
        $key = "$exe $before".ToLower()
        if ($tried[$key]) { continue }
        $tried[$key] = $true
        # a python inside this folder is our own .venv: not something to build a new one from
        if ($exe.StartsWith("$root\", [StringComparison]::OrdinalIgnoreCase)) { continue }
        $info = Get-PythonInfo $exe $before
        if ($info -and (-not $best -or $info.Score -gt $best.Score)) { $best = $info }
    }
    return $best
}

function Install-Python {
    $how = 'Get Python 3.13 (64-bit) from https://www.python.org/downloads/ , install it, then run setup.cmd again.'
    Write-Host 'This needs Python 3.12 or newer (64-bit), and there is none on this PC.'
    if (-not (Get-Command winget.exe -ErrorAction SilentlyContinue)) { Stop-Setup $how }
    # "no" by default: installing a program should never happen without somebody saying so
    if (-not (Request-YesNo 'Install Python 3.13 now with winget (the Windows package installer)?' $false)) { Stop-Setup $how }
    & winget.exe install --id Python.Python.3.13 -e
    if ($LASTEXITCODE -ne 0) { Stop-Setup "winget couldn't install Python. $how" }
    $python = Find-Python
    if (-not $python) { Stop-Setup 'Python was installed but can''t be found yet. Close this window and run setup.cmd again.' }
    return $python
}

function Invoke-Soundboard([string]$what, [string[]]$arguments) {
    & $venvPython -m soundboard @arguments
    if ($LASTEXITCODE -ne 0) { Stop-Setup "$what didn't work (see the message above). Fix that and run setup.cmd again." }
}

Write-Host 'Stream Dock Soundboard setup'

# -- is this a sensible place? ------------------------------------------------------------------------------------
foreach ($needed in 'requirements.txt', 'constraints.txt', 'soundboard\__main__.py') {
    if (-not (Test-Path -LiteralPath (Join-Path $root $needed))) {
        Stop-Setup 'some files are missing. Unzip the whole folder first (right-click the zip, then "Extract All"), and run setup.cmd in the unzipped folder.'
    }
}
if ($root.Contains(';')) { Stop-Setup 'the folder''s path has a ";" in it, which Python can''t work with. Rename or move the folder.' }
$temp = [IO.Path]::GetTempPath()
if ($root.StartsWith($temp, [StringComparison]::OrdinalIgnoreCase) -or $root -match '\.zip(\\|$)') {
    Write-Warning 'This folder is in a temporary place (perhaps opened from inside a zip). Windows may delete it. Better: move it somewhere like your Documents folder and run setup.cmd there.'
}
if ($root.StartsWith('\\')) { Write-Warning 'This folder is on a network drive. A folder on this PC works better.' }
if ($root.Length -gt 90) { Write-Warning 'The path of this folder is very long, which can make the installation fail. If it does, move the folder somewhere shorter.' }
$probe = Join-Path $root 'setup-write-test.tmp'
try {
    [IO.File]::WriteAllText($probe, 'ok')
    [IO.File]::Delete($probe)
} catch {
    Stop-Setup 'this folder can''t be written to. Move it somewhere like your Documents folder.'
}
Set-Location -LiteralPath $root

# -- Python and its packages --------------------------------------------------------------------------------------
Write-Step 'Getting Python ready...'
$usable = $false
if (Test-Path -LiteralPath $venvPython) {
    $info = Get-PythonInfo $venvPython
    if ($info) {
        # a running soundboard keeps files open that are about to be replaced
        if (Test-Path -LiteralPath (Join-Path $root 'config.json')) {
            & $venvPython -m soundboard stop
            if ($LASTEXITCODE -ne 0) { Write-Warning 'The running soundboard could not be stopped.' }
        }
        & $venvPython -m pip --version > $null
        $usable = $LASTEXITCODE -eq 0
        # a .venv that was moved along with the folder still points at the old place
        if ($usable -and (Test-Path -LiteralPath $marker)) {
            $usable = "$(Get-Content -LiteralPath $marker -Encoding UTF8 -TotalCount 1)" -eq $root
        }
    }
}
if (-not $usable) {
    $python = Find-Python
    if (-not $python) { $python = Install-Python }
    if (Test-Path -LiteralPath $venv) {
        Write-Host 'The .venv folder is broken or comes from somewhere else. Making it again.'
        Remove-Item -LiteralPath $venv -Recurse -Force -ErrorAction SilentlyContinue
        if (Test-Path -LiteralPath $venv) { Stop-Setup 'the .venv folder can''t be removed, probably because the soundboard is still running. Sign out of Windows and in again, then run setup.cmd.' }
    }
    Write-Host "Using Python $($python.Version)."
    $before = $python.Before
    & $python.Exe @before -m venv $venv
    if ($LASTEXITCODE -ne 0) { Stop-Setup 'Python couldn''t make the .venv folder.' }
}
Set-Content -LiteralPath $marker -Value $root -Encoding UTF8

Write-Step 'Installing what it needs (the first time takes a few minutes and needs internet)...'
& $venvPython -m pip install --disable-pip-version-check -r (Join-Path $root 'requirements.txt')
if ($LASTEXITCODE -ne 0) { Stop-Setup 'the packages couldn''t be installed. Check your internet connection and run setup.cmd again.' }
& $venvPython -c "import pyatv, aiohttp, numpy, miniaudio, PIL"
if ($LASTEXITCODE -ne 0) { Stop-Setup 'the packages are installed but don''t load. Delete the .venv folder and run setup.cmd again.' }

# -- the soundboard itself ----------------------------------------------------------------------------------------
Write-Step 'Speakers'
if ($Yes) {
    # nothing piped in tells it that nobody is there: it keeps your speakers, or takes all it finds
    $null | & $venvPython -m soundboard setup
    if ($LASTEXITCODE -ne 0) { Stop-Setup 'setting up the speakers didn''t work (see the message above). Run setup.cmd again.' }
} else {
    Invoke-Soundboard 'Setting up the speakers' @('setup')
}

Write-Step 'Starting with Windows'
if (Request-YesNo 'Start the soundboard when you sign in to Windows?' $true) {
    & $venvPython -m soundboard autostart on
    if ($LASTEXITCODE -ne 0) { Write-Warning 'It will not start with Windows by itself. Start it with: soundboard start' }
} else {
    Invoke-Soundboard 'Turning off the start with Windows' @('autostart', 'off')
}

Write-Step 'Start menu'
& $venvPython -m soundboard shortcut
if ($LASTEXITCODE -ne 0) { Write-Warning 'There is no Start menu entry now. Open the editor with: soundboard open' }

Write-Step 'One thing before it starts'
Write-Host 'The maker''s Stream Dock app must be closed (also in the tray next to the clock),'
Write-Host 'because both programs would draw on the deck. Also stop it from starting with Windows.'
if (Get-Process -Name 'Stream*Dock*' -ErrorAction SilentlyContinue | Where-Object { $_.Name -ne 'Stream Dock Soundboard' }) {
    Write-Warning 'The Stream Dock app is running now. Close it.'
    if (-not $Yes) { [void](Read-Host 'Press Enter when it is closed') }
}

Write-Step 'Starting...'
Invoke-Soundboard 'Starting the soundboard' @('start')
Invoke-Soundboard 'Opening the editor' @('open')

Write-Host ''
Write-Host 'Done. The editor opens in your browser. Later: "Stream Dock Soundboard" in the Start menu.' -ForegroundColor Green
exit 0
