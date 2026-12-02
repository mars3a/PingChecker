param(
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$previousRoot = $env:PINGCHECKER_ROOT
$env:PINGCHECKER_ROOT = $repoRoot
Push-Location $repoRoot

try {
    & python -c "import struct, sys; raise SystemExit(0 if sys.version_info >= (3, 11) and struct.calcsize('P') == 8 else 1)"
    if ($LASTEXITCODE -ne 0) {
        throw "The Windows build requires 64-bit Python 3.11 or newer."
    }

    & python -c "import PyInstaller, PySide6, openpyxl"
    if ($LASTEXITCODE -ne 0) {
        throw 'Missing build dependencies. Install with: python -m pip install -e ".[gui,windows-build]"'
    }

    $iscc = $null
    if (-not $SkipInstaller) {
        $command = Get-Command "ISCC.exe" -ErrorAction SilentlyContinue
        if ($command) {
            $iscc = $command.Source
        } else {
            $candidates = @(
                (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
                (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe")
            )
            foreach ($candidate in $candidates) {
                if ($candidate -and (Test-Path $candidate)) {
                    $iscc = $candidate
                    break
                }
            }
        }
        if (-not $iscc) {
            throw "Inno Setup 6 compiler (ISCC.exe) not found. Install it or rerun with -SkipInstaller."
        }
    }

    $guiBuild = @(
        "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", "dist\portable",
        "--workpath", "build\pyinstaller-gui",
        "packaging\pingchecker_gui.spec"
    )
    & python @guiBuild
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller GUI build failed with exit code $LASTEXITCODE."
    }

    $cliBuild = @(
        "-m", "PyInstaller", "--noconfirm", "--clean",
        "--distpath", "dist\portable\PingChecker",
        "--workpath", "build\pyinstaller-cli",
        "packaging\pingchecker_cli.spec"
    )
    & python @cliBuild
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller CLI build failed with exit code $LASTEXITCODE."
    }

    New-Item -ItemType File -Path "dist\portable\PingChecker\.portable" `
        -Force | Out-Null

    if ($SkipInstaller) {
        Write-Host "Portable build created at dist\portable\PingChecker"
        Write-Warning "Installer not built because -SkipInstaller was specified."
        return
    }

    $versionLine = Select-String -Path "pyproject.toml" `
        -Pattern '^\s*version\s*=\s*"([^"]+)"' | Select-Object -First 1
    if (-not $versionLine -or $versionLine.Line -notmatch `
            '^\s*version\s*=\s*"([^"]+)"') {
        throw "Could not read the project version from pyproject.toml."
    }
    $version = $Matches[1]
    & $iscc "/DAppVersion=$version" "packaging\pingchecker.iss"
    if ($LASTEXITCODE -ne 0) {
        throw "Inno Setup build failed with exit code $LASTEXITCODE."
    }

    Write-Host "Portable build created at dist\portable\PingChecker"
    Write-Host "Installer created at dist\installer"
} finally {
    Pop-Location
    if ($null -eq $previousRoot) {
        Remove-Item Env:\PINGCHECKER_ROOT -ErrorAction SilentlyContinue
    } else {
        $env:PINGCHECKER_ROOT = $previousRoot
    }
}
