# Build the Money Tracker Android APK.
#
# Encapsulates the toolchain environment so you can rebuild with one command:
#     .\build_apk.ps1            # build only
#     .\build_apk.ps1 -Install   # build, then install to a USB-connected phone
#
# Requires the one-time toolchain set up under C:\dev (JDK 17, Android SDK) and
# flet's managed Flutter (installed on first `flet build apk`).

param([switch]$Install)

$ErrorActionPreference = 'Stop'

# --- Toolchain environment ---------------------------------------------------
$env:PYTHONUTF8        = '1'                              # avoid cp1252 spinner crash
$env:PYTHONIOENCODING  = 'utf-8'
$env:JAVA_HOME         = 'C:\dev\jdk17\jdk-17.0.19+10'    # JDK 17 for Gradle (not system JDK 25)
$env:ANDROID_HOME      = 'C:\dev\android-sdk'
$env:ANDROID_SDK_ROOT  = 'C:\dev\android-sdk'
$env:Path              = 'C:\dev\android-sdk\platform-tools;' + $env:Path

$project = $PSScriptRoot
$flet    = Join-Path $project '.venv\Scripts\flet.exe'
$adb     = 'C:\dev\android-sdk\platform-tools\adb.exe'
$apk     = Join-Path $project 'build\apk\money-tracker.apk'

# A file of "y" answers, in case flet prompts to (re)install its pinned Flutter.
$yes = Join-Path $env:TEMP 'flet_yes.txt'
Set-Content -Path $yes -Value ((1..100 | ForEach-Object { 'y' }) -join "`r`n") -Encoding ascii

Write-Host "Building APK... (first build of a new Flutter version is slow)" -ForegroundColor Cyan
cmd /c "`"$flet`" build apk --verbose < `"$yes`""
if ($LASTEXITCODE -ne 0) { throw "flet build failed (exit $LASTEXITCODE)" }

if (-not (Test-Path $apk)) { throw "Build reported success but APK not found at $apk" }
$mb = [math]::Round((Get-Item $apk).Length / 1MB, 1)
Write-Host "Built $apk ($mb MB)" -ForegroundColor Green

if ($Install) {
    $devices = & $adb devices | Select-String -Pattern '\tdevice$'
    if (-not $devices) {
        Write-Warning "No phone detected via adb. Enable USB debugging and reconnect."
        return
    }
    Write-Host "Installing to phone..." -ForegroundColor Cyan
    & $adb install -r $apk
}
