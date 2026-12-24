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
    & $Python -m PyInstaller --noconfirm --windowed --onefile --runtime-tmpdir '%LOCALAPPDATA%\AutomonsFacetagging\Runtime' --name AutomonsFacetagging --add-data "assets/models;assets/models" --additional-hooks-dir scripts run_automons.py
    Assert-Exit "Packaging"

    $App = Join-Path $Project "dist\AutomonsFacetagging.exe"
    $SmokeDirectory = Join-Path ([System.IO.Path]::GetTempPath()) ("AutomonsSmoke-" + [guid]::NewGuid())
    New-Item -ItemType Directory -Path $SmokeDirectory | Out-Null
    try {
        $Standalone = Join-Path $SmokeDirectory "AutomonsFacetagging.exe"
        Copy-Item -LiteralPath $App -Destination $Standalone
        $Smoke = Start-Process -FilePath $Standalone -WorkingDirectory $SmokeDirectory -ArgumentList "--self-test" -Wait -PassThru
        if ($Smoke.ExitCode -ne 0) {
            throw "Packaged application smoke test failed (exit code $($Smoke.ExitCode))."
        }
    }
    finally {
        Remove-Item -LiteralPath $SmokeDirectory -Recurse -Force
    }
}
finally {
    Pop-Location
}
