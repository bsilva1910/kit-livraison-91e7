<#
Fabrique le zip du code a envoyer pour le deploiement sur le serveur, sans rien de propre a ce poste.

  powershell -ExecutionPolicy Bypass -File tools\local\zip-livraison.ps1

Nom versionne : <projet>-L<livraison>-<aaaammjj-hhmm>.zip, dans le dossier livraisons-serveur du profil
(-Destination pour un autre dossier). La livraison est celle que le copier-coller a installee ; le zip garde
.iaprojecthub\state.json, d'ou l'application tire le numero qu'elle affiche.

Jamais dans le zip :
  - valeurs-bnp.psd1 (et ses copies, modele compris) et .env : jetons et mots de passe de ce poste ;
  - data\ et les bases locales : les donnees repartent a part vers l'environnement de dev ;
  - .venv, caches Python, journaux.
Le Dockerfile (Python 3.14, uv sync) part avec le code : le serveur construit son image avec.
VARIABLES-A-REPORTER.txt, a la racine du zip : les variables de .env.example apparues ou retirees depuis le zip
precedent, et les valeurs sans secret du .env de ce poste qui peuvent valoir pour le serveur (08/10/2026).
uv.toml part avec le code (adresse du miroir) ; le script s'arrete s'il contient un identifiant ou un jeton.
Deploiement sur le serveur de la banque (demande de l'integrateur, 28/09/2026) : deploiement-bnp.psd1 du profil (un seul fichier
pour toutes les applications, jamais dans un depot ni dans un zip ; le script le cree a remplir s'il manque) donne
  - l'hote et les depots PyPI de l'Artifactory, repris tout seuls de uv.toml / valeurs-bnp.psd1 de ce poste et
    ecrits dans le Dockerfile du zip : les paquets ne viennent que de la, jamais d'internet ;
  - le port de deploiement de chaque application (tous differents), ecrit dans le docker-compose.yaml du zip.
Les images Docker (Python, uv) ne sont pas sur ce poste : l'integrateur les donne a la construction, avec son
identifiant et son jeton (docker-compose.yaml les exige et dit quoi exporter).
Plus de verification des paquets dans l'Artifactory avant le zip (le responsable du kit, 08/10/2026 : "c'est penible") : ni
identifiant ni jeton demandes ; -SansVerification reste accepte, sans effet. Un paquet absent se voit a la
construction de l'image sur le serveur.
Les fichiers ou l'installation a ecrit le miroir ou le proxy de valeurs-bnp.psd1 (ex. deploy\docker\env.example) partent
avec le nom du reglage remis a la place ; le jeton trouve ailleurs arrete tout.
#>
param(
    [string]$Destination = '',
    [switch]$SansVerification  # sans effet depuis le 08/10/2026 (verification retiree), garde pour les anciens appels
)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem

# ProviderPath : sur un lecteur reseau (\\serveur\...), .Path porte un prefixe qui fausse les chemins relatifs
$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).ProviderPath
$Project = Split-Path $Repo -Leaf
if (-not $Destination) { $Destination = Join-Path $env:USERPROFILE 'livraisons-serveur' }
New-Item -ItemType Directory -Force -Path $Destination | Out-Null

function Stop-With([string]$Message) { Write-Host $Message -ForegroundColor Red; exit 1 }

# Reglages du deploiement sur le serveur : un seul fichier du profil, commun a toutes les applications
$Profil = if ($env:USERPROFILE) { $env:USERPROFILE } else { $HOME }
$DeploiementPath = Join-Path $Profil 'deploiement-bnp.psd1'
# Depots PyPI de l'Artifactory : ce poste y passe deja (uv.toml et valeurs-bnp.psd1 de cette application et de ses
# voisines). Repris de la, identifiant et jeton retires, plutot que recopies a la main (consigne du 28/09/2026) : le depot
# marque default = true (le PyPI distant) en dernier, comme sur le serveur.
function Get-LocalIndexes {
    $premiers = New-Object System.Collections.Generic.List[string]
    $derniers = New-Object System.Collections.Generic.List[string]
    $dossiers = @($Repo) + @(Get-ChildItem -LiteralPath (Split-Path $Repo -Parent) -Directory -ErrorAction SilentlyContinue |
                              ForEach-Object { $_.FullName } | Where-Object { $_ -ne $Repo })
    foreach ($dossier in $dossiers) {
        $toml = Join-Path $dossier 'uv.toml'
        if (Test-Path -LiteralPath $toml) {
            try { $texte = [IO.File]::ReadAllText($toml) } catch { $texte = '' }
            foreach ($bloc in ($texte -split '(?m)^\s*\[\[index\]\]')) {
                $url = [regex]::Match($bloc, '(?m)^\s*url\s*=\s*"([^"]+)"')
                if (-not $url.Success) { continue }
                if ($bloc -match '(?m)^\s*default\s*=\s*true') { $derniers.Add($url.Groups[1].Value) } else { $premiers.Add($url.Groups[1].Value) }
            }
        }
        $psd = Join-Path $dossier 'valeurs-bnp.psd1'
        if (Test-Path -LiteralPath $psd) {
            try { $v = Import-PowerShellDataFile $psd; if ($v.PYPI_MIRROR) { $derniers.Add("$($v.PYPI_MIRROR)") } } catch { }
        }
    }
    $vus = @{}
    foreach ($url in @($premiers) + @($derniers)) {
        $propre = ($url.Trim() -replace '^(https?://)[^/@\s]+@', '$1').TrimEnd('/') + '/'
        if ($propre -notmatch '^https?://[^/<]+/' -or $propre.Contains('...') -or $propre.Contains('<')) { continue }
        if (-not $vus.ContainsKey($propre)) { $vus[$propre] = $true; $propre }
    }
}

function Complete-FromWorkstation([string]$Path) {
    $indexes = @(Get-LocalIndexes)
    if (-not $indexes) { return }
    $valeurs = [ordered]@{ UV_INDEX = ($indexes -join ' '); UV_INSECURE_HOST = ([Uri]$indexes[0]).Host }
    $texte = [IO.File]::ReadAllText($Path)
    $avant = $texte
    foreach ($key in $valeurs.Keys) {
        $ligne = [regex]::Match($texte, "(?m)^(\s*$key\s*=\s*)'((?:[^']|'')*)'")
        if (-not $ligne.Success) { continue }
        $actuelle = $ligne.Groups[2].Value
        if ($actuelle -and -not $actuelle.Contains('<') -and -not $actuelle.Contains('...')) { continue }  # deja rempli : garde
        $texte = $texte.Substring(0, $ligne.Index) + $ligne.Groups[1].Value + "'" + $valeurs[$key] + "'" + $texte.Substring($ligne.Index + $ligne.Length)
        Write-Host ("  {0} repris de ce poste (uv.toml / valeurs-bnp.psd1, sans identifiant ni jeton) : {1}" -f $key, $valeurs[$key]) -ForegroundColor Gray
    }
    if ($texte -ne $avant) { [IO.File]::WriteAllText($Path, $texte, (New-Object Text.UTF8Encoding($false))) }
}

if (-not (Test-Path -LiteralPath $DeploiementPath)) {
    $modele = @(
        '# Reglages du deploiement sur le serveur de la banque, ecrits dans chaque zip de livraison.',
        '# Sans identifiant ni jeton : ils sont donnes a la construction (secrets ARTIFACTORY_USER et ARTIFACTORY_PWD).',
        '# Aucune adresse hors de la banque : depots PyPI et images Docker de l''Artifactory seulement.',
        '@{',
        '    # --- Artifactory : repris de uv.toml / valeurs-bnp.psd1 de ce poste, ecrit dans le Dockerfile',
        '    UV_INSECURE_HOST = ''<hote Artifactory>''',
        '    # depots PyPI, separes par une espace : le depot local de l''equipe, puis le PyPI distant',
        '    UV_INDEX = ''https://<hote>/.../simple/ https://<hote>/.../simple/''',
        '    # --- Docker de l''Artifactory : deduit de l''hote ci-dessus, comme l''integrateur les nomme (a corriger ici au besoin)',
        '    PYTHON_IMAGE = ''<deduit>''',
        '    UV_IMAGE = ''<deduit>''',
        '    REGISTRE_IMAGES = ''<deduit>''',
        '    SUFFIXE_CONTENEURS = ''<deduit>''',
        '',
        '    # --- port de deploiement de chaque application sur le serveur (tous differents) : ecrit dans docker-compose.yaml',
        '    PORTS = @{',
        '        ''snow-certif'' = 8799',
        '        ''tprm-platform'' = 8797',
        '        ''e2e-mapping'' = 8795',
        '        ''govco'' = 8012',
        '        ''hc-monitoring'' = 8794',
        '        ''ito-production-service-management'' = 8809',
        '        ''ia-project-hub'' = 8801',
        '        ''snow-certif-proto'' = 8800',
        '        ''tprm-platform-proto'' = 8796',
        '        ''purchase-order-management-proto'' = 8803',
        '        ''ito-production-service-management-proto'' = 8804',
        '        ''workforce-report-proto'' = 8805',
        '        ''com-it-proto'' = 8806',
        '        ''e2e-mapping-proto'' = 8798',
        '        ''hc-monitoring-proto'' = 8802',
        '    }',
        '}')
    [IO.File]::WriteAllLines($DeploiementPath, [string[]]$modele, (New-Object Text.UTF8Encoding($false)))
    Complete-FromWorkstation $DeploiementPath
    Write-Host "$DeploiementPath cree : depots PyPI repris de ce poste, ports par defaut." -ForegroundColor Yellow
}
Complete-FromWorkstation $DeploiementPath
# Docker de l'Artifactory (29/09/2026) : deduit de l'hote et du depot PyPI de l'equipe, sous les noms que l'integrateur
# utilise (images docker.<hote>/python:3.14-slim et ghcr-docker-remote.<hote>/astral-sh/uv, registre de l'equipe
# <depot PyPI local, pypi -> docker>.<hote>, conteneurs <appli>.dev.<domaine>) ; une valeur remplie a la main est gardee.
function Complete-Docker([string]$Path) {
    try { $lu = Import-PowerShellDataFile $Path } catch { return }
    $hote = "$($lu.UV_INSECURE_HOST)"
    if (-not $hote -or $hote.Contains('<') -or $hote -notmatch '^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$') { return }
    $local = @(("$($lu.UV_INDEX)" -split '\s+') | ForEach-Object { [regex]::Match($_, '/api/pypi/([^/]+)/simple') } |
               Where-Object { $_.Success -and $_.Groups[1].Value -match 'pypi' -and $_.Groups[1].Value -ne 'pypi' } | Select-Object -First 1)
    $valeurs = [ordered]@{
        PYTHON_IMAGE = "docker.$hote/python:3.14-slim"
        UV_IMAGE = "ghcr-docker-remote.$hote/astral-sh/uv"
        REGISTRE_IMAGES = $(if ($local) { ($local.Groups[1].Value -replace 'pypi', 'docker') + ".$hote" } else { '' })
        SUFFIXE_CONTENEURS = 'dev.' + ($hote -split '\.')[-1]
    }
    $texte = [IO.File]::ReadAllText($Path); $avant = $texte; $ajout = ''
    foreach ($key in $valeurs.Keys) {
        $valeur = $valeurs[$key]
        if (-not $valeur) { continue }
        $ligne = [regex]::Match($texte, "(?m)^(\s*$key\s*=\s*)'((?:[^']|'')*)'")
        if ($ligne.Success) {
            $ecrit = $ligne.Groups[2].Value
            if ($ecrit -and -not $ecrit.Contains('<')) {
                # rempli : garde, sauf une image Python plus ancienne que 3.14 (la banque ne supporte plus le 3.13,
                # 25/11/2026) : seule sa version passe a 3.14, le reste de l'adresse est garde
                if ($key -ne 'PYTHON_IMAGE' -or $ecrit -notmatch 'python:3\.(\d|1[0-3])(?!\d)') { continue }
                $valeur = $ecrit -replace 'python:3\.\d+(\.\d+)?', 'python:3.14'
            }
            $texte = $texte.Substring(0, $ligne.Index) + $ligne.Groups[1].Value + "'" + $valeur + "'" + $texte.Substring($ligne.Index + $ligne.Length)
        } else { $ajout += "    $key = '$valeur'`r`n" }
        Write-Host ("  {0} deduit de l'hote de l'Artifactory : {1}" -f $key, $valeur) -ForegroundColor Gray
    }
    if ($ajout) {
        $fin = $texte.LastIndexOf('}')
        $texte = $texte.Substring(0, $fin) + "    # --- Docker de l'Artifactory : deduit de l'hote ci-dessus (a corriger ici au besoin)`r`n" + $ajout + $texte.Substring($fin)
    }
    if ($texte -ne $avant) { [IO.File]::WriteAllText($Path, $texte, (New-Object Text.UTF8Encoding($false))) }
}
Complete-Docker $DeploiementPath
try { $Deploiement = Import-PowerShellDataFile $DeploiementPath } catch { Stop-With "$DeploiementPath illisible : $($_.Exception.Message)" }
foreach ($key in @('UV_INSECURE_HOST', 'UV_INDEX')) {
    $value = "$($Deploiement[$key])"
    if (-not $value -or $value.Contains('<') -or $value.Contains('...')) {
        Stop-With ("$DeploiementPath : $key n'est pas rempli, et aucun uv.toml ni valeurs-bnp.psd1 de ce poste ne donne " +
                   "l'adresse de l'Artifactory. L'y ecrire (https://<hote>/.../simple/). Rien n'a ete ecrit.")
    }
    if ($value -match '//[^/\s]*@') { Stop-With "$DeploiementPath : $key contient un identifiant ou un jeton, l'enlever (ils sont donnes a la construction). Rien n'a ete ecrit." }
}
foreach ($forme in @(@('PYTHON_IMAGE', '^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+(:\d+)?/\S+$', '<hote>/<chemin>[:<version>]'),
                     @('UV_IMAGE', '^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+(:\d+)?/\S+$', '<hote>/<chemin>[:<version>]'),
                     @('REGISTRE_IMAGES', '^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+(:\d+)?$', 'un nom d''hote seul'),
                     @('SUFFIXE_CONTENEURS', '^[a-z0-9-]+(\.[a-z0-9-]+)*$', 'dev.<domaine>'))) {
    $key = $forme[0]; $value = "$($Deploiement[$key])".Trim()
    if (-not $value -or $value.Contains('<')) {
        Stop-With ("$DeploiementPath : $key a remplir ($($forme[2])) : il n'a pas pu etre deduit de l'hote de l'Artifactory. Rien n'a ete ecrit.")
    }
    if ($value -notmatch $forme[1]) { Stop-With "$DeploiementPath : $key ($value) n'a pas la forme attendue ($($forme[2])). Rien n'a ete ecrit." }
}
# La forme de chaque adresse : un depot recopie de travers arrete tout ici plutot que sur le serveur
$formes = @(
    , @('UV_INSECURE_HOST', '^[A-Za-z0-9.-]+$', 'un nom d''hote seul, sans https:// ni chemin'))
foreach ($forme in $formes) {
    if ("$($Deploiement[$forme[0]])" -notmatch $forme[1]) { Stop-With "$DeploiementPath : $($forme[0]) ne ressemble pas a $($forme[2]). Rien n'a ete ecrit." }
}
foreach ($url in @(("$($Deploiement.UV_INDEX)" -split '\s+') | Where-Object { $_ })) {
    if ($url -notmatch '^https://[^/]+/.*simple/?$') { Stop-With "$DeploiementPath : UV_INDEX : $url n'est pas l'adresse d'un depot PyPI (https://.../simple/). Rien n'a ete ecrit." }
}
$Ports = $Deploiement['PORTS']
if (-not ($Ports -is [hashtable]) -or -not $Ports.Count) { Stop-With "$DeploiementPath : PORTS manque (port de deploiement de chaque application). Rien n'a ete ecrit." }
$vus = @{}
foreach ($app in $Ports.Keys) {
    $port = 0
    if (-not [int]::TryParse("$($Ports[$app])", [ref]$port) -or $port -lt 1024 -or $port -gt 65535) {
        Stop-With "$DeploiementPath : le port de $app n'est pas un nombre entre 1024 et 65535. Rien n'a ete ecrit."
    }
    if ($vus.ContainsKey($port)) { Stop-With "$DeploiementPath : $app et $($vus[$port]) ont le meme port $port ; chaque application a le sien. Rien n'a ete ecrit." }
    $vus[$port] = $app
}

# Numero de livraison installee sur ce poste
$delivery = 'x'
$statePath = Join-Path (Join-Path $Repo '.iaprojecthub') 'state.json'
if (Test-Path -LiteralPath $statePath) {
    try { $delivery = ([IO.File]::ReadAllText($statePath) | ConvertFrom-Json).delivery } catch { $delivery = 'x' }
}

# Ce qui ne part jamais
$ExcludedDirs = @('.venv', '.venv39', 'data', '.git', '__pycache__', '.pytest_cache', '.mypy_cache',
                  '.ruff_cache', 'node_modules', 'out', 'history', 'logs')
# construire.sh : retire le 28/09/2026 (le serveur deploie avec docker compose), jamais renvoye s'il reste sur le poste
# uv.lock : il porte les adresses des depots de ce poste, pas celles du serveur (consigne du 29/09/2026) ; le serveur le
# recalcule a la construction depuis les depots de l'Artifactory (uv lock du Dockerfile)
$ExcludedNames = @('valeurs-bnp.psd1', '.env', '.coverage', '.DS_Store', 'construire.sh', 'uv.lock')
$ExcludedSuffixes = @('.db', '.db-wal', '.db-shm', '.sqlite', '.sqlite3', '.pyc', '.log', '.eml', '.zip')

function Test-Excluded([string]$Rel) {
    $parts = $Rel -split '[\\/]'
    if ($parts.Count -gt 1) {
        foreach ($part in $parts[0..($parts.Count - 2)]) { if ($ExcludedDirs -contains $part) { return $true } }
    }
    $name = $parts[-1]
    if ($ExcludedNames -contains $name) { return $true }
    if ($name -like '*.iaprojecthub-new') { return $true }
    if ($name -like 'valeurs-bnp*.psd1') { return $true }  # le vrai, le modele rempli, une copie : jamais
    foreach ($suffix in $ExcludedSuffixes) { if ($name.EndsWith($suffix, [StringComparison]::OrdinalIgnoreCase)) { return $true } }
    return $false
}

# uv.toml : l'adresse du miroir seulement, jamais d'identifiant ni de jeton
$uvToml = Join-Path $Repo 'uv.toml'
if (Test-Path -LiteralPath $uvToml) {
    if (Select-String -LiteralPath $uvToml -Pattern '^\s*url\s*=\s*"https?://[^"/]*@' -Quiet) {
        Stop-With ("uv.toml contient un identifiant ou un jeton dans l'adresse du miroir : l'enlever (garder https://<miroir>/...). " +
                   'Chacun donne le sien par UV_INDEX_MIROIR_USERNAME et UV_INDEX_MIROIR_PASSWORD. Rien n''a ete ecrit.')
    }
}

# Les valeurs de ce poste (valeurs-bnp.psd1 : miroir, proxy, connexions...) : remises en nom de reglage dans les
# fichiers ou l'installation les a ecrites, et le jeton du miroir ou un mot de passe (PWD=) cherches partout ailleurs
# (28/09/2026 : SNOW_DB recopie dans .env.example serait parti dans le zip avec son mot de passe)
$secret = ''
$Remplacer = @{}
$valuesPath = Join-Path $Repo 'valeurs-bnp.psd1'
if (Test-Path -LiteralPath $valuesPath) {
    try {
        $values = Import-PowerShellDataFile $valuesPath
        foreach ($key in @($values.Keys)) {
            # le nom du reglage entre doubles soulignes, ecrit en morceaux : l'installeur ne doit pas le remplir
            if ("$($values[$key])".Length -ge 8) { $Remplacer["$($values[$key])"] = ('_' + '_' + $key + '_' + '_') }
            if ("$($values[$key])" -match '(?i)(?:^|;)\s*PWD\s*=\s*\{?([^;}]+)') { $secret = ($secret + ':' + $Matches[1]).Trim(':') }
        }
        if ($values.ContainsKey('PYPI_MIRROR') -and "$($values.PYPI_MIRROR)" -match '//([^@/\s]+)@') { $secret = ($secret + ':' + $Matches[1]).Trim(':') }
    } catch { }
}
$secretParts = @($secret -split ':' | Where-Object { $_.Length -ge 8 })

$files = Get-ChildItem -LiteralPath $Repo -Recurse -File -Force | ForEach-Object {
    $rel = $_.FullName.Substring($Repo.Length).TrimStart('\', '/')
    if (-not (Test-Excluded $rel)) { [pscustomobject]@{ Full = $_.FullName; Rel = $rel.Replace('\', '/') } }
}
if (-not $files) { Stop-With "Aucun fichier a mettre dans le zip sous $Repo." }
# deploy/zip/ (12/10/2026) : ce qu'une application donne a lire a l'integrateur (les consignes de remise a zero de
# GovCo...), pose a la racine du zip, a cote de VARIABLES-A-REPORTER.txt. Une application sans ce dossier n'a rien de plus.
$files = @($files | ForEach-Object {
    if ($_.Rel -like 'deploy/zip/*') { [pscustomobject]@{ Full = $_.Full; Rel = $_.Rel.Substring('deploy/zip/'.Length) } } else { $_ }
})

$utf8 = New-Object Text.UTF8Encoding($false)
foreach ($f in $files) {
    $f | Add-Member -NotePropertyName Texte -NotePropertyValue $null
    if (-not $Remplacer.Count -and -not $secretParts) { continue }
    $text = [IO.File]::ReadAllText($f.Full)
    $nouveau = $text
    $binaire = $text.IndexOf([char]0) -ge 0  # une image ou un classeur : jamais reecrit, seulement verifie
    if (-not $binaire) { foreach ($valeur in $Remplacer.Keys) { $nouveau = $nouveau.Replace($valeur, $Remplacer[$valeur]) } }
    if ($nouveau -ne $text) { $f.Texte = $nouveau; Write-Host ("  {0} : miroir de ce poste remplace par son nom de reglage" -f $f.Rel) -ForegroundColor Gray }
    foreach ($part in $secretParts) {
        if ($nouveau.Contains($part)) { Stop-With "Un jeton ou un mot de passe de ce poste (valeurs-bnp.psd1) est dans $($f.Rel) : l'enlever avant d'envoyer. Rien n'a ete ecrit." }
    }
}

# Le Dockerfile du zip recoit les adresses de l'Artifactory (apres le retrait des valeurs du poste ci-dessus)
$dockerfile = @($files | Where-Object { $_.Rel -eq 'Dockerfile' }) | Select-Object -First 1
if (-not $dockerfile) { Stop-With "Dockerfile manque : le serveur construit son image avec. Rien n'a ete ecrit." }
if ($dockerfile) {
    $texte = if ($null -ne $dockerfile.Texte) { $dockerfile.Texte } else { [IO.File]::ReadAllText($dockerfile.Full) }
    $lignes = [ordered]@{
        '(?m)^ARG UV_INSECURE_HOST=.*$' = ('ARG UV_INSECURE_HOST="{0}"' -f $Deploiement.UV_INSECURE_HOST)
        '(?m)^ARG UV_INDEX=.*$' = ('ARG UV_INDEX="{0}"' -f ((("$($Deploiement.UV_INDEX)" -split '\s+') | Where-Object { $_ }) -join ' '))
    }
    foreach ($motif in $lignes.Keys) {
        if (-not [regex]::IsMatch($texte, $motif)) { Stop-With "Dockerfile : la ligne $motif manque, le zip ne serait pas pret pour l'Artifactory. Rien n'a ete ecrit." }
        $texte = [regex]::Replace($texte, $motif, $lignes[$motif].Replace('$', '$$'))
    }
    $images = [ordered]@{ PYTHON_IMAGE = "$($Deploiement.PYTHON_IMAGE)".Trim(); UV_IMAGE = "$($Deploiement.UV_IMAGE)".Trim() }
    # applis qui lisent SQL Server : l'image Python complete (meme adresse sans -slim), pour les bibliotheques du pilote
    if ([regex]::IsMatch($texte, '(?m)^ARG PYTHON_FULL_IMAGE=')) { $images['PYTHON_FULL_IMAGE'] = $images.PYTHON_IMAGE -replace '-slim$', '' }
    foreach ($key in $images.Keys) {
        if (-not [regex]::IsMatch($texte, "(?m)^ARG $key=.*$")) { Stop-With "Dockerfile : la ligne ARG $key= manque. Rien n'a ete ecrit." }
        $texte = [regex]::Replace($texte, "(?m)^ARG $key=.*$", ("ARG $key=" + $images[$key]).Replace('$', '$$'))
    }
    $dockerfile.Texte = $texte
    Write-Host ("  Dockerfile : depots de l'Artifactory ecrits ({0})" -f $Deploiement.UV_INSECURE_HOST) -ForegroundColor Gray
    Write-Host ("  Dockerfile : images {0}" -f (@($images.Values) -join ', ')) -ForegroundColor Gray
}

# Le logo de la banque (config/branding, pose sur le poste) part dans le zip, mais le .gitignore du depot l'ecarte pour
# qu'il n'entre jamais dans nos depots : une chaine qui passe le zip par git le perdait et l'image montrait le logo
# generique (serveur de dev, 29/09/2026). Le .gitignore du zip n'a donc pas ces lignes ; celui du depot ne change pas.
$gitignore = @($files | Where-Object { $_.Rel -eq '.gitignore' }) | Select-Object -First 1
if ($gitignore) {
    $texte = if ($null -ne $gitignore.Texte) { $gitignore.Texte } else { [IO.File]::ReadAllText($gitignore.Full) }
    $gardees = @(($texte -split "`r?`n") | Where-Object { $_ -notmatch 'config/branding' -and $_ -notmatch '^#.*logo de la banque' })
    $gitignore.Texte = $gardees -join "`n"
    Write-Host '  .gitignore : le logo de la banque suit le code (lignes config/branding retirees du zip)' -ForegroundColor Gray
}

# Le docker-compose.yaml du zip (format de l'integrateur : il lance l'image que sa chaine a poussee) recoit le registre
# de l'image, le nom du conteneur et le port de deploiement de l'application (son nom : le service)
$compose = @($files | Where-Object { $_.Rel -eq 'docker-compose.yaml' }) | Select-Object -First 1
if (-not $compose) { Stop-With "docker-compose.yaml manque : le serveur deploie avec. Rien n'a ete ecrit." }
$texte = if ($null -ne $compose.Texte) { $compose.Texte } else { [IO.File]::ReadAllText($compose.Full) }
$nom = [regex]::Match($texte, '(?m)^services:\s*\r?\n\s+([\w.-]+):')
if (-not $nom.Success) { Stop-With "docker-compose.yaml : pas de service. Rien n'a ete ecrit." }
$app = $nom.Groups[1].Value
if (-not $Ports.ContainsKey($app)) { Stop-With "$DeploiementPath : pas de port pour $app dans PORTS. Rien n'a ete ecrit." }
$motifs = [ordered]@{
    '(?m)^(\s+- )"\d+:8000"\s*$' = ('${1}"' + $Ports[$app] + ':8000"')
    '(?m)^(\s+image:\s*)([\w.-]+:\S+)\s*$' = ('${1}' + $Deploiement.REGISTRE_IMAGES + '/${2}')
    '(?m)^(\s+container_name:\s*)([\w-]+)\s*$' = ('${1}${2}.' + $Deploiement.SUFFIXE_CONTENEURS)
}
foreach ($motif in $motifs.Keys) {
    if ([regex]::Matches($texte, $motif).Count -ne 1) { Stop-With "docker-compose.yaml : la ligne $motif manque ou est en double. Rien n'a ete ecrit." }
    $texte = [regex]::Replace($texte, $motif, $motifs[$motif])
}
$compose.Texte = $texte
Write-Host ("  docker-compose.yaml : port {0}, image {1}/{2}, conteneur {2}.{3}" -f $Ports[$app], $Deploiement.REGISTRE_IMAGES, $app, $Deploiement.SUFFIXE_CONTENEURS) -ForegroundColor Gray

# Aucune adresse hors de la banque dans ce qui construit l'image (consigne du 29/09/2026 : le serveur n'a pas internet) :
# ni registre public, ni PyPI public, ni image Docker Hub en nom court (python:3.14-slim).
$externes = 'ghcr\.io|docker\.io|docker\.com|quay\.io|gcr\.io|mcr\.microsoft\.com|pypi\.org|pythonhosted\.org|github\.com|githubusercontent\.com|astral\.sh'
foreach ($f in @($dockerfile, $compose)) {
    $lignes = @(($f.Texte -split "`n") | Where-Object { $_ -notmatch '^\s*#' })
    $fautes = @($lignes | Where-Object { $_ -match $externes })
    $fautes += @($lignes | Where-Object { $_ -match '^\s*(FROM|ARG \w*IMAGE=|image:)\s*([^$\s]\S*)' -and $Matches[2] -notmatch '^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+(:\d+)?/' })
    foreach ($faute in $fautes) { Write-Host "  $($f.Rel) : $($faute.Trim())" -ForegroundColor Red }
    if ($fautes) { Stop-With "$($f.Rel) : adresse hors de la banque, le serveur ne la joindra pas. Rien n'a ete ecrit." }
}
# les autres fichiers de deploiement (installation complete avec PostgreSQL...) : aucun registre ni PyPI public non plus
foreach ($f in @($files | Where-Object { $_.Rel -like 'deploy/*' -or $_.Rel -like 'deploy\*' })) {
    $contenu = if ($null -ne $f.Texte) { $f.Texte } else { [IO.File]::ReadAllText($f.Full) }
    $fautes = @(($contenu -split "`n") | Where-Object { $_ -notmatch '^\s*#' -and $_ -match $externes })
    foreach ($faute in $fautes) { Write-Host "  $($f.Rel) : $($faute.Trim())" -ForegroundColor Red }
    if ($fautes) { Stop-With "$($f.Rel) : adresse hors de la banque, le serveur ne la joindra pas. Rien n'a ete ecrit." }
}
Write-Host '  Aucune adresse hors de la banque dans le Dockerfile, le docker-compose.yaml ni deploy/.' -ForegroundColor Gray

# Variables a reporter sur le serveur (le responsable du kit, 08/10/2026 : "comment il sait qu'il y a de nouvelles variables ?") :
# VARIABLES-A-REPORTER.txt, a la racine du zip, dit les variables de .env.example apparues ou retirees depuis le zip
# precedent de cette application (dans le meme dossier), et les valeurs du .env de ce poste qui peuvent valoir pour le
# serveur. Jamais un secret, une adresse de ce poste (localhost, chemin local), ni ENVIRONMENT, AUTH_MODE, DATABASE_URL
# ou APP_TODAY : le serveur a les siens.
function Get-ExampleVariables([string]$Texte) {
    $vues = [ordered]@{}
    $aide = @()
    foreach ($brute in ($Texte -split "`r?`n")) {
        $m = [regex]::Match($brute, '^\s*(#\s*)?([A-Z][A-Z0-9_]+)=([^#]*?)\s*(\((machine, )?si [A-Z][A-Z0-9_]+=[^)]*\))?\s*$')
        if ($m.Success -and (-not $m.Groups[1].Success -or $m.Groups[4].Success)) {
            $vues[$m.Groups[2].Value] = [pscustomobject]@{ Propose = $m.Groups[3].Value.Trim(); Note = $m.Groups[4].Value
                                                        Machine = $m.Groups[5].Success; Aide = @($aide) }
            $aide = @()
        } elseif ($brute -match '^\s*#') { $aide += $brute.Trim() } else { $aide = @() }
    }
    return $vues
}
function Test-SecretName([string]$Nom) { return ($Nom -cmatch 'SECRET|PASSWORD|PWD|TOKEN|PRIVATE') -and $Nom -cnotmatch '_URL$' }
function Format-Variable([string]$Nom, $Var) {
    $valeur = if (Test-SecretName $Nom) { '   (une valeur a demander : jamais ecrite ici)' } else { $Var.Propose }
    return (@($Var.Aide) + @(('{0}={1}{2}' -f $Nom, $valeur, $(if ($Var.Note) { '   ' + $Var.Note } else { '' })))) -join "`n"
}
$exempleChemin = Join-Path $Repo '.env.example'
if (Test-Path -LiteralPath $exempleChemin) {
    $maintenant = Get-ExampleVariables ([IO.File]::ReadAllText($exempleChemin))
    $avant = $null
    $precedent = Get-ChildItem -LiteralPath $Destination -Filter ('{0}-L*.zip' -f $Project) -File -ErrorAction SilentlyContinue |
                 Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($precedent) {
        try {
            $ancien = [IO.Compression.ZipFile]::OpenRead($precedent.FullName)
            try {
                $avant = [ordered]@{}
                $entree = $ancien.GetEntry("$Project/.env.example")
                if ($entree) {
                    $lecteur = New-Object IO.StreamReader($entree.Open())
                    try { $avant = Get-ExampleVariables $lecteur.ReadToEnd() } finally { $lecteur.Dispose() }
                }
            } finally { $ancien.Dispose() }
        } catch { $avant = $null; $precedent = $null }
    }
    $nouvelles = @($maintenant.Keys | Where-Object { $null -eq $avant -or -not $avant.Contains($_) })
    $retirees = if ($null -ne $avant) { @($avant.Keys | Where-Object { -not $maintenant.Contains($_) }) } else { @() }
    # les valeurs du .env de ce poste, lues comme l'application les lit (KEY=valeur, commentaires ignores)
    $poste = [ordered]@{}
    $envChemin = Join-Path $Repo '.env'
    if (Test-Path -LiteralPath $envChemin) {
        foreach ($brute in [IO.File]::ReadAllLines($envChemin)) {
            $ligne = $brute.Trim()
            if (-not $ligne -or $ligne.StartsWith('#') -or -not $ligne.Contains('=')) { continue }
            $i = $ligne.IndexOf('=')
            $poste[$ligne.Substring(0, $i).Trim()] = $ligne.Substring($i + 1).Trim().Trim('"').Trim("'")
        }
    }
    $propres = @('ENVIRONMENT', 'AUTH_MODE', 'DATABASE_URL', 'APP_TODAY')
    $reprises = @()
    foreach ($nom in $maintenant.Keys) {
        $var = $maintenant[$nom]
        if (-not $poste.Contains($nom) -or -not $poste[$nom] -or $poste[$nom] -eq $var.Propose) { continue }
        if ($var.Machine -or (Test-SecretName $nom) -or $propres -contains $nom) { continue }
        if ($poste[$nom] -match '(?i)localhost|127\.0\.0\.1|^[a-z]:[\\/]|^\.{1,2}[\\/]|^sqlite:') { continue }
        if (@($secretParts | Where-Object { $poste[$nom].Contains($_) }).Count) { continue }
        $reprises += ('{0}={1}' -f $nom, $poste[$nom])
    }
    $texte = @(
        ('Variables a reporter dans le fichier de reglages du serveur (.env-dev, a cote de docker-compose.yaml), puis : docker compose up -d'),
        ('{0}, livraison {1}, zip du {2}. La liste complete et son explication : .env.example du zip.' -f $Project, $delivery, (Get-Date -Format 'dd/MM/yyyy HH:mm')),
        ''
    )
    if ($null -eq $avant) {
        $texte += 'Premier zip de cette application dans ce dossier : toutes les variables sont a regarder.'
    } else {
        $texte += ('Nouvelles depuis le zip precedent ({0}) : {1}' -f $precedent.Name, $(if ($nouvelles.Count) { $nouvelles.Count } else { 'aucune' }))
    }
    foreach ($nom in $nouvelles) { $texte += ''; $texte += (Format-Variable $nom $maintenant[$nom]) }
    if ($retirees.Count) {
        $texte += ''
        $texte += ('Retirees depuis le zip precedent (a enlever du .env-dev, sans effet sinon) : {0}' -f ($retirees -join ', '))
    }
    $texte += ''
    $texte += ('Valeurs de ce poste qui peuvent valoir pour le serveur : {0}' -f $(if ($reprises.Count) { $reprises.Count } else { 'aucune' }))
    $texte += '(lues dans le .env du poste ; jamais un secret, une adresse du poste, ENVIRONMENT, AUTH_MODE, DATABASE_URL ni APP_TODAY)'
    $texte += $reprises
    $files = @($files) + @([pscustomobject]@{ Full = $null; Rel = 'VARIABLES-A-REPORTER.txt'; Texte = (($texte -join "`n") + "`n") })
    $couleur = if ($nouvelles.Count -or $retirees.Count -or $reprises.Count) { 'Yellow' } else { 'Gray' }
    $quoi = if ($null -eq $avant) { 'premier zip, toutes les variables a regarder' } else { '{0} nouvelle(s), {1} retiree(s)' -f $nouvelles.Count, $retirees.Count }
    Write-Host ('  VARIABLES-A-REPORTER.txt : {0} ; {1} valeur(s) de ce poste a reporter sur le serveur' -f $quoi, $reprises.Count) -ForegroundColor $couleur
}

$stamp = Get-Date -Format 'yyyyMMdd-HHmm'
$zipPath = Join-Path $Destination ('{0}-L{1}-{2}.zip' -f $Project, $delivery, $stamp)
if (Test-Path -LiteralPath $zipPath) { Remove-Item -LiteralPath $zipPath -Force }
$zip = [IO.Compression.ZipFile]::Open($zipPath, [IO.Compression.ZipArchiveMode]::Create)
try {
    foreach ($f in $files) {
        if ($null -ne $f.Texte) {
            $entry = $zip.CreateEntry("$Project/$($f.Rel)", [IO.Compression.CompressionLevel]::Optimal)
            $stream = $entry.Open()
            try { $bytes = $utf8.GetBytes($f.Texte); $stream.Write($bytes, 0, $bytes.Length) } finally { $stream.Dispose() }
        } else {
            [void][IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, $f.Full, "$Project/$($f.Rel)", [IO.Compression.CompressionLevel]::Optimal)
        }
    }
} finally { $zip.Dispose() }

$size = [math]::Round((Get-Item -LiteralPath $zipPath).Length / 1KB)
Write-Host ('{0} : {1} fichiers, {2} Ko' -f $zipPath, @($files).Count, $size) -ForegroundColor Green
Write-Host 'Avec le Dockerfile ; ni valeurs-bnp.psd1, ni .env, ni data. A envoyer tel quel pour le deploiement.'
