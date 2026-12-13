<#
Builds the KuroLadder Windows installer (KuroLadder-Setup-<version>.exe).

What you need on the Windows PC that builds it (once):
  1. Inno Setup 6.6 or newer:        winget install JRSoftware.InnoSetup
  2. Any Python 3.9+ with pip:       winget install Python.Python.3.12
     (only used to download the desktop-window packages; the installer ships the app's own runtime)
  3. git (only for -AppFromRepo).
  4. An unzipped KuroLadder release folder: the one with runtime\pythonw.exe and maps\ in it. This is where
     the Python runtime and the maps come from (they are not in the repository).

Build:
  powershell -NoProfile -ExecutionPolicy Bypass -File installer\build_installer.ps1 -BaseDir "C:\Games\KuroLadder"
    -> takes the app code from update\KuroLadder_update.zip (what in-app updates install), so the installer
       matches the released version. That zip must already contain app\kuroladder\desktop.py.
  ... -BaseDir "C:\Games\KuroLadder" -AppFromRepo
    -> takes the app code from this repository's committed files instead (to try a build before a release).

Options: -UpdateZip <zip>  -OutDir <folder>  -Iscc <path to ISCC.exe>  -Python <python.exe>
Output:  installer\Output\KuroLadder-Setup-<version>.exe (and its SHA-256).
The staged files are left in installer\build\stage so you can look at exactly what went in.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$BaseDir,
    [string]$UpdateZip = "",
    [switch]$AppFromRepo,
    [string]$OutDir = "",
    [string]$Iscc = "",
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0

$Here = $PSScriptRoot
$Repo = Split-Path -Parent $Here
if (-not $UpdateZip) { $UpdateZip = Join-Path $Repo "update\KuroLadder_update.zip" }
if (-not $OutDir) { $OutDir = Join-Path $Here "Output" }
$Build = Join-Path $Here "build"
$Stage = Join-Path $Build "stage"
$Wheels = Join-Path $Build "wheels"
$Req = Join-Path $Here "requirements-desktop.txt"

function Step($msg) { Write-Host ""; Write-Host "== $msg" -ForegroundColor Cyan }
function Fail($msg) { Write-Host ""; Write-Host "FAILED: $msg" -ForegroundColor Red; exit 1 }

# ---------------------------------------------------------------- tools
Step "Checking tools"
$BaseDir = (Resolve-Path $BaseDir).Path
if (-not (Test-Path (Join-Path $BaseDir "runtime\pythonw.exe"))) {
    Fail "$BaseDir has no runtime\pythonw.exe. Point -BaseDir at an unzipped KuroLadder release folder."
}
if (-not (Test-Path (Join-Path $BaseDir "maps"))) { Write-Host "warning: $BaseDir has no maps folder" -ForegroundColor Yellow }

if (-not $Iscc) {
    $cands = @(
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    )
    foreach ($c in $cands) { if ($c -and (Test-Path $c)) { $Iscc = $c; break } }
    if (-not $Iscc) {
        $cmd = Get-Command iscc.exe -ErrorAction SilentlyContinue
        if ($cmd) { $Iscc = $cmd.Source }
    }
}
if (-not $Iscc -or -not (Test-Path $Iscc)) { Fail "Inno Setup's ISCC.exe was not found. Install Inno Setup 6.6+ (winget install JRSoftware.InnoSetup) or pass -Iscc." }
Write-Host "Inno Setup: $Iscc"

# a Python with pip, to fetch the desktop-window packages (not the runtime that gets installed)
$PyCmd = @()
if ($Python) { $PyCmd = @($Python) }
else {
    foreach ($try in @(@("py", "-3"), @("python"))) {
        try {
            $rest = @(); if ($try.Count -gt 1) { $rest = $try[1..($try.Count - 1)] }
            & $try[0] @rest -m pip --version *> $null
            if ($LASTEXITCODE -eq 0) { $PyCmd = $try; break }
        } catch { }
    }
}
if ($PyCmd.Count -eq 0) { Fail "No Python with pip found. Install Python 3.9+ (winget install Python.Python.3.12) or pass -Python." }
function Invoke-Py {
    $rest = @(); if ($PyCmd.Count -gt 1) { $rest = $PyCmd[1..($PyCmd.Count - 1)] }
    & $PyCmd[0] @rest @args
    if ($LASTEXITCODE -ne 0) { Fail "python $($args -join ' ') exited with $LASTEXITCODE" }
}
Write-Host "Python for pip: $($PyCmd -join ' ')"

# ---------------------------------------------------------------- stage the app
Step "Staging files in $Stage"
if (Test-Path $Build) { Remove-Item -Recurse -Force $Build }
New-Item -ItemType Directory -Force -Path $Stage, $Wheels | Out-Null

# the release folder: runtime, maps, launchers. Not its save data or anything local.
robocopy $BaseDir $Stage /E /XD __pycache__ (Join-Path $BaseDir "data") (Join-Path $BaseDir "update") (Join-Path $BaseDir "installer") (Join-Path $BaseDir ".git") `
    /XF dev.json my_links.json *.kl_new *.pyc app.port app.starting /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { Fail "robocopy failed ($LASTEXITCODE)" }

if ($AppFromRepo) {
    Write-Host "App code: committed files of $Repo"
    $files = (& git -C $Repo ls-files -z app KuroLadder.bat "KuroLadder (show errors).bat" README.txt) -split "`0"
    if ($LASTEXITCODE -ne 0) { Fail "git ls-files failed" }
    $n = 0
    foreach ($f in $files) {
        if (-not $f) { continue }
        # same choice as the update file: no tests, no developer tools
        if ($f -match '/tests/' -or $f -like 'app/kuroladder/dota/tools/*') { continue }
        $src = Join-Path $Repo ($f -replace '/', '\')
        $dst = Join-Path $Stage ($f -replace '/', '\')
        New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
        Copy-Item -LiteralPath $src -Destination $dst -Force
        $n++
    }
    Write-Host "$n files"
} else {
    if (-not (Test-Path $UpdateZip)) { Fail "$UpdateZip not found (or use -AppFromRepo)" }
    Write-Host "App code: $UpdateZip"
    Expand-Archive -LiteralPath $UpdateZip -DestinationPath $Stage -Force
}
if (-not (Test-Path (Join-Path $Stage "app\kuroladder\desktop.py"))) {
    Fail "The app code has no app\kuroladder\desktop.py (the update file predates the desktop app). Build a new update file first, or use -AppFromRepo."
}

$coreLine = Select-String -Path (Join-Path $Stage "app\kuroladder\core.py") -Pattern '^VERSION = "([^"]+)"' | Select-Object -First 1
if (-not $coreLine) { Fail "VERSION not found in app\kuroladder\core.py" }
$Version = $coreLine.Matches[0].Groups[1].Value
Write-Host "Version: $Version"

# ---------------------------------------------------------------- desktop window packages into the runtime
Step "Adding pywebview to the bundled runtime"
$Runtime = Join-Path $Stage "runtime"
$SitePkgs = Join-Path $Runtime "Lib\site-packages"
New-Item -ItemType Directory -Force -Path $SitePkgs | Out-Null
$RtVer = (& (Join-Path $Runtime "python.exe") -B -c "import sys; print('%d.%d' % sys.version_info[:2])").Trim()
if ($LASTEXITCODE -ne 0 -or -not $RtVer) { Fail "the bundled runtime\python.exe did not run" }
Write-Host "Bundled runtime: Python $RtVer"

# proxy_tools (a pywebview dependency) is only published as source: build its wheel here (pure Python)
$pt = (Select-String -Path $Req -Pattern '^proxy_tools==' | Select-Object -First 1).Line
Invoke-Py -m pip wheel --no-deps --no-cache-dir -w $Wheels $pt
# everything else as Windows wheels for the bundled runtime's Python version, exactly the pinned set
Invoke-Py -m pip install --target $SitePkgs --platform win_amd64 --python-version $RtVer --implementation cp `
    --only-binary=:all: --find-links $Wheels --no-deps --no-compile --upgrade --no-warn-script-location -r $Req
$bin = Join-Path $SitePkgs "bin"
if (Test-Path $bin) { Remove-Item -Recurse -Force $bin }

Step "Checking the window parts load in the bundled runtime"
$check = "import webview, clr; from webview.platforms import winforms; import kuroladder.desktop as d; print('renderer:', winforms.renderer); print('probe:', d.probe_webview())"
& (Join-Path $Runtime "python.exe") -B -c $check
if ($LASTEXITCODE -ne 0) { Fail "pywebview/pythonnet do not load in the bundled runtime (see the error above)" }
Write-Host "(renderer should be edgechromium; anything else means this PC has no WebView2, which only matters for running it here)"

# ---------------------------------------------------------------- tidy and guard
Get-ChildItem -Path $Stage -Recurse -Directory -Filter __pycache__ -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
$secrets = Get-ChildItem -Path $Stage -Recurse -File -Include dev.json, my_links.json, admin_key*, admin_hash*, *.env -ErrorAction SilentlyContinue
if ($secrets) { Fail "secret files in the stage, refusing to build: $($secrets.FullName -join ', ')" }

# ---------------------------------------------------------------- compile
Step "Compiling the installer"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
& $Iscc "/DAppVersion=$Version" "/DStageDir=$Stage" "/O$OutDir" (Join-Path $Here "KuroLadder.iss")
if ($LASTEXITCODE -ne 0) { Fail "ISCC exited with $LASTEXITCODE" }
$exe = Join-Path $OutDir "KuroLadder-Setup-$Version.exe"
if (-not (Test-Path $exe)) { Fail "ISCC finished but $exe is missing" }
$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $exe).Hash.ToLower()
$size = [math]::Round((Get-Item $exe).Length / 1MB, 1)
Step "Done"
Write-Host "$exe  ($size MB)"
Write-Host "SHA-256 $hash"
