param(
    [string]$PythonExe = "$PSScriptRoot\.local\python\tools\python.exe",
    [ValidatePattern('\Av[0-9]+\.[0-9]+\.[0-9]+\z')]
    [string]$VersionFolder
)

$ErrorActionPreference = 'Stop'
$engineName = 'stockfish-windows-x86-64-universal.exe'
$release = Join-Path $PSScriptRoot 'engine\stockfish-19\stockfish'
$dist = Join-Path $PSScriptRoot 'dist'
$distPath = if ($VersionFolder) { Join-Path $dist $VersionFolder } else { $dist }
$output = Join-Path $distPath 'ChessReview'
$webAssets = Join-Path $PSScriptRoot 'web'
$openingAssets = Join-Path $PSScriptRoot 'chess_review\data'

if (!(Test-Path -LiteralPath $PythonExe -PathType Leaf)) {
    throw 'Python fehlt. Installiere requirements.txt und gib den Pfad zu python.exe mit -PythonExe an.'
}
if (!(Test-Path -LiteralPath (Join-Path $release $engineName) -PathType Leaf)) {
    throw 'Stockfish 19 fehlt. Entpacke das offizielle Windows-x64-Archiv in engine\stockfish-19.'
}
foreach ($path in @($dist, $distPath, $output, (Join-Path $PSScriptRoot '.local'),
                    (Join-Path $PSScriptRoot '.local\build'))) {
    $existing = Get-Item -LiteralPath $path -ErrorAction SilentlyContinue
    if ($existing -and ($existing.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Build-Ausgabe darf kein Verweis auf ein anderes Verzeichnis sein: $path"
    }
}

Push-Location $PSScriptRoot
try {
    & $PythonExe scripts/make_pieces.py
    if ($LASTEXITCODE -ne 0) {
        throw "Die Brettfiguren konnten nicht erzeugt werden."
    }
    & $PythonExe -m PyInstaller --noconfirm --onedir --windowed --name ChessReview --distpath $distPath --workpath .local/build --specpath .local/build --add-data "${webAssets}:web" --add-data "${openingAssets}:chess_review/data" app.py
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller ist mit Code $LASTEXITCODE fehlgeschlagen."
    }

    $engineOut = Join-Path $output 'engine'
    New-Item -ItemType Directory -Path $engineOut -Force | Out-Null
    foreach ($file in @($engineName, 'AUTHORS', 'Copying.txt', 'README.md')) {
        Copy-Item -LiteralPath (Join-Path $release $file) -Destination $engineOut
    }
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'README.md') -Destination $output
    Write-Output "Portable App: $output\ChessReview.exe"
}
finally {
    Pop-Location
}
