<#
Builds the Windows installer for Kuro's AI Ranked System (KuroAIRanked-Setup-<version>.exe).

Usually run by GitHub Actions (.github/workflows/installer.yml) on a Windows runner. To run it on a PC you need:
  1. Inno Setup 6.6 or newer:        winget install JRSoftware.InnoSetup
  2. Any Python 3.12 with pip:       winget install Python.Python.3.12
     (only used to download packages; the installer ships the app's own runtime)
  3. git.
  4. A release folder: an unzipped full release (the one with runtime\pythonw.exe and maps\ in it). The Python
     runtime and the maps come from there (they are not in the repository).

  powershell -NoProfile -ExecutionPolicy Bypass -File installer\build_installer.ps1 -BaseDir "C:\Games\KuroLadder"

The app code is this repository's committed files (no tests, no developer tools). The runtime gets the native
window (Qt, requirements-window.txt) and, if it is not there yet, the Dota replay reader (requirements-dota.txt).
Before compiling, the bundled runtime must import the window, the engine, the StarCraft II bot library and the
replay reader, and open every page module without a screen; otherwise the build stops.

Options: -OutDir <folder>  -Iscc <path to ISCC.exe>  -Python <python.exe>
Output:  installer\Output\KuroAIRanked-Setup-<version>.exe (and its SHA-256 in a .sha256 file next to it).
The staged files are left in installer\build\stage so you can look at exactly what went in.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)][string]$BaseDir,
    [string]$OutDir = "",
    [string]$Iscc = "",
    [string]$Python = ""
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0

$Here = $PSScriptRoot
$Repo = Split-Path -Parent $Here
if (-not $OutDir) { $OutDir = Join-Path $Here "Output" }
$Build = Join-Path $Here "build"
$Stage = Join-Path $Build "stage"
$Extra = Join-Path $Build "extra"

function Step($msg) { Write-Host ""; Write-Host "== $msg" -ForegroundColor Cyan }
function Fail($msg) { Write-Host ""; Write-Host "FAILED: $msg" -ForegroundColor Red; exit 1 }

# ---------------------------------------------------------------- tools
Step "Checking tools"
$BaseDir = (Resolve-Path $BaseDir).Path
if (-not (Test-Path (Join-Path $BaseDir "runtime\pythonw.exe"))) { Fail "$BaseDir has no runtime\pythonw.exe. Point -BaseDir at an unzipped full release." }
if (-not (Test-Path (Join-Path $BaseDir "maps"))) { Write-Host "warning: $BaseDir has no maps folder" -ForegroundColor Yellow }

if (-not $Iscc) {
    foreach ($c in @((Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"), (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
                     (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"))) {
        if ($c -and (Test-Path $c)) { $Iscc = $c; break }
    }
    if (-not $Iscc) { $cmd = Get-Command iscc.exe -ErrorAction SilentlyContinue; if ($cmd) { $Iscc = $cmd.Source } }
}
if (-not $Iscc -or -not (Test-Path $Iscc)) { Fail "Inno Setup's ISCC.exe was not found (winget install JRSoftware.InnoSetup, or pass -Iscc)." }
Write-Host "Inno Setup: $Iscc"

$PyCmd = @()
if ($Python) { $PyCmd = @($Python) }
else {
    foreach ($try in @(@("py", "-3.12"), @("python"))) {
        try {
            $rest = @(); if ($try.Count -gt 1) { $rest = $try[1..($try.Count - 1)] }
            & $try[0] @rest -m pip --version *> $null
            if ($LASTEXITCODE -eq 0) { $PyCmd = $try; break }
        } catch { }
    }
}
if ($PyCmd.Count -eq 0) { Fail "No Python with pip found (winget install Python.Python.3.12, or pass -Python)." }
# a native program writing to stderr (pip notices, Python tracebacks) must not stop the script: exit codes decide
function Invoke-Native {
    param([string]$Exe, [string[]]$ArgList, [switch]$Quiet)
    $prev = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    try {
        if ($Quiet) { & $Exe @ArgList *> $null } else { & $Exe @ArgList 2>&1 | ForEach-Object { "$_" } | Write-Host }
        return $LASTEXITCODE
    } finally { $ErrorActionPreference = $prev }
}
function Invoke-Py {
    $rest = @(); if ($PyCmd.Count -gt 1) { $rest = $PyCmd[1..($PyCmd.Count - 1)] }
    $code = Invoke-Native -Exe $PyCmd[0] -ArgList (@($rest) + @($args))
    if ($code -ne 0) { Fail "python $($args -join ' ') exited with $code" }
}
Write-Host "Python for pip: $($PyCmd -join ' ')"

# ---------------------------------------------------------------- stage
Step "Staging files in $Stage"
if (Test-Path $Build) { Remove-Item -Recurse -Force $Build }
New-Item -ItemType Directory -Force -Path $Stage, $Extra | Out-Null
# the release folder: runtime and maps. Not its app code (the repository's is newer), save data or anything local.
robocopy $BaseDir $Stage /E /XD __pycache__ (Join-Path $BaseDir "app") (Join-Path $BaseDir "data") (Join-Path $BaseDir "update") `
    (Join-Path $BaseDir "installer") (Join-Path $BaseDir ".git") /XF dev.json my_links.json *.kl_new *.pyc app.port app.starting *.bat `
    /NFL /NDL /NJH /NJS /NP | Out-Null
if ($LASTEXITCODE -ge 8) { Fail "robocopy failed ($LASTEXITCODE)" }

$files = (& git -C $Repo ls-files -z app README.txt "KuroLadder.bat" "KuroLadder (show errors).bat") -split "`0"
if ($LASTEXITCODE -ne 0) { Fail "git ls-files failed" }
$n = 0
foreach ($f in $files) {
    if (-not $f) { continue }
    if ($f -match '/tests/' -or $f -like 'app/kuroladder/dota/tools/*' -or $f -like 'app/kuroladder/qt/QT_GUIDE.md') { continue }
    $src = Join-Path $Repo ($f -replace '/', '\')
    $dst = Join-Path $Stage ($f -replace '/', '\')
    New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
    Copy-Item -LiteralPath $src -Destination $dst -Force
    $n++
}
Write-Host "$n app files from the repository"

$coreLine = Select-String -Path (Join-Path $Stage "app\kuroladder\core.py") -Pattern '^VERSION = "([^"]+)"' | Select-Object -First 1
if (-not $coreLine) { Fail "VERSION not found in app\kuroladder\core.py" }
$Version = $coreLine.Matches[0].Groups[1].Value
Write-Host "Version: $Version"

# ---------------------------------------------------------------- packages into the runtime
$Runtime = Join-Path $Stage "runtime"
$PyRt = Join-Path $Runtime "python.exe"
$SitePkgs = Join-Path $Runtime "Lib\site-packages"
New-Item -ItemType Directory -Force -Path $SitePkgs | Out-Null
$RtVer = "$(& $PyRt -B -c "import sys; print('%d.%d' % sys.version_info[:2])")".Trim()
if ($LASTEXITCODE -ne 0 -or -not $RtVer) { Fail "the bundled runtime\python.exe did not run" }
Write-Host "Bundled runtime: Python $RtVer"

Step "Adding the native window (Qt) to the bundled runtime"
Invoke-Py -m pip install --target $SitePkgs --platform win_amd64 --python-version $RtVer --implementation cp --only-binary=:all: `
    --no-deps --no-compile --upgrade --no-warn-script-location -r (Join-Path $Here "requirements-window.txt")
# the old desktop window's packages are not needed any more
foreach ($old in @("webview", "pywebview*", "pythonnet*", "clr_loader*", "proxy_tools*", "bottle*")) {
    Get-ChildItem -Path $SitePkgs -Filter $old -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
}

Step "Dota replay reader"
$gemCode = Invoke-Native -Exe $PyRt -ArgList @("-B", "-c", "import gem") -Quiet
if ($gemCode -eq 0) { Write-Host "already in the runtime" }
else {
    # installed with its dependencies into a separate folder; only packages the runtime does not already have are
    # copied in, so nothing the StarCraft II bot relies on (numpy, scipy...) changes version
    Invoke-Py -m pip install --target $Extra --platform win_amd64 --python-version $RtVer --implementation cp --only-binary=:all: `
        --no-compile --no-warn-script-location -r (Join-Path $Here "requirements-dota.txt")
    # a project the runtime already has (any version, e.g. numpy) is skipped whole: its .dist-info too
    $have = @{}
    foreach ($d in Get-ChildItem -Path $SitePkgs -Directory -Filter *.dist-info) { $have[($d.Name -replace '-[^-]+\.dist-info$', '').ToLower().Replace('-', '_')] = 1 }
    $skipTop = @{}
    foreach ($d in Get-ChildItem -Path $Extra -Directory -Filter *.dist-info) {
        $proj = ($d.Name -replace '-[^-]+\.dist-info$', '').ToLower().Replace('-', '_')
        if ($have.ContainsKey($proj)) {
            $skipTop[$d.Name] = 1
            $tl = Join-Path $d.FullName "top_level.txt"
            if (Test-Path $tl) { foreach ($t in Get-Content $tl) { if ($t) { $skipTop[$t.Trim()] = 1 } } }
            Write-Host "kept the runtime's own $proj"
        }
    }
    $added = 0
    foreach ($it in Get-ChildItem -Path $Extra) {
        if ($it.Name -eq "bin" -or $skipTop.ContainsKey($it.Name) -or $skipTop.ContainsKey($it.BaseName)) { continue }
        $dst = Join-Path $SitePkgs $it.Name
        if (-not (Test-Path $dst)) { Copy-Item -Recurse -LiteralPath $it.FullName -Destination $dst; $added++ }
    }
    Write-Host "$added new packages"
}
$bin = Join-Path $SitePkgs "bin"
if (Test-Path $bin) { Remove-Item -Recurse -Force $bin }

Step "Checking the bundled runtime"
$env:QT_QPA_PLATFORM = "offscreen"
$env:KL_DATA = (Join-Path $Build "check_data")
$check = @"
import sys
sys.path.insert(0, r'$Stage\app')
import PySide6.QtWidgets, PySide6.QtSvg, PySide6.QtNetwork
import kuroladder.server, kuroladder.qt.main, kuroladder.qt.shell
from kuroladder.qt import pages
pages.import_all()
assert not pages.BROKEN, pages.BROKEN
import sc2, gem
from PySide6.QtWidgets import QApplication
app = QApplication([])
from kuroladder.qt import theme
theme.load_fonts()
print('ok: Qt', PySide6.__version__, 'pages', len(pages.ROUTES), 'fonts', theme.DISPLAY, '/', theme.BODY)
"@
$checkFile = Join-Path $Build "check_runtime.py"
Set-Content -Path $checkFile -Value $check -Encoding UTF8
$code = Invoke-Native -Exe $PyRt -ArgList @("-B", $checkFile)
if ($code -ne 0) { Fail "the bundled runtime cannot run the app (see the error above)" }
Remove-Item Env:\QT_QPA_PLATFORM, Env:\KL_DATA

# ---------------------------------------------------------------- tidy and guard
Get-ChildItem -Path $Stage -Recurse -Directory -Filter __pycache__ -ErrorAction SilentlyContinue | Remove-Item -Recurse -Force
$secrets = Get-ChildItem -Path $Stage -Recurse -File -Include dev.json, my_links.json, admin_key*, admin_hash*, *.env -ErrorAction SilentlyContinue
if ($secrets) { Fail "secret files in the stage, refusing to build: $($secrets.FullName -join ', ')" }

# ---------------------------------------------------------------- compile
Step "Compiling the installer"
New-Item -ItemType Directory -Force -Path $OutDir | Out-Null
& $Iscc "/DAppVersion=$Version" "/DStageDir=$Stage" "/O$OutDir" (Join-Path $Here "KuroAIRanked.iss")
if ($LASTEXITCODE -ne 0) { Fail "ISCC exited with $LASTEXITCODE" }
$exe = Join-Path $OutDir "KuroAIRanked-Setup-$Version.exe"
if (-not (Test-Path $exe)) { Fail "ISCC finished but $exe is missing" }
$hash = (Get-FileHash -Algorithm SHA256 -LiteralPath $exe).Hash.ToLower()
Set-Content -Path "$exe.sha256" -Value "$hash  KuroAIRanked-Setup-$Version.exe"
$size = [math]::Round((Get-Item $exe).Length / 1MB, 1)
Step "Done"
Write-Host "$exe  ($size MB)"
Write-Host "SHA-256 $hash"
