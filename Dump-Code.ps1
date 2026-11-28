<#
=====================================================================
 Dump-Code.ps1  --  Flatten a whole project into chunked .txt files
                     so you can paste the code into an AI chat.
=====================================================================

 WHAT IT DOES
   * Walks every folder under -Root (recursively)
   * Skips junk folders: node_modules, .git, .venv, dist, build, __pycache__, etc.
   * Skips binary files (images, zip, fonts, office docs, exe...) by extension
     AND by content sniffing (a NUL byte in the first 4 KB = binary)
   * Skips real secrets (.env, *.pem, *.key, id_rsa...) unless you pass -IncludeSecrets
   * Writes ONE text file per chunk (default <= 180,000 chars each, so each part
     fits comfortably in a single chat message)
   * Writes a _MANIFEST.md listing every file, its size, line count, and which
     part it ended up in - so nothing gets lost and I can see the project layout
   * Each file inside a part is delimited by a big banner with its relative path

 USAGE (run in PowerShell, no admin needed)
   cd $HOME\Downloads
   powershell -ExecutionPolicy Bypass -File .\Dump-Code.ps1

   # custom paths
   powershell -ExecutionPolicy Bypass -File .\Dump-Code.ps1 `
       -Root "C:\Users\LENOVO\Downloads\DengueSense-main\DengueSense-main" `
       -OutDir "C:\Users\LENOVO\Desktop\DengueSense-dump"

   # include line numbers (nice for referring to "line 42")
   powershell -ExecutionPolicy Bypass -File .\Dump-Code.ps1 -IncludeLineNumbers

   # only certain extensions
   powershell -ExecutionPolicy Bypass -File .\Dump-Code.ps1 `
       -IncludeExt .py,.js,.jsx,.ts,.tsx,.html,.css,.json,.md,.yml,.yaml,.txt

   # bigger/smaller chunks, also produce one giant single file
   powershell -ExecutionPolicy Bypass -File .\Dump-Code.ps1 -MaxCharsPerPart 120000 -AllInOne

 THEN
   Open the output folder, and paste part-01-of-NN.txt first, then 02, 03...
   (Paste them in order, and tell me "that's all the parts" when done.)
=====================================================================
#>

[CmdletBinding()]
param(
    # Project folder to dump
    [string]$Root = "C:\Users\LENOVO\Downloads\DengueSense-main\DengueSense-main",

    # Where the .txt parts go
    [string]$OutDir = "$env:USERPROFILE\Desktop\DengueSense-dump",

    # Soft cap on characters per output part (~180k chars is a safe paste size)
    [int]$MaxCharsPerPart = 180000,

    # Prefix every code line with its line number
    [switch]$IncludeLineNumbers,

    # Also export .env / keys / certs (OFF by default for your safety)
    [switch]$IncludeSecrets,

    # Additionally write one single all-in-one file (no chunking)
    [switch]$AllInOne,

    # Extra file extensions to allow (whitelist mode if provided), e.g. .py,.js
    [string[]]$IncludeExt = @(),

    # Extra folder names to skip
    [string[]]$ExcludeDir = @(),

    # Extra extensions to skip
    [string[]]$ExcludeExt = @(),

    # Skip individual files bigger than this (MB). -IncludeExt still overrides.
    [int]$MaxFileMB = 8,

    # Also skip these folder names anywhere in the path (e.g. data,raw,processed)
    [string[]]$ExcludeFolder = @(),

    # Preset for "just the code, no datasets": skips data folders + big JSON/GeoJSON
    [switch]$CodeOnly
)

$ErrorActionPreference = 'Stop'

# ---------------------------------------------------------------- validate
if (-not (Test-Path -LiteralPath $Root)) {
    throw "Root folder not found: $Root"
}
$Root = (Resolve-Path -LiteralPath $Root).Path.TrimEnd('\')
$sep = '=' * 96

if (-not (Test-Path -LiteralPath $OutDir)) {
    New-Item -ItemType Directory -Path $OutDir -Force | Out-Null
}
$OutDir = (Resolve-Path -LiteralPath $OutDir).Path

# ---------------------------------------------------------------- rules
$skipDirs = @(
    'node_modules', 'bower_components', 'jspm_packages',
    '.git', '.hg', '.svn',
    '.venv', 'venv', 'env', 'virtualenv',
    '__pycache__', '.mypy_cache', '.pytest_cache', '.ruff_cache', '.tox',
    'dist', 'build', 'out', 'target', 'bin', 'obj',
    '.next', '.nuxt', '.svelte-kit', '.parcel-cache', '.turbo', '.cache',
    'coverage', '.idea', '.vscode', '.vs', 'htmlcov',
    'migrations_backup', '.terraform', 'Pods', 'DerivedData',
    'Logs', 'Temp'
) + $ExcludeDir
# NOTE: never put 'lib' (or 'Lib') in here. Windows compares names
# case-insensitively, so 'Lib' also matches a plain 'src/lib' folder.

$binaryExt = @(
    '.png', '.jpg', '.jpeg', '.gif', '.bmp', '.ico', '.webp', '.tif', '.tiff', '.psd', '.ai',
    '.svgz', '.heic', '.avif',
    '.mp3', '.wav', '.ogg', '.flac', '.m4a', '.aac', '.wma',
    '.mp4', '.avi', '.mov', '.mkv', '.webm', '.flv', '.wmv',
    '.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.odt', '.ods',
    '.zip', '.rar', '.7z', '.gz', '.tar', '.bz2', '.xz', '.iso',
    '.exe', '.dll', '.so', '.dylib', '.bin', '.dat', '.class', '.pyc', '.pyo',
    '.o', '.a', '.lib', '.pdb', '.obj', '.jar', '.war', '.apk', '.aab', '.ipa',
    '.db', '.sqlite', '.sqlite3', '.mdb',
    '.ttf', '.otf', '.woff', '.woff2', '.eot',
    '.pt', '.pth', '.onnx', '.h5', '.hdf5', '.pkl', '.joblib', '.npy', '.npz', '.safetensors',
    '.ipynb_checkpoints', '.lock', '.map', '.min.js', '.min.css'
) + $ExcludeExt

# accept both  -IncludeExt .py,.js   and   -IncludeExt ".py,.js,.json"
$IncludeExt  = @($IncludeExt  | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$ExcludeExt  = @($ExcludeExt  | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$ExcludeDir  = @($ExcludeDir  | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })

$ExcludeFolder = @($ExcludeFolder | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })

if ($CodeOnly) {
    # datasets / derived data / map geometry are not "code"
    $ExcludeFolder += @('data', 'raw', 'processed', 'datasets', 'fixtures', 'public\data', '.ipynb_checkpoints')
    $ExcludeExt    += @('.geojson', '.topojson', '.ndjson', '.parquet', '.csv', '.tsv')
}

$allowExt = @()
if ($IncludeExt.Count -gt 0) {
    $allowExt = $IncludeExt | ForEach-Object { if ($_ -match '^\.') { $_.ToLower() } else { '.' + $_.ToLower() } }
}

# ---------------------------------------------------------------- helpers
function Test-IsSecret {
    param([string]$Name)
    $n = $Name.ToLower()
    if ($n -match '^\.?env(\.|$)') {
        if ($n -notmatch '\.(example|sample|template|dist|defaults?)$') { return $true }
    }
    if ($n -match '\.(pem|key|pfx|p12|keystore|jks|asc|ppk)$') { return $true }
    if ($n -match '^(id_rsa|id_dsa|id_ecdsa|id_ed25519)(\.pub)?$') { return $true }
    if ($n -match '^(secrets?|credentials?)\.(json|ya?ml|txt|ini|cfg)$') { return $true }
    return $false
}

function Test-IsBinary {
    param([string]$Path)
    try {
        $fs = [System.IO.File]::OpenRead($Path)
        try {
            $buf = New-Object byte[] 4096
            $read = $fs.Read($buf, 0, 4096)
            for ($i = 0; $i -lt $read; $i++) {
                if ($buf[$i] -eq 0) { return $true }
            }
        } finally { $fs.Dispose() }
    } catch { return $true }
    return $false
}

function Read-TextFile {
    param([string]$Path)
    try {
        $t = [System.IO.File]::ReadAllText($Path)          # auto-detects BOM
    } catch {
        try { $t = Get-Content -LiteralPath $Path -Raw -ErrorAction Stop } catch { return $null }
    }
    if ($null -eq $t) { return $null }
    return $t.Replace("`r`n", "`n").Replace("`r", "`n")
}

# ---------------------------------------------------------------- collect
Write-Host ""
Write-Host "Scanning: $Root" -ForegroundColor Cyan

$entries  = New-Object System.Collections.Generic.List[object]
$skipped  = New-Object System.Collections.Generic.List[object]
$allFiles = Get-ChildItem -LiteralPath $Root -Recurse -File -Force -ErrorAction SilentlyContinue

foreach ($f in $allFiles) {

    # skip symlinks / junctions (avoids infinite loops)
    if ($f.Attributes -band [System.IO.FileAttributes]::ReparsePoint) { continue }

    $rel  = $f.FullName.Substring($Root.Length).TrimStart('\', '/')
    $dirs = @()
    if ($rel.Contains('\') -or $rel.Contains('/')) {
        $segs = $rel -split '[\\/]'
        if ($segs.Length -gt 1) { $dirs = $segs[0..($segs.Length - 2)] }
    }
    $inSkipDir = $false
    foreach ($d in $dirs) { if ($skipDirs -contains $d) { $inSkipDir = $true; break } }
    if (-not $inSkipDir) {
        foreach ($d in $dirs) {
            foreach ($ex in $ExcludeFolder) {
                if ($d -eq $ex -or $d -like $ex) { $inSkipDir = $true; break }
            }
            if ($inSkipDir) { break }
        }
    }
    if ($inSkipDir) {
        $skipped.Add([pscustomobject]@{ Path = $rel; Reason = 'excluded folder' })
        continue
    }

    # generated noise: huge, zero analytical value
    $nameL = $f.Name.ToLower()
    if ($nameL -match '^(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|pipfile\.lock|composer\.lock|gemfile\.lock|cargo\.lock|npm-shrinkwrap\.json)$') {
        $skipped.Add([pscustomobject]@{ Path = $rel; Reason = 'lockfile (generated)' })
        continue
    }
    if ($nameL -match '\.(min|bundle)\.(js|css)$') {
        $skipped.Add([pscustomobject]@{ Path = $rel; Reason = 'minified bundle (generated)' })
        continue
    }

    $ext = $f.Extension.ToLower()
    if ($allowExt.Count -gt 0) {
        if ($allowExt -notcontains $ext) {
            $skipped.Add([pscustomobject]@{ Path = $rel; Reason = 'extension not in -IncludeExt' })
            continue
        }
    } elseif ($binaryExt -contains $ext) {
        $skipped.Add([pscustomobject]@{ Path = $rel; Reason = 'binary extension' })
        continue
    }

    if (-not $IncludeSecrets -and (Test-IsSecret -Name $f.Name)) {
        $skipped.Add([pscustomobject]@{ Path = $rel; Reason = 'looks like a secret (use -IncludeSecrets)' })
        continue
    }

    if ($f.Length -eq 0) {
        $skipped.Add([pscustomobject]@{ Path = $rel; Reason = 'empty file' })
        continue
    }

    if ($allowExt.Count -eq 0 -and $f.Length -gt ($MaxFileMB * 1MB)) {
        $skipped.Add([pscustomobject]@{ Path = $rel; Reason = "larger than $MaxFileMB MB" })
        continue
    }

    if (Test-IsBinary -Path $f.FullName) {
        $skipped.Add([pscustomobject]@{ Path = $rel; Reason = 'binary content' })
        continue
    }

    $text = Read-TextFile -Path $f.FullName
    if ($null -eq $text -or $text.Trim().Length -eq 0) {
        $skipped.Add([pscustomobject]@{ Path = $rel; Reason = 'unreadable/blank' })
        continue
    }

    $lineCount = ([regex]::Matches($text, "`n")).Count + 1

    if ($IncludeLineNumbers) {
        $sb = New-Object System.Text.StringBuilder
        $w  = ([string]$lineCount).Length
        $i  = 0
        foreach ($ln in $text.Split("`n")) {
            $i++
            [void]$sb.Append($i.ToString().PadLeft($w)).Append(' | ').AppendLine($ln)
        }
        $text = $sb.ToString()
    }

    $extDisplay = if ($ext) { $ext.TrimStart('.').ToUpper() } else { 'noext' }

    $block = New-Object System.Text.StringBuilder
    [void]$block.AppendLine($sep)
    [void]$block.AppendLine("# FILE : $($rel.Replace('\','/'))")
    [void]$block.AppendLine("# TYPE : $extDisplay   |   LINES: $lineCount   |   BYTES: $($f.Length)")
    [void]$block.AppendLine($sep)
    [void]$block.AppendLine($text.TrimEnd("`n"))
    [void]$block.AppendLine("")

    $entries.Add([pscustomobject]@{
        Path      = $rel.Replace('\','/')
        Ext       = $extDisplay
        Lines     = $lineCount
        Bytes     = $f.Length
        Block     = $block.ToString()
        Part      = 0
    })
}

# ---- split any single file that is bigger than one part -----------------
# (rare, but e.g. a 400 KB JSON blob must not blow past the paste limit)
$expanded = New-Object System.Collections.Generic.List[object]
foreach ($e in $entries) {
    if ($e.Block.Length -le $MaxCharsPerPart) { $expanded.Add($e); continue }

    $lines   = $e.Block -split "`n"
    $banner  = $sep + "`n# FILE : $($e.Path)  [continued]" + "`n" + $sep + "`n"
    $pieces  = New-Object System.Collections.Generic.List[string]
    $cur     = New-Object System.Text.StringBuilder
    foreach ($ln in $lines) {
        if (($cur.Length + $ln.Length + 1) -gt ($MaxCharsPerPart - $banner.Length) -and $cur.Length -gt 0) {
            $pieces.Add($cur.ToString()); $cur = New-Object System.Text.StringBuilder
        }
        [void]$cur.AppendLine($ln)
    }
    if ($cur.Length -gt 0) { $pieces.Add($cur.ToString()) }

    $total = $pieces.Count
    for ($i = 0; $i -lt $total; $i++) {
        $expanded.Add([pscustomobject]@{
            Path  = "$($e.Path)  [part $($i+1)/$total]"
            Ext   = $e.Ext
            Lines = $e.Lines
            Bytes = $e.Bytes
            Block = $banner + $pieces[$i] + "`n"
            Part  = 0
        })
    }
}
$entries = $expanded

if ($entries.Count -eq 0) {
    Write-Warning "No text/code files found under $Root"
    # still leave a breadcrumb so you can see WHY everything was rejected
    $dbg = New-Object System.Text.StringBuilder
    [void]$dbg.AppendLine("# Nothing to dump")
    [void]$dbg.AppendLine("")
    [void]$dbg.AppendLine("- **Root:** ``$Root``")
    [void]$dbg.AppendLine("- **MaxFileMB:** $MaxFileMB")
    [void]$dbg.AppendLine("- **IncludeExt:** $(if ($allowExt.Count) { $allowExt -join ', ' } else { '(none - all text files allowed)' })")
    [void]$dbg.AppendLine("")
    [void]$dbg.AppendLine("## Rejected")
    [void]$dbg.AppendLine("")
    [void]$dbg.AppendLine("| Path | Reason |")
    [void]$dbg.AppendLine("|---|---|")
    foreach ($s2 in ($skipped | Select-Object -First 200)) {
        [void]$dbg.AppendLine("| ``$($s2.Path)`` | $($s2.Reason) |")
    }
    $dbgPath = Join-Path $OutDir '_MANIFEST.md'
    [System.IO.File]::WriteAllText($dbgPath, $dbg.ToString(), (New-Object System.Text.UTF8Encoding($false)))
    Write-Host ("  See {0} for the reason each file was skipped." -f $dbgPath) -ForegroundColor Yellow
    return
}

# ---------------------------------------------------------------- chunk
Write-Host ("Found {0} code/text files. Building parts..." -f $entries.Count) -ForegroundColor Cyan

# sort alphabetically so related files (backend/, frontend/, ...) stay together
$sorted = @($entries | Sort-Object @{ Expression = { $_.Path.ToLower() } })

$bodies    = New-Object System.Collections.Generic.List[string]
$partInfo  = New-Object System.Collections.Generic.List[object]
$partFiles = New-Object System.Collections.Generic.List[object]
$current   = New-Object System.Text.StringBuilder
$curList   = New-Object System.Collections.Generic.List[object]

$flush = {
    if ($curList.Count -gt 0) {
        $num = $partInfo.Count + 1
        foreach ($x in $curList) { $x.Part = $num }
        $partInfo.Add([pscustomobject]@{ Files = @($curList | ForEach-Object { $_.Path }) })
        $bodies.Add($current.ToString())
    }
}

foreach ($e in $sorted) {
    $b = $e.Block
    if ($current.Length -gt 0 -and ($current.Length + $b.Length) -gt $MaxCharsPerPart) {
        . $flush
        $current = New-Object System.Text.StringBuilder
        $curList = New-Object System.Collections.Generic.List[object]
    }
    [void]$current.Append($b)
    $curList.Add($e)
}
. $flush

$totalParts = $bodies.Count
$totalChars = 0
foreach ($b in $bodies) { $totalChars += $b.Length }

# ---------------------------------------------------------------- write
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
$stamp     = Get-Date -Format 'yyyy-MM-dd HH:mm'
$partPaths = @()

for ($i = 0; $i -lt $totalParts; $i++) {
    $n     = $i + 1
    $files = $partInfo[$i].Files
    $hdr = New-Object System.Text.StringBuilder
    [void]$hdr.AppendLine($sep)
    [void]$hdr.AppendLine("PROJECT DUMP  --  PART $n OF $totalParts")
    [void]$hdr.AppendLine("ROOT      : $Root")
    [void]$hdr.AppendLine("GENERATED : $stamp")
    [void]$hdr.AppendLine("CONTENTS  : $($files.Count) file(s)")
    foreach ($fp in $files) { [void]$hdr.AppendLine("            - $fp") }
    [void]$hdr.AppendLine($sep)
    [void]$hdr.AppendLine("")

    $name = "part-{0:d2}-of-{1:d2}.txt" -f $n, $totalParts
    $full = Join-Path $OutDir $name
    [System.IO.File]::WriteAllText($full, $hdr.ToString() + $bodies[$i], $utf8NoBom)
    $partPaths += $full
}

# optional all-in-one
$allInOnePath = $null
if ($AllInOne) {
    $sb = New-Object System.Text.StringBuilder
    [void]$sb.AppendLine($sep)
    [void]$sb.AppendLine("PROJECT DUMP  --  COMPLETE (single file)")
    [void]$sb.AppendLine("ROOT      : $Root")
    [void]$sb.AppendLine("GENERATED : $stamp")
    [void]$sb.AppendLine("FILES     : $($entries.Count)")
    [void]$sb.AppendLine($sep)
    [void]$sb.AppendLine("")
    foreach ($b in $bodies) { [void]$sb.Append($b) }
    $allInOnePath = Join-Path $OutDir 'all-in-one.txt'
    [System.IO.File]::WriteAllText($allInOnePath, $sb.ToString(), $utf8NoBom)
}

# ---------------------------------------------------------------- manifest
$man = New-Object System.Text.StringBuilder
[void]$man.AppendLine("# Project dump manifest")
[void]$man.AppendLine("")
[void]$man.AppendLine("- **Root:** ``$Root``")
[void]$man.AppendLine("- **Generated:** $stamp")
[void]$man.AppendLine("- **Files included:** $($entries.Count)")
[void]$man.AppendLine("- **Parts:** $totalParts")
[void]$man.AppendLine("- **Total characters:** $totalChars  (~$( [math]::Round($totalChars / 4) ) tokens, rough)")
[void]$man.AppendLine("")
[void]$man.AppendLine("## Parts")
[void]$man.AppendLine("")
[void]$man.AppendLine("| Part | File | Files inside |")
[void]$man.AppendLine("|---|---|---|")
for ($i = 0; $i -lt $totalParts; $i++) {
    $n       = $i + 1
    $partName = "part-{0:d2}-of-{1:d2}.txt" -f $n, $totalParts
    $row      = "| $n | ``$partName`` | $($partInfo[$i].Files.Count) |"
    [void]$man.AppendLine($row)
}
[void]$man.AppendLine("")
[void]$man.AppendLine("## Files included")
[void]$man.AppendLine("")
[void]$man.AppendLine("| # | Path | Type | Lines | Bytes | Part |")
[void]$man.AppendLine("|---|---|---|---|---|---|")
$k = 0
foreach ($e in ($entries | Sort-Object Path)) {
    $k++
    [void]$man.AppendLine("| $k | ``$($e.Path)`` | $($e.Ext) | $($e.Lines) | $($e.Bytes) | $($e.Part) |")
}
[void]$man.AppendLine("")
[void]$man.AppendLine("## Skipped")
[void]$man.AppendLine("")
if ($skipped.Count -eq 0) {
    [void]$man.AppendLine("_Nothing skipped._")
} else {
    [void]$man.AppendLine("| Path | Reason |")
    [void]$man.AppendLine("|---|---|")
    foreach ($s in ($skipped | Sort-Object Path)) {
        [void]$man.AppendLine("| ``$($s.Path)`` | $($s.Reason) |")
    }
}
$manPath = Join-Path $OutDir '_MANIFEST.md'
[System.IO.File]::WriteAllText($manPath, $man.ToString(), $utf8NoBom)

# ---------------------------------------------------------------- console
Write-Host ""
Write-Host "DONE" -ForegroundColor Green
Write-Host ("  Files included : {0}" -f $entries.Count)
Write-Host ("  Files skipped  : {0}  (see _MANIFEST.md for the reason each one was skipped)" -f $skipped.Count)
Write-Host ("  Parts written  : {0}" -f $totalParts)
Write-Host ("  Total chars    : {0}  (~{1} tokens, rough)" -f $totalChars, [math]::Round($totalChars / 4))
Write-Host ("  Output folder  : {0}" -f $OutDir)
Write-Host ""
Write-Host "  Part files:" -ForegroundColor Cyan
foreach ($p in $partPaths) { Write-Host ("    {0}  ({1:N1} KB)" -f (Split-Path $p -Leaf), ((Get-Item $p).Length / 1KB)) }
if ($allInOnePath) { Write-Host ("    all-in-one.txt  ({0:N1} KB)" -f ((Get-Item $allInOnePath).Length / 1KB)) }
Write-Host ("    _MANIFEST.md") -ForegroundColor Cyan
Write-Host ""
Write-Host "Next: open the folder, paste part-01 first, then 02, 03 ... in order." -ForegroundColor Yellow

# open the folder in Explorer
try { Start-Process explorer.exe -ArgumentList "`"$OutDir`"" } catch { }
