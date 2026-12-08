# Codzienna aktualizacja bazy GdzieObejrzę z komputera autora.
# Uruchamiana przez Harmonogram zadań Windows (zadanie „GdzieObejrze - aktualizacja bazy”).
# Pobiera katalog z JustWatch, scala z bazą w index.html, zapisuje commit i wypycha na GitHuba.
# Log: .cache\update.log w repozytorium.

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$cache = Join-Path $repo ".cache"
New-Item -ItemType Directory -Force $cache | Out-Null
$log = Join-Path $cache "update.log"
$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$OutputEncoding = [Text.Encoding]::UTF8

function Write-Log([string]$msg) {
    $line = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    Add-Content -Path $log -Value $line -Encoding utf8
    Write-Output $line
}

function Invoke-Step([string]$name, [scriptblock]$cmd) {
    Write-Log "== $name"
    $out = & $cmd 2>&1 | Out-String
    if ($out.Trim()) { Add-Content -Path $log -Value $out.TrimEnd() -Encoding utf8 }
    if ($LASTEXITCODE -ne 0) { throw "${name}: kod wyjścia $LASTEXITCODE" }
}

try {
    Set-Location $repo
    Write-Log "START aktualizacji bazy"

    # Nie ruszaj repozytorium, jeśli są w nim niezapisane zmiany (np. praca w toku).
    $dirty = git status --porcelain --untracked-files=no
    if ($dirty) { throw "w repozytorium są niezapisane zmiany — pomijam aktualizację:`n$dirty" }

    Invoke-Step "git pull" { git pull --rebase --quiet origin main }
    Invoke-Step "pobranie katalogu z JustWatch" { node scripts/fetch_catalog.mjs }
    Invoke-Step "scalenie z bazą" { python scripts/refresh.py }

    git diff --quiet -- index.html sitemap.xml
    if ($LASTEXITCODE -eq 0) {
        Write-Log "Brak zmian w bazie — nic do wysłania."
    } else {
        $date = Get-Date -Format "yyyy-MM-dd"
        Invoke-Step "commit" { git add index.html sitemap.xml; git commit --quiet -m "Automatyczna aktualizacja bazy ($date)" }
        Invoke-Step "push" { git push --quiet origin main }
        Write-Log "Wysłano aktualizację bazy na GitHuba."
    }
    Write-Log "KONIEC (sukces)"
    exit 0
}
catch {
    Write-Log "BŁĄD: $($_.Exception.Message)"
    # przywróć index.html, jeśli scalenie zostało przerwane w połowie
    git -C $repo checkout -- index.html sitemap.xml 2>$null
    exit 1
}
