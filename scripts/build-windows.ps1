param(
    [Parameter(Mandatory = $true)]
    [string]$Wheelhouse
)

$ErrorActionPreference = "Stop"
$Wheelhouse = (Resolve-Path $Wheelhouse).Path
$Project = Split-Path -Parent $PSScriptRoot

function Assert-Exit([string]$Step) {
    if ($LASTEXITCODE -ne 0) {
        throw "$Step failed (exit code $LASTEXITCODE)."
    }
}

Push-Location $Project
try {
    py -3.12 scripts/verify_assets.py
    Assert-Exit "Model verification"

    py -3.12 -m venv .venv
    Assert-Exit "Build environment"
    $Python = Join-Path $Project ".venv\Scripts\python.exe"
    & $Python -m pip --isolated --disable-pip-version-check install --no-index --find-links $Wheelhouse -r requirements.txt "PyInstaller>=6.12,<7"
    Assert-Exit "Installation from the local wheelhouse"

    & $Python -m unittest discover -s tests -v
    Assert-Exit "Tests"
    & $Python -m PyInstaller --noconfirm --windowed --onedir --name AutomonsFacetagging --add-data "assets/models;assets/models" --additional-hooks-dir scripts run_automons.py
    Assert-Exit "Packaging"

    $App = Join-Path $Project "dist\AutomonsFacetagging\AutomonsFacetagging.exe"
    $Smoke = Start-Process -FilePath $App -ArgumentList "--self-test" -Wait -PassThru
    if ($Smoke.ExitCode -ne 0) {
        throw "Packaged application smoke test failed (exit code $($Smoke.ExitCode))."
    }
    Copy-Item README.md dist\AutomonsFacetagging\README.md
    Compress-Archive -Path dist\AutomonsFacetagging -DestinationPath dist\AutomonsFacetagging-Windows-x64.zip -Force
}
finally {
    Pop-Location
}
