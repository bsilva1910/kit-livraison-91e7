<#
Lance ITO Production Service Management sur le poste, sans Docker et sans VM (Windows PowerShell 5.1 ou PowerShell 7).
La base est sur le serveur PostgreSQL de developpement de la banque (lot 80, 25/11/2026) : DB_POSTGRES_* dans .env,
schema ito_production_service_management. L'ancienne base du poste (data\ito_production_service_management.db) est reprise une fois sur un schema vide. Une base
neuve n'a aucune donnee fictive : l'administrateur technique TECHADMIN seul, qui charge les fichiers et declare les autres
dans People (consigne du 29/10/2026).

    powershell -ExecutionPolicy Bypass -File tools\local\lancer-local.ps1

A la premiere execution : cree .env (copie de .env.example), l'environnement Python .venv, installe les paquets,
cree la base avec l'administrateur technique seul. Les fois suivantes : lance directement.
Ctrl+C arrete l'application.

  -IndexUrl <adresse>  miroir interne des paquets Python (sinon PYPI_MIRROR de valeurs-bnp.psd1, sinon internet)
  -Proxy <adresse>     proxy pour atteindre le miroir, ex. http://proxy:8080 (sinon PIP_PROXY de valeurs-bnp.psd1)
  -Diagnostic          verifie seulement l'acces au miroir (fichier de valeurs, nom du serveur, reponse, proxy)
  -Port <n>            port local (8809 par defaut : le port reserve a cette application)
  -Vide, -Reset, -SansAnnee  sans effet depuis le lot 80 : la base est celle du serveur de dev, jamais videe ni
                       reecrite par le poste (ito-production-service-management reset le fait a la main, hors production)
  -NoBrowser           n'ouvre pas le navigateur
  -SetupOnly           prepare tout sans lancer l'application
#>
param(
    [string]$IndexUrl = '',
    [string]$Proxy = '',
    [switch]$Diagnostic,
    [int]$Port = 8809,
    [switch]$Vide,
    [switch]$Reset,
    [switch]$SansAnnee,
    [switch]$NoBrowser,
    [switch]$SetupOnly
)
$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location -LiteralPath $Repo
function Test-LocalPath([string]$Path) {
    if ([string]::IsNullOrWhiteSpace($Path)) { return $false }
    if ($Path.StartsWith('\\')) { return $false }
    $root = [IO.Path]::GetPathRoot($Path)
    if (-not $root) { return $false }
    $drive = Get-PSDrive -Name $root.Substring(0, 1) -ErrorAction SilentlyContinue
    if ($drive -and $drive.DisplayRoot -and $drive.DisplayRoot.StartsWith('\\')) { return $false }
    return $true
}
if (-not (Test-LocalPath $Repo)) {
    Write-Host "Attention : le depot est sur un lecteur reseau ($Repo). Python y est lent et l'environnement .venv casse souvent." -ForegroundColor Yellow
    $maison = @($env:USERPROFILE, $(if ($env:LOCALAPPDATA) { Split-Path -Parent (Split-Path -Parent $env:LOCALAPPDATA) }),
                $(if ($env:USERNAME) { Join-Path 'C:\Users' $env:USERNAME })) |
                Where-Object { $_ -and (Test-LocalPath $_) -and (Test-Path -LiteralPath $_) } | Select-Object -First 1
    $LocalTarget = Join-Path $(if ($maison) { $maison } else { $env:USERPROFILE }) 'ito-production-service-management'
    Write-Host '  Deplacer le dossier en local, supprimer .venv, puis relancer de la-bas :' -ForegroundColor Yellow
    Write-Host ("  Move-Item -LiteralPath '{0}' '{1}'" -f $Repo, $LocalTarget) -ForegroundColor Yellow
    Write-Host ("  Remove-Item -Recurse -Force '{0}\.venv' -ErrorAction SilentlyContinue" -f $LocalTarget) -ForegroundColor Yellow
}
$OnWindows = [IO.Path]::DirectorySeparatorChar -eq '\'
$Bin = if ($OnWindows) { Join-Path $Repo '.venv\Scripts' } else { Join-Path $Repo '.venv/bin' }
$Exe = if ($OnWindows) { '.exe' } else { '' }
$VenvPython = Join-Path $Bin "python$Exe"

function Say([string]$Text) { Write-Host "==> $Text" -ForegroundColor Cyan }
function Stop-With([string]$Text) { Write-Host ''; Write-Host $Text -ForegroundColor Red; exit 1 }
function Invoke-Step([string]$Label, [scriptblock]$Command) {
    & $Command
    if ($LASTEXITCODE -ne 0) { Stop-With "Echec : $Label (code $LASTEXITCODE). Le message ci-dessus donne la raison." }
}

# 1. Valeurs du poste (miroir interne, proxy) et diagnostic d'acces (sans Python)
function Hide-Secret([string]$Url) { $Url -replace '//[^@/]+@', '//***@' }  # identifiant et jeton jamais affiches
$ValuesNote = 'pas de fichier valeurs-bnp.psd1 a la racine du depot (modele : valeurs-bnp.example.psd1)'
if (Test-Path -LiteralPath 'valeurs-bnp.psd1') {
    try {
        $values = Import-PowerShellDataFile 'valeurs-bnp.psd1'
        $ValuesNote = 'valeurs-bnp.psd1 lu'
        if (-not $IndexUrl -and $values.ContainsKey('PYPI_MIRROR')) {
            if ("$($values.PYPI_MIRROR)" -match 'https?://[^\s''"]+') { $IndexUrl = $Matches[0] }
            else { $ValuesNote = 'valeurs-bnp.psd1 lu, mais PYPI_MIRROR ne contient pas d''adresse https://' }
        }
        if (-not $Proxy -and $values.ContainsKey('PIP_PROXY') -and "$($values.PIP_PROXY)" -match 'https?://[^\s''"]+') { $Proxy = $Matches[0] }
    } catch { $ValuesNote = "valeurs-bnp.psd1 illisible : $(Hide-Secret $_.Exception.Message) (verifier les apostrophes autour de l'adresse)" }
}
# Le modele rempli sur place ne sert a rien : il porte un autre nom, et une livraison le remplacerait.
if (-not (Test-Path -LiteralPath 'valeurs-bnp.psd1') -and (Test-Path -LiteralPath 'valeurs-bnp.example.psd1') -and
    (Select-String -LiteralPath 'valeurs-bnp.example.psd1' -Pattern 'PYPI_MIRROR\s*=\s*''https?://[^.]' -Quiet)) {
    $ValuesNote = 'le modele valeurs-bnp.example.psd1 a ete rempli, mais seul valeurs-bnp.psd1 est lu : Rename-Item .\valeurs-bnp.example.psd1 valeurs-bnp.psd1'
}
function Show-Diagnostic {
    Write-Host ''
    Write-Host 'Diagnostic de l''acces aux paquets Python' -ForegroundColor Yellow
    Write-Host "  Fichier de valeurs : $ValuesNote"
    if (-not $IndexUrl) {
        Write-Host '  Miroir : aucun (internet direct). Sans internet sur le poste, l''installation des paquets echouera.'
        Write-Host '    Copy-Item .\valeurs-bnp.example.psd1 .\valeurs-bnp.psd1   puis y ecrire PYPI_MIRROR (ou passer -IndexUrl).'
        return
    }
    Write-Host "  Miroir : $(Hide-Secret $IndexUrl)"
    $hostName = ([Uri]$IndexUrl).Host
    try { $ip = [Net.Dns]::GetHostAddresses($hostName) | Select-Object -First 1; Write-Host "  Nom du serveur : $hostName -> $ip" }
    catch { Write-Host "  Nom du serveur : $hostName introuvable en direct (le navigateur passe sans doute par un proxy : option -Proxy)" }
    # uv installe les paquets, hatchling construit le projet : le miroir doit servir les deux.
    foreach ($package in 'uv', 'hatchling') {
        $probe = ($IndexUrl -replace '//[^@/]+@', '//').TrimEnd('/') + "/$package/"
        try { $r = Invoke-WebRequest -UseBasicParsing -Uri $probe -TimeoutSec 15; Write-Host "  Reponse directe du miroir pour $package : $($r.StatusCode)" }
        catch {
            $code = if ($_.Exception.Response) { [int]$_.Exception.Response.StatusCode } else { 0 }
            if ($code -in 401, 403) { Write-Host "  Reponse directe du miroir pour $package : $code (serveur joignable, connexion demandee : jeton)" }
            elseif ($code -eq 404) { Write-Host "  Reponse directe du miroir pour $package : 404 (le miroir ne sert pas ce paquet : le demander au support)" }
            else { Write-Host "  Reponse directe du miroir pour $package : echec ($($_.Exception.Message))" }
        }
    }
    Write-Host "  Proxy utilise par le script : $(if ($Proxy) { Hide-Secret $Proxy } else { 'aucun' })"
    try {
        $ie = Get-ItemProperty 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings' -ErrorAction Stop
        if ($ie.ProxyEnable -eq 1 -and $ie.ProxyServer) { Write-Host "  Proxy du navigateur : $($ie.ProxyServer)  -> essayer -Proxy http://$($ie.ProxyServer -replace '^.*?=|;.*$', '')" }
        if ($ie.AutoConfigURL) { Write-Host "  Configuration automatique du proxy : $($ie.AutoConfigURL) (demander l'adresse du proxy au support)" }
    } catch { }
}
if ($Diagnostic) { Show-Diagnostic; exit 0 }

# 2. Trouver Python 3.14 ou plus recent (l'alias du Microsoft Store n'est pas un vrai Python)
function Find-Python {
    foreach ($candidate in @(@('python'), @('py', '-3'), @('python3'))) {
        $cmd = Get-Command $candidate[0] -ErrorAction SilentlyContinue
        if (-not $cmd -or $cmd.Source -like '*\WindowsApps\*') { continue }
        $args1 = @($candidate | Select-Object -Skip 1)
        $version = & $cmd.Source @args1 -c "import sys; print('.'.join(map(str, sys.version_info[:2])))" 2>$null
        if ($LASTEXITCODE -eq 0 -and $version) { return @{ Path = $cmd.Source; Args = $args1; Version = "$version".Trim() } }
    }
    return $null
}
# Un .venv fait avec un Python plus ancien que 3.14 (postes installes avant le 25/11/2026) est refait : la banque ne
# supporte plus le 3.13, et les paquets ne s'y installent plus.
if (Test-Path -LiteralPath $VenvPython) {
    & $VenvPython -c "import sys; sys.exit(sys.version_info < (3, 14))" 2>$null
    if ($LASTEXITCODE -ne 0) {
        Say 'Environnement .venv fait avec un Python plus ancien que 3.14 : il est refait'
        Remove-Item -LiteralPath (Join-Path $Repo '.venv') -Recurse -Force
    }
}
if (-not (Test-Path -LiteralPath $VenvPython)) {
    $py = Find-Python
    if (-not $py) {
        Stop-With ("Python introuvable. Installer Python 3.14 ou plus recent (catalogue logiciel de la banque), en cochant " +
                   "'Add python.exe to PATH', puis fermer et rouvrir PowerShell.")
    }
    $major, $minor = $py.Version.Split('.') | ForEach-Object { [int]$_ }
    if ($major -lt 3 -or ($major -eq 3 -and $minor -lt 14)) { Stop-With "Python $($py.Version) trouve : il faut 3.14 ou plus recent." }
    Say "Python $($py.Version) : creation de l'environnement .venv"
    $venvArgs = @($py.Args) + @('-m', 'venv', '.venv')
    Invoke-Step 'creation de .venv' { & $py.Path @venvArgs }
}

# 3. Paquets : installes par uv au premier lancement et quand pyproject.toml change
$sha = [Security.Cryptography.SHA256]::Create()
$wanted = ([BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes((Join-Path $Repo 'pyproject.toml'))))).Replace('-', '')
$marker = Join-Path (Join-Path $Repo '.venv') 'installed-pyproject.txt'
$extras = '.[web]'
$Lock = Join-Path $Repo 'uv.lock'
# uv.lock fige les versions : le marqueur en tient compte, sinon un verrou plus recent ne reinstallerait rien.
if (Test-Path -LiteralPath $Lock) {
    $wanted = "$wanted-" + ([BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($Lock)))).Replace('-', '')
}
$wanted = "$wanted-$extras-uv"
$done = if (Test-Path -LiteralPath $marker) { ([IO.File]::ReadAllText($marker)).Trim() } else { '' }
if ($done -ne $wanted) {
    # Miroir et proxy passent par l'environnement, jamais par la ligne de commande : le jeton qui peut se
    # trouver dans l'adresse n'apparait alors ni dans les traces, ni dans la liste des processus du poste.
    $env:UV_PYTHON_DOWNLOADS = 'never'          # le poste n'a pas internet : uv se sert du Python deja installe
    if ($IndexUrl) { $env:UV_INDEX_URL = $IndexUrl; $env:PIP_INDEX_URL = $IndexUrl }
    if ($Proxy) { $env:HTTP_PROXY = $Proxy; $env:HTTPS_PROXY = $Proxy; $env:PIP_PROXY = $Proxy }

    # Les paquets sont installes par uv, comme partout ailleurs sur ce projet. uv n'est pas livre avec Python :
    # s'il est deja sur le poste on s'en sert, sinon on le pose dans .venv par le meme miroir que les paquets.
    # C'est le seul endroit ou pip sert encore, et seulement pour aller chercher uv.
    $Uv = Join-Path $Bin "uv$Exe"
    if (-not (Test-Path -LiteralPath $Uv)) {
        $onPath = Get-Command 'uv' -ErrorAction SilentlyContinue
        if ($onPath) { $Uv = $onPath.Source; Say "uv trouve sur le poste : $($onPath.Source)" }
        else {
            Say 'Installation de uv (l''installeur de paquets)'
            & $VenvPython @('-m', 'pip', 'install', '--disable-pip-version-check', 'uv')
            if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $Uv)) {
                Show-Diagnostic
                Stop-With ("Echec : installation de uv (code $LASTEXITCODE). Le miroir doit servir le paquet uv ; " +
                           "envoyer les lignes ci-dessus au support (le jeton y est masque).")
            }
        }
    }

    # Les versions viennent de uv.lock, celles que le poste de developpement a figees : le poste installe la meme chose, et non
    # ce que le miroir a de plus recent le jour ou on lance. uv ecrit d'abord le verrou en liste de versions.
    # Sans empreintes : le miroir interne peut reconstruire un paquet, et une empreinte qui ne correspond pas
    # arreterait tout pour une difference qui ne change rien. Les versions, elles, sont exactes.
    $locked = $false
    $Frozen = Join-Path (Join-Path $Repo '.venv') 'paquets-verrouilles.txt'
    if (Test-Path -LiteralPath $Lock) {
        $exportArgs = @('export', '--frozen', '--no-emit-project', '--no-hashes', '--quiet', '-o', $Frozen)
        if ($extras -match '\[(.+)\]') { foreach ($name in $Matches[1].Split(',')) { $exportArgs += @('--extra', $name.Trim()) } }
        & $Uv @exportArgs
        $locked = ($LASTEXITCODE -eq 0 -and (Test-Path -LiteralPath $Frozen))
        if (-not $locked) {
            Write-Host '  uv.lock n''a pas pu etre lu : les versions seront resolues librement.' -ForegroundColor Yellow
        }
    }
    # pip install -r, et non pip sync : sync desinstallerait tout ce qui n'est pas dans le verrou, dont le uv
    # pose dans .venv, que Windows ne laisse pas supprimer pendant qu'il tourne.
    # Certificats de la banque, pris dans le magasin de Windows : --system-certs depuis que uv a deprecie --native-tls
    # (07/10/2026, avertissement sur le poste) ; --native-tls pour un uv plus ancien deja installe sur le poste.
    $TlsFlag = '--native-tls'
    if ($OnWindows) {
        try { $aide = & { $ErrorActionPreference = 'Continue'; & $Uv pip install --help 2>&1 | Out-String }; if ($aide.Contains('--system-certs')) { $TlsFlag = '--system-certs' } } catch { }
    }
    $uvArgs = if ($locked) { @('pip', 'install', '--python', $VenvPython, '-r', $Frozen) }
              else { @('pip', 'install', '--python', $VenvPython, '-e', $extras) }
    if ($OnWindows) { $uvArgs += $TlsFlag }
    $depuis = if ($IndexUrl) { "depuis le miroir $(Hide-Secret $IndexUrl)" } else { 'depuis internet (quelques minutes la premiere fois)' }
    Say $(if ($locked) { "Installation des paquets aux versions de uv.lock, $depuis" } else { "Installation des paquets $depuis" })
    if ($Proxy) { Say "Par le proxy $(Hide-Secret $Proxy)" }
    & $Uv @uvArgs
    if ($LASTEXITCODE -ne 0) {
        Show-Diagnostic
        Stop-With "Echec : installation des paquets (code $LASTEXITCODE). Voir le diagnostic ci-dessus ; envoyer ces lignes (le jeton y est masque)."
    }
    if ($locked) {
        # Le verrou ne porte que les dependances : le projet lui-meme s'installe ensuite, sans y toucher.
        $projectArgs = @('pip', 'install', '--python', $VenvPython, '--no-deps', '-e', '.')
        if ($OnWindows) { $projectArgs += $TlsFlag }
        & $Uv @projectArgs
        if ($LASTEXITCODE -ne 0) {
            Show-Diagnostic
            Stop-With "Echec : installation du projet lui-meme (code $LASTEXITCODE). Voir le diagnostic ci-dessus."
        }
    }
    [IO.File]::WriteAllText($marker, $wanted)
}

# 3 bis. Librairie du CTO Office (06/10/2026) : sso-cib (SSO) n'est que sur les
# depots de la banque ; le depot en designe une doublure pour le poste de developpement, jamais installee ici (extra
# sso non demande ci-dessus). Les vrais paquets sont cherches dans chaque depot connu du poste : le miroir, puis
# les depots de deploiement-bnp.psd1 (07/10/2026 : le miroir repondait 403, acces refuse, et ces paquets vivent souvent
# dans le depot de l'equipe), avec l'identifiant du miroir quand c'est le meme serveur. Sans bloquer : s'il en manque un,
# l'application tourne sans lui (ito-production-service-management check le dit), et il est recherche a chaque lancement jusqu'a ce qu'il arrive
# (un droit de lecture accorde plus tard est pris tout seul). Jamais depuis internet : ces noms y sont libres.
$BankRetry = Join-Path (Join-Path $Repo '.venv') 'banque-a-reprendre.txt'
if ($IndexUrl -and ($done -ne $wanted -or (Test-Path -LiteralPath $BankRetry))) {
    if (-not $Uv) {
        $Uv = Join-Path $Bin "uv$Exe"
        if (-not (Test-Path -LiteralPath $Uv)) { $onPath = Get-Command 'uv' -ErrorAction SilentlyContinue; $Uv = if ($onPath) { $onPath.Source } else { $null } }
    }
    if (-not $TlsFlag) {
        $TlsFlag = '--native-tls'
        if ($OnWindows -and $Uv) {
            try { $aide = & { $ErrorActionPreference = 'Continue'; & $Uv pip install --help 2>&1 | Out-String }; if ($aide.Contains('--system-certs')) { $TlsFlag = '--system-certs' } } catch { }
        }
    }
    $indexes = @($IndexUrl)
    $login = [regex]::Match($IndexUrl, '^https?://([^@/]+)@([^/]+)')
    $deploiement = Join-Path $(if ($env:USERPROFILE) { $env:USERPROFILE } else { $HOME }) 'deploiement-bnp.psd1'
    if (Test-Path -LiteralPath $deploiement) {
        try { $deploy = Import-PowerShellDataFile $deploiement } catch { $deploy = @{} }
        foreach ($url in @("$($deploy.UV_INDEX)" -split '\s+' | Where-Object { $_ -match '^https?://[^@/]+/' })) {
            if ($login.Success -and ([Uri]$url).Authority -eq $login.Groups[2].Value) {
                $parts = [regex]::Match($url, '^(https?://)(.*)$'); $url = $parts.Groups[1].Value + $login.Groups[1].Value + '@' + $parts.Groups[2].Value
            }
            $indexes += $url
        }
    }
    $seen = @{}; $indexes = @($indexes | Where-Object { $k = (Hide-Secret $_).TrimEnd('/'); if ($seen.ContainsKey($k)) { $false } else { $seen[$k] = $true; $true } })
    if ($Proxy) { $env:HTTP_PROXY = $Proxy; $env:HTTPS_PROXY = $Proxy }
    $before = $env:UV_INDEX_URL; $missing = @()
    try {
        foreach ($bank in @(,@('sso-cib', 'SSO de la banque'))) {
            $tries = @(); $found = $false
            foreach ($index in $indexes) {
                # l'adresse (et son jeton) passe par l'environnement, jamais par la ligne de commande
                $env:UV_INDEX_URL = $index
                $bankArgs = @('pip', 'install', '--python', $VenvPython, $bank[0])
                if ($OnWindows) { $bankArgs += $TlsFlag }
                $out = & { $ErrorActionPreference = 'Continue'; & $Uv @bankArgs 2>&1 | Out-String }
                if ($LASTEXITCODE -eq 0) { Say "$($bank[0]) ($($bank[1])) installe depuis $(Hide-Secret $index)"; $found = $true; break }
                $why = if ($out -match '\b403\b') { 'acces refuse (403)' } elseif ($out -match '\b401\b') { 'identifiant refuse (401)' }
                       elseif ($out -match 'not found in the package registry') { 'absent' } else { 'echec' }
                $tries += ('{0} dans {1}' -f $why, (Hide-Secret $index))
            }
            if (-not $found) {
                $missing += $bank[0]
                Write-Host ("  {0} indisponible ({1}) : {2}." -f $bank[0], $bank[1], ($tries -join ' ; ')) -ForegroundColor Yellow
            }
        }
    } finally { if ($null -eq $before) { Remove-Item Env:UV_INDEX_URL -ErrorAction SilentlyContinue } else { $env:UV_INDEX_URL = $before } }
    if ($missing) {
        Write-Host '  L''application tourne sans (ito-production-service-management check le dit). Un 403 se regle par le droit de lecture sur l''Artifactory (CTO Office) ; nouvel essai a chaque lancement.' -ForegroundColor Yellow
        [IO.File]::WriteAllText($BankRetry, ($missing -join "`n"))
    } elseif (Test-Path -LiteralPath $BankRetry) { Remove-Item -LiteralPath $BankRetry -Force }
}

# 4. Reglages et base
if (-not (Test-Path -LiteralPath '.env')) { Copy-Item '.env.example' '.env'; Say '.env cree depuis .env.example' }
New-Item -ItemType Directory -Force -Path (Join-Path $Repo 'data') | Out-Null
# --debut-base-postgres-- (lanceurs-poste.py le traduit d'un bloc : seul $PosteSchema change d'une appli a l'autre)
# La base (18/11/2026, le responsable du kit : tout sur PostgreSQL ; ITO Production Service Management le 25/11/2026, lot 80, le serveur de bases de dev de la banque) : les cinq variables
# DB_POSTGRES_* que donne l'equipe de la banque, remplies dans .env (jamais dans le depot ni dans valeurs-bnp.psd1, jamais
# affichees avec le mot de passe) ; le poste travaille dans le schema du serveur de dev, cree par init-db si
# le compte le peut. Une adresse SQLite d'avant est retiree de .env : elle passerait avant les cinq variables.
$PosteSchema = 'ito_production_service_management'
$EnvPath = Join-Path $Repo '.env'
function Get-EnvValue([string]$Key) {
    foreach ($line in [IO.File]::ReadAllLines($EnvPath)) {
        if ($line -match "^\s*$Key\s*=(.*)$") { return $Matches[1].Trim().Trim('"', "'") }
    }
    return ''
}
function Test-EnvKey([string]$Key) { [bool](Select-String -LiteralPath $EnvPath -Pattern "^\s*$Key\s*=" -Quiet) }
function Set-EnvValue([string]$Key, [string]$Value) {  # la ligne remplacee dans .env, ajoutee sinon
    $lines = New-Object 'Collections.Generic.List[string]'
    $done = $false
    foreach ($line in [IO.File]::ReadAllLines($EnvPath)) {
        if (-not $done -and $line -match "^\s*$Key\s*=") { $lines.Add("$Key=$Value"); $done = $true } else { $lines.Add($line) }
    }
    if (-not $done) { $lines.Add("$Key=$Value") }
    [IO.File]::WriteAllLines($EnvPath, $lines, (New-Object Text.UTF8Encoding($false)))
}
$database = Get-EnvValue 'DATABASE_URL'
if ($database -match '^sqlite:' -or $database -match 'change-me@') {
    Set-EnvValue 'DATABASE_URL' ''; $database = ''
    Say 'Ancienne DATABASE_URL retiree de .env : la base est sur le PostgreSQL de la banque (DB_POSTGRES_*)'
}
$BankKeys = @('DB_POSTGRES_HOST', 'DB_POSTGRES_PORT', 'DB_POSTGRES_DATABASE', 'DB_POSTGRES_USER', 'DB_POSTGRES_PASSWORD')
foreach ($key in $BankKeys) { if (-not (Test-EnvKey $key)) { Set-EnvValue $key '' } }  # les lignes a remplir, dans .env
$missing = @($BankKeys | Where-Object { $_ -ne 'DB_POSTGRES_PORT' -and -not (Get-EnvValue $_) })
if (-not $database -and $missing) {
    Stop-With ("La base de ITO Production Service Management est sur le serveur PostgreSQL de developpement de la banque : remplir dans $EnvPath`n" +
               "    DB_POSTGRES_HOST=, DB_POSTGRES_PORT= (5432 si vide), DB_POSTGRES_DATABASE=, DB_POSTGRES_USER=, DB_POSTGRES_PASSWORD=`n" +
               "(manque : $($missing -join ', ')), puis relancer.")
}
# Le poste travaille dans le schema du serveur de dev, ito_production_service_management (comme Data, 19/11/2026, le responsable du kit : "pas besoin d'avoir
# une base pour mes tests locaux, je testerai que sur le serveur"). -Reset ne touche jamais a la base du
# serveur (10/10/2026, le responsable du kit : "on fait bien gaffe a jamais supprimer cette base").
$schemaBefore = Get-EnvValue 'DATABASE_SCHEMA'
if (-not $schemaBefore) {
    Set-EnvValue 'DATABASE_SCHEMA' $PosteSchema
    if ($schemaBefore) { Say "Schema $schemaBefore laisse tel quel ; le poste travaille dans $PosteSchema, celui du serveur de dev" }
}
if ($Reset) { Say "-Reset ne touche pas a la base du serveur : le schema $(Get-EnvValue 'DATABASE_SCHEMA') reste tel quel" }
$where = if ($database) { Hide-Secret $database } else {
    '{0}@{1}:{2}/{3}' -f (Get-EnvValue 'DB_POSTGRES_USER'), (Get-EnvValue 'DB_POSTGRES_HOST'), $(if (Get-EnvValue 'DB_POSTGRES_PORT') { Get-EnvValue 'DB_POSTGRES_PORT' } else { '5432' }), (Get-EnvValue 'DB_POSTGRES_DATABASE')
}
Say "Base : $where, schema $(Get-EnvValue 'DATABASE_SCHEMA') (mot de passe jamais affiche)"
# --fin-base-postgres--
$Cli = Join-Path $Bin "ito-production-service-management$Exe"
# L'ancienne base du poste (data\ito_production_service_management.db) n'est que lue : init-db la reprend sur un schema vide, verifie ce qu'il
# a ecrit, puis la laisse telle quelle (lot 80). -Vide, -Reset et -SansAnnee ne touchent pas a la base du serveur.
$Db = Join-Path (Join-Path $Repo 'data') 'ito_production_service_management.db'
if ($Vide -or $SansAnnee) {
    Say '-Vide et -SansAnnee ne touchent pas a la base du serveur : son schema reste tel quel'
}
if (Test-Path -LiteralPath $Db) {
    Say 'Ancienne base du poste (data\ito_production_service_management.db) : reprise par init-db si le schema est vide, laissee telle quelle'
}
Say 'Base : creation ou mise a jour'
Invoke-Step 'creation de la base' { & $Cli init-db }
# Un schema sans personne (un premier lancement) : l'administrateur technique seul, pour ouvrir l'application. Un schema
# ou quelqu'un existe n'est pas touche.
Invoke-Step 'administrateur technique' { & $Cli seed-demo --if-empty --empty }
if ($SetupOnly) { Say 'Pret. Relancer sans -SetupOnly pour demarrer.'; exit 0 }

# 5. Lancer, ouvrir le navigateur quand l'application repond
$Url = "http://localhost:$Port"
# Ce que l'application lira dans .env (08/10/2026) : le chemin du fichier, et l'adresse qu'elle se donne. Un .env cree
# avant la livraison 72 dit encore localhost:8000 (le port du serveur, pas celui du poste) : l'adresse est remise sur
# le port lance, par une variable du seul processus de l'application (elle gagne sur .env), le fichier n'est pas touche.
$EnvFile = Join-Path $Repo '.env'
$EnvValues = @{}
foreach ($line in (Get-Content -LiteralPath $EnvFile -Encoding UTF8 -ErrorAction SilentlyContinue)) {
    if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$') { $EnvValues[$Matches[1]] = $Matches[2].Trim().Trim('"').Trim("'") }
}
# Ou changer un reglage, et comment relancer apres (consigne du 08/10/2026 : "je veux voir clairement ou sont les
# variables a modifier et comment lancer l'app si je dois l'arreter apres un changement de variable")
$Relaunch = 'powershell -ExecutionPolicy Bypass -File "{0}"' -f (Join-Path $PSScriptRoot 'lancer-local.ps1')
Write-Host ''
Write-Host '  Reglages de l''application (lus au demarrage seulement) :' -ForegroundColor Yellow
Write-Host "      $EnvFile"
Write-Host "      pour le modifier :  notepad `"$EnvFile`""
Write-Host '  Apres un changement : Ctrl+C dans cette fenetre pour arreter, puis relancer :' -ForegroundColor Yellow
Write-Host "      $Relaunch"
Write-Host ''
$BaseUrl = [string]$EnvValues['APP_BASE_URL']
if ($BaseUrl -match '^https?://(localhost|127\.0\.0\.1)(:\d+)?/?$' -and $BaseUrl.TrimEnd('/') -ne $Url) {
    $env:APP_BASE_URL = $Url
    Say "APP_BASE_URL de .env ($BaseUrl) remplace par $Url, le port lance"
}
$TeamsTest = if ($env:TEAMS_TEST_RECIPIENT) { $env:TEAMS_TEST_RECIPIENT } else { [string]$EnvValues['TEAMS_TEST_RECIPIENT'] }
if ($TeamsTest) { Say "Teams en test : chaque conversation s'ouvre vers $TeamsTest (TEAMS_TEST_RECIPIENT)" }
else { Say 'Teams : chaque conversation s''ouvre vers la personne (TEAMS_TEST_RECIPIENT vide)' }
Say "Demarrage sur $Url  (Ctrl+C pour arreter)"
# -WorkingDirectory est indispensable : sans lui, Start-Process demarre uvicorn dans le dossier courant du
# processus, qui ne suit pas le Set-Location du script : l'application lisait alors un autre .env et un autre dossier
# data que ceux que seed-demo venait de remplir : ecran de connexion vide, puis 401.
$server = Start-Process -FilePath (Join-Path $Bin "uvicorn$Exe") -NoNewWindow -PassThru -WorkingDirectory $Repo `
    -ArgumentList @('ito_production_service_management.ui_web.app:create_app', '--factory', '--host', '127.0.0.1', '--port', "$Port")
$ready = $false
for ($i = 0; $i -lt 60 -and -not $server.HasExited; $i++) {
    try { Invoke-WebRequest -UseBasicParsing -Uri "$Url/health" -TimeoutSec 2 | Out-Null; $ready = $true; break } catch { Start-Sleep -Milliseconds 500 }
}
if (-not $ready) {
    if (-not $server.HasExited) { Stop-Process -Id $server.Id -Force }
    Stop-With "L'application n'a pas demarre (port $Port deja pris ? relancer avec -Port 8010). Le message ci-dessus donne la raison."
}
Write-Host ''
Write-Host "ITO Production Service Management tourne sur $Url : ouverte comme CF-HQ (finance centrale) ; View as pour changer de personne." -ForegroundColor Green
Write-Host "Reglages : $EnvFile  -  apres un changement, Ctrl+C ici puis : $Relaunch" -ForegroundColor Yellow
if (-not $NoBrowser -and $OnWindows) { Start-Process $Url }
try { Wait-Process -Id $server.Id } finally { if (-not $server.HasExited) { Stop-Process -Id $server.Id -Force } }
