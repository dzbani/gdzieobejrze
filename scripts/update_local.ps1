# Codzienna aktualizacja bazy GdzieObejrzę z komputera autora.
# Uruchamiana przez Harmonogram zadań Windows (zadanie „GdzieObejrze - aktualizacja bazy”).
# Pobiera katalog z JustWatch, scala z bazą w index.html, zapisuje commit i wypycha na GitHuba.
# Log: .cache\update.log w repozytorium. Po każdym uruchomieniu: dymek w Windows (scripts\notify.ps1).

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
$cache = Join-Path $repo ".cache"
New-Item -ItemType Directory -Force $cache | Out-Null
$log = Join-Path $cache "update.log"
$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$OutputEncoding = [Text.Encoding]::UTF8
. (Join-Path $PSScriptRoot "notify.ps1")
$script:lastOut = ""
# dopiero po sprawdzeniu, że repozytorium jest czyste, wolno przy błędzie cofać pliki
$mayRestore = $false
$genDirs = @()

function Write-Log([string]$msg) {
    $line = "{0}  {1}" -f (Get-Date -Format "yyyy-MM-dd HH:mm:ss"), $msg
    Add-Content -Path $log -Value $line -Encoding utf8
    Write-Output $line
}

function Invoke-Step([string]$name, [scriptblock]$cmd) {
    Write-Log "== $name"
    $out = & $cmd 2>&1 | Out-String
    $script:lastOut = $out
    if ($out.Trim()) { Add-Content -Path $log -Value $out.TrimEnd() -Encoding utf8 }
    if ($LASTEXITCODE -ne 0) { throw "${name}: kod wyjścia $LASTEXITCODE" }
}

# push z ponowieniami: tuż po wybudzeniu komputera sieć bywa jeszcze niedostępna
function Invoke-Push {
    $waits = 15, 30, 60, 120
    for ($try = 0; ; $try++) {
        try { Invoke-Step "push" { git push --quiet origin main }; return }
        catch {
            if ($try -ge $waits.Count) { throw }
            Write-Log "Push nieudany (próba $($try + 1) z $($waits.Count + 1)), ponawiam za $($waits[$try]) s."
            Start-Sleep -Seconds $waits[$try]
        }
    }
}

try {
    Set-Location $repo
    Write-Log "START aktualizacji bazy"

    # Nie ruszaj repozytorium, jeśli są w nim niezapisane zmiany (np. praca w toku).
    $dirty = git status --porcelain --untracked-files=no
    if ($dirty) { throw "w repozytorium są niezapisane zmiany — pomijam aktualizację:`n$dirty" }
    $mayRestore = $true

    Invoke-Step "git pull" { git pull --rebase --quiet origin main }
    Invoke-Step "pobranie katalogu z JustWatch" { node scripts/fetch_catalog.mjs }
    Invoke-Step "TOP 10 platform z API (Streaming Availability)" { python scripts/fetch_top_api.py }
    Invoke-Step "scalenie z bazą" { python scripts/refresh.py }
    # krótkie podsumowanie do powiadomienia
    $o = $script:lastOut
    $num = { param($re) $m = [regex]::Match($o, $re, "Multiline"); if ($m.Success) { $m.Groups[1].Value } else { "?" } }
    $summary = "Tytułów: $(& $num '^było: \d+ -> jest: (\d+)') · nowe: $(& $num '^nowe: (\d+)') · usunięte: $(& $num '^usunięte: (\d+)') · zmiany platform: $(& $num '^zmiany platform: (\d+)') · zmiany ocen: $(& $num '^zmiany ocen: (\d+)')"
    $newTitles = [regex]::Match($o, '^nowe: \d+ \[(.*)\]\s*$', "Multiline").Groups[1].Value

    git diff --quiet -- index.html sitemap.xml data.json people.json
    $dbChanged = ($LASTEXITCODE -ne 0)
    if ($dbChanged) {
        Invoke-Step "strony katalogu (SEO)" { python scripts/gen_pages.py }
    }
    if (Test-Path scripts/generated_dirs.json) { $genDirs = @(Get-Content scripts/generated_dirs.json -Raw | ConvertFrom-Json) }
    $paths = @("index.html", "data.json", "people.json", "sitemap.xml", "scripts/generated_dirs.json", "scripts/title_pages.json") + $genDirs
    if (-not $dbChanged) {
        # commit z wcześniejszego biegu, którego nie udało się wysłać; tylko gdy czekają same
        # automatyczne aktualizacje — ręcznych commitów skrypt sam nie publikuje
        $pending = @(git log --format=%s origin/main..HEAD)
        $manual = @($pending | Where-Object { $_ -notlike "Automatyczna aktualizacja bazy*" })
        if ($pending.Count -and -not $manual.Count) {
            Write-Log "Brak zmian w bazie, ale czekają niewysłane aktualizacje: $($pending.Count)."
            Invoke-Push
            Write-Log "Wysłano zaległą aktualizację bazy na GitHuba."
            $title = "wysłano zaległą aktualizację"
        } else {
            Write-Log "Brak zmian w bazie — nic do wysłania."
            $title = "aktualizacja bez zmian"
        }
    } else {
        $date = Get-Date -Format "yyyy-MM-dd"
        # git bywa chwilowo odmawiający zapisu obiektów („Permission denied”) — dodajemy po jednej ścieżce, z ponowieniami
        Invoke-Step "commit" {
            foreach ($p in $paths) {
                $added = $false
                for ($try = 0; $try -lt 6 -and -not $added; $try++) {
                    git add -A -- $p 2>$null
                    if ($LASTEXITCODE -eq 0) { $added = $true } else { Start-Sleep -Seconds 3 }
                }
                if (-not $added) { throw "git add nie powiodło się dla $p" }
            }
            git commit --quiet -m "Automatyczna aktualizacja bazy ($date)"
        }
        Invoke-Push
        Write-Log "Wysłano aktualizację bazy na GitHuba."
        $title = "baza zaktualizowana"
    }
    Write-Log "KONIEC (sukces)"
    $body = "$(Get-Date -Format 'd.MM HH:mm') — $summary"
    # przypomnienie, gdy ręczne rankingi TOP 10 się starzeją (ważne 8 dni)
    try {
        $man = Get-Content (Join-Path $repo "top_reczny.json") -Raw -Encoding utf8 | ConvertFrom-Json
        $dates = @()
        foreach ($pl in $man.PSObject.Properties) {
            if ($pl.Name.StartsWith("_")) { continue }
            foreach ($f in $pl.Value.PSObject.Properties) { if ($f.Name -like "data*") { $dates += [datetime]$f.Value } }
        }
        if ($dates.Count) {
            $age = [int]((Get-Date).Date - ($dates | Sort-Object | Select-Object -First 1).Date).TotalDays
            if ($age -ge 6) { $body += "`nRankingi TOP 10 mają do $age dni (wygasają po 8) — uruchom: python scripts\wklej_ranking.py" }
        }
    } catch { Write-Log "Przypomnienie o rankingach: $($_.Exception.Message)" }
    if ($newTitles) { $body += "`nNowe: $newTitles" }
    Write-Log ("Powiadomienie: " + (Send-UpdateNotice $title $body))
    exit 0
}
catch {
    Write-Log "BŁĄD: $($_.Exception.Message)"
    $msgErr = "$(Get-Date -Format 'd.MM HH:mm') — $($_.Exception.Message)`nSzczegóły: .cache\update.log w repozytorium."
    Write-Log ("Powiadomienie: " + (Send-UpdateNotice "BŁĄD aktualizacji bazy" $msgErr))
    # przywróć pliki, jeśli aktualizacja została przerwana w połowie — nigdy przy cudzych, niezapisanych zmianach
    if ($mayRestore) {
        git -C $repo checkout -- index.html data.json people.json sitemap.xml scripts/generated_dirs.json scripts/title_pages.json 2>$null
        # lista katalogów czytana tu na nowo: błąd mógł wystąpić przed jej wczytaniem
        $listFile = Join-Path $repo "scripts\generated_dirs.json"
        if (Test-Path $listFile) { $genDirs = @(Get-Content $listFile -Raw | ConvertFrom-Json) }
        foreach ($d in $genDirs) { git -C $repo checkout -- $d 2>$null; git -C $repo clean -fdq -- $d 2>$null }
    }
    exit 1
}
