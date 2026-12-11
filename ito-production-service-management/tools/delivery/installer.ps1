# --- Installation (Windows PowerShell 5.1 ou PowerShell 7) -----------------------------------------------
# Variables fournies par le bloc : $SnowTmp, $SnowDelivery, $SnowBase, $SnowParts, $SnowPayloadSha.
# Tout le script est un seul bloc : colle dans la console, il s'arrete net a la premiere erreur (sinon les lignes
# suivantes s'executeraient quand meme).
& {
Add-Type -AssemblyName System.IO.Compression
# Ou installer : section commune a toutes les applications du kit. Un dossier local, jamais un lecteur reseau :
# Documents est souvent redirige vers un partage, et Python y est lent, parfois impossible (l'environnement .venv casse).
function Test-LocalPath([string]$Path) {
    if ([string]::IsNullOrWhiteSpace($Path)) { return $false }
    if ($Path.StartsWith('\\')) { return $false }                 # chemin \\serveur\partage
    $root = [IO.Path]::GetPathRoot($Path)
    if (-not $root) { return $false }
    $drive = Get-PSDrive -Name $root.Substring(0, 1) -ErrorAction SilentlyContinue
    if ($drive -and $drive.DisplayRoot -and $drive.DisplayRoot.StartsWith('\\')) { return $false }  # lecteur mappe
    return $true
}
# Ou vit vraiment le poste. Le profil lui-meme peut etre redirige sur un partage : on prend alors le premier
# dossier local qui existe, en remontant depuis AppData\Local, puis C:\Users\<identifiant>.
function Get-LocalHome {
    $candidats = @()
    if ($env:USERPROFILE) { $candidats += $env:USERPROFILE }
    if ($env:LOCALAPPDATA) {
        $profil = Split-Path -Parent (Split-Path -Parent $env:LOCALAPPDATA)   # ...\AppData\Local -> le profil
        if ($profil) { $candidats += $profil }
        $candidats += $env:LOCALAPPDATA
    }
    if ($env:SystemDrive -and $env:USERNAME) { $candidats += (Join-Path (Join-Path $env:SystemDrive 'Users') $env:USERNAME) }
    if ($env:USERNAME) { $candidats += (Join-Path 'C:\Users' $env:USERNAME) }
    $candidats += 'C:\Users\Public'
    foreach ($d in $candidats) {
        if ((Test-LocalPath $d) -and (Test-Path -LiteralPath $d)) { return $d }
    }
    return $null
}
$TargetNote = ''
$Maison = Get-LocalHome
$Local = if ($Maison) { Join-Path $Maison 'ito-production-service-management' } else { $null }
$Ancien = $null
if ($Target) { $Target = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($Target) }
if (-not $Target) {
    if (-not $Local) {
        Remove-Item -Recurse -Force $SnowTmp -ErrorAction SilentlyContinue
        throw ("Aucun dossier local trouve sur ce poste (USERPROFILE : {0}). Taper `$Target = 'C:\Users\<toi>\ito-production-service-management' puis recoller les blocs." -f $env:USERPROFILE)
    }
    $Target = $Local
    $Ancien = Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'ito-production-service-management'  # ancien defaut de certaines applications
} elseif (-not (Test-LocalPath $Target)) {
    if (-not $Local) {
        Remove-Item -Recurse -Force $SnowTmp -ErrorAction SilentlyContinue
        throw "Installation refusee : $Target est sur un lecteur reseau et aucun dossier local n'a ete trouve. Rien n'a ete ecrit."
    }
    $Ancien = $Target
    $Target = $Local
}
# Une installation trouvee dans Documents ou sur le reseau est recopiee une fois dans le dossier local, sans .venv (que
# Python recree) ; l'ancien dossier n'est pas touche, a supprimer a la main une fois l'application verifiee.
function Test-Installed([string]$Dir) { (Test-Path -LiteralPath (Join-Path $Dir '.iaprojecthub')) -or (Test-Path -LiteralPath (Join-Path $Dir '.caravelio')) }
if ($Ancien -and ($Ancien -ne $Target) -and (Test-Installed $Ancien) -and -not (Test-Installed $Target)) {
    Write-Host ("Recopie de {0} vers le dossier local {1} (sans .venv)" -f $Ancien, $Target) -ForegroundColor Cyan
    New-Item -ItemType Directory -Force -Path $Target | Out-Null
    Get-ChildItem -LiteralPath $Ancien -Force | Where-Object { $_.Name -ne '.venv' } |
        ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination $Target -Recurse -Force }
    $TargetNote = "Recopie en local depuis $Ancien : l'ancien dossier peut etre supprime une fois l'application verifiee."
}
$sha = [Security.Cryptography.SHA256]::Create()
function Get-Hex([byte[]]$Bytes) { ([BitConverter]::ToString($sha.ComputeHash($Bytes))).Replace('-', '').ToLowerInvariant() }

# 1. Reassembler les blocs et verifier qu'aucun collage n'est tronque
$sb = New-Object Text.StringBuilder
for ($i = 1; $i -le $SnowParts; $i++) {
    $part = Join-Path $SnowTmp ("part{0}.txt" -f $i)
    if (-not (Test-Path -LiteralPath $part)) { throw "Le bloc $i sur $SnowParts n'a pas ete colle. Colle-le puis recolle ce dernier bloc." }
    [void]$sb.Append([IO.File]::ReadAllText($part))
}
$b64 = $sb.ToString() -replace '\s', ''
if ((Get-Hex ([Text.Encoding]::ASCII.GetBytes($b64))) -ne $SnowPayloadSha) {
    throw "Contenu incomplet ou modifie pendant le copier-coller : rien n'a ete ecrit. Recolle tous les blocs."
}
$zip = New-Object IO.Compression.ZipArchive((New-Object IO.MemoryStream(, [Convert]::FromBase64String($b64))), [IO.Compression.ZipArchiveMode]::Read)
function Read-Entry($Entry) { $ms = New-Object IO.MemoryStream; $s = $Entry.Open(); $s.CopyTo($ms); $s.Dispose(); , $ms.ToArray() }
$utf8 = New-Object Text.UTF8Encoding($false)
$manifest = $utf8.GetString((Read-Entry $zip.GetEntry('.iaprojecthub/manifest.json'))) | ConvertFrom-Json

# 2. Etat de la livraison precedente sur ce poste
# Poste installe avant le 25/09/2026 : le suivi des livraisons s'appelait .caravelio, il est renomme une fois
$oldTrack = Join-Path $Target '.caravelio'
if ((Test-Path -LiteralPath $oldTrack) -and -not (Test-Path -LiteralPath (Join-Path $Target '.iaprojecthub'))) {
    Rename-Item -LiteralPath $oldTrack -NewName '.iaprojecthub'
}
try { [void][IO.Directory]::CreateDirectory((Join-Path $Target '.iaprojecthub')) }
catch { throw ("Impossible de creer le dossier {0} : {1} Choisir un dossier local : `$Target = `"{2}`" puis recoller les blocs." -f $Target, $_.Exception.Message, (Join-Path $env:USERPROFILE 'ito-production-service-management')) }
$statePath = Join-Path (Join-Path $Target '.iaprojecthub') 'state.json'
$state = @{}; $installed = $null
if (Test-Path -LiteralPath $statePath) {
    $saved = [IO.File]::ReadAllText($statePath) | ConvertFrom-Json
    $installed = [int]$saved.delivery
    foreach ($p in $saved.files.PSObject.Properties) { $state[$p.Name] = $p.Value }
}
if ($null -ne $SnowBase -and $installed -eq $SnowDelivery) {
    Remove-Item -Recurse -Force $SnowTmp
    Write-Host ("ito-production-service-management : la livraison {0} est deja installee dans {1}, rien a faire." -f $SnowDelivery, $Target) -ForegroundColor Green
    Remove-Variable -Name Target -Scope 1 -ErrorAction SilentlyContinue
    return
}
if ($null -ne $SnowBase -and $installed -ne $SnowBase) {
    throw ("Cette mise a jour s'applique sur la livraison {0}, or ce poste a la livraison {1}. Sur la page, prendre dans Livraison ratee la mise a jour depuis la livraison {1}, sinon coller la livraison complete." -f $SnowBase, $(if ($null -eq $installed) { 'aucune' } else { $installed }))
}

# 3. Valeurs BNP (valeurs-bnp.psd1 a la racine du depot, jamais livre)
$values = @{}
$valuesPath = Join-Path $Target 'valeurs-bnp.psd1'
if (Test-Path -LiteralPath $valuesPath) { $values = Import-PowerShellDataFile $valuesPath }
$textFiles = @{}; foreach ($t in $manifest.text_files) { $textFiles[$t] = $true }
$missingKeys = @{}
function Convert-Content([string]$Path, [byte[]]$Bytes) {
    if (-not $textFiles.ContainsKey($Path)) { return , $Bytes }
    $text = $utf8.GetString($Bytes)
    if ($text.IndexOf('__') -lt 0) { return , $Bytes }
    foreach ($key in $manifest.placeholders) {
        $token = "__${key}__"
        if ($text.Contains($token)) {
            if ($values.ContainsKey($key)) { $text = $text.Replace($token, [string]$values[$key]) } else { $missingKeys[$key] = $true }
        }
    }
    , $utf8.GetBytes($text)
}
function Get-LocalPath([string]$Path) { [IO.Path]::Combine($Target, $Path.Replace('/', [IO.Path]::DirectorySeparatorChar)) }
function Test-Protected([string]$Path) {
    # propres au poste : jamais ecrits par une livraison (reglages, base, logo de la maison)
    if ($Path.EndsWith('/README.md')) { return $false }
    $Path -eq '.env' -or $Path -eq 'valeurs-bnp.psd1' -or $Path.StartsWith('data/') -or $Path.StartsWith('.venv') -or
        $Path.StartsWith('config/branding/')
}

# 4. Ecrire, sans jamais ecraser une modification locale
$report = [ordered]@{ 'Crees' = @(); 'Mis a jour' = @(); 'En conflit' = @(); 'Supprimes' = @(); 'Gardes (modifies chez toi)' = @() }
$same = 0; $newState = @{}
foreach ($prop in $manifest.files.PSObject.Properties) {
    $path = $prop.Name
    if (Test-Protected $path) { continue }
    $entry = $zip.GetEntry($path)
    $local = Get-LocalPath $path
    if ($null -eq $entry) {
        # mise a jour : fichier inchange depuis la livraison de base
        if ($state.ContainsKey($path)) { $newState[$path] = $state[$path] }
        if (-not (Test-Path -LiteralPath $local)) { $report['En conflit'] += "$path (absent du poste : colle la livraison complete)" }
        $same++
        continue
    }
    $bytes = Convert-Content $path (Read-Entry $entry)
    $newHash = Get-Hex $bytes
    if (Test-Path -LiteralPath $local) {
        $localHash = Get-Hex ([IO.File]::ReadAllBytes($local))
        if ($localHash -eq $newHash) { $newState[$path] = $newHash; $same++; continue }
        if ($state.ContainsKey($path) -and $state[$path] -eq $localHash) {
            [IO.File]::WriteAllBytes($local, $bytes); $newState[$path] = $newHash; $report['Mis a jour'] += $path
        } else {
            [IO.File]::WriteAllBytes("$local.iaprojecthub-new", $bytes)
            if ($state.ContainsKey($path)) { $newState[$path] = $state[$path] }
            $report['En conflit'] += "$path (nouvelle version dans $path.iaprojecthub-new)"
        }
    } else {
        [void][IO.Directory]::CreateDirectory([IO.Path]::GetDirectoryName($local))
        [IO.File]::WriteAllBytes($local, $bytes); $newState[$path] = $newHash; $report['Crees'] += $path
    }
}
foreach ($path in @($state.Keys)) {
    if ($newState.ContainsKey($path) -or $null -ne $manifest.files.$path -or (Test-Protected $path)) { continue }
    $local = Get-LocalPath $path
    if (-not (Test-Path -LiteralPath $local)) { continue }
    if ((Get-Hex ([IO.File]::ReadAllBytes($local))) -eq $state[$path]) { Remove-Item -LiteralPath $local -Force; $report['Supprimes'] += $path }
    else { $report['Gardes (modifies chez toi)'] += $path }
}
$zip.Dispose()

$stateJson = (@{ delivery = $SnowDelivery; date = $manifest.date; files = $newState } | ConvertTo-Json -Depth 4)
[IO.File]::WriteAllText($statePath, $stateJson, $utf8)
Remove-Item -Recurse -Force $SnowTmp

# 5. Bilan
Write-Host ''
Write-Host ("ito-production-service-management : livraison {0} du {1} installee dans {2}" -f $SnowDelivery, $manifest.date, $Target) -ForegroundColor Green
if ($TargetNote) { Write-Host "  $TargetNote" -ForegroundColor Yellow }
Write-Host ("  Identiques : {0}" -f $same)
foreach ($k in $report.Keys) {
    $items = $report[$k]
    $color = if ($k -eq 'En conflit' -and $items.Count) { 'Yellow' } else { 'Gray' }
    Write-Host ("  {0} : {1}" -f $k, $items.Count) -ForegroundColor $color
    if ($items.Count -and $items.Count -le 40) { $items | ForEach-Object { Write-Host "     $_" } }
}
if ($missingKeys.Count) {
    Write-Host ("  Valeurs a renseigner dans valeurs-bnp.psd1 (miroir des paquets, proxy) : {0}" -f (($missingKeys.Keys | Sort-Object) -join ', ')) -ForegroundColor Gray
}
Write-Host ''
Write-Host 'Pour tester sur ce poste (Python 3.14 ou plus recent installe) :' -ForegroundColor Green
Write-Host ('  powershell -ExecutionPolicy Bypass -File "{0}"' -f (Join-Path (Join-Path (Join-Path $Target 'tools') 'local') 'lancer-local.ps1'))
Remove-Variable -Name Target -Scope 1 -ErrorAction SilentlyContinue  # un nouveau collage dans la meme fenetre reprend le dossier par defaut
}

