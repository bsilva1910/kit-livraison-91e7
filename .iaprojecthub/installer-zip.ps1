<#
Installe sur le poste les applications du kit qu'un zip kit-livraison-*.zip apporte (Windows PowerShell 5.1 ou 7).

Le zip vient du depot public cree a la demande (tools/depot-public.py, page du depot : Code puis Download ZIP). Ce
script voyage dedans (.iaprojecthub/installer-zip.ps1) et le bloc que donne le README du depot (BLOC_ZIP de
depot-public.py) le lance. Il ne connait aucune application : chaque dossier du zip porte sa fiche (.iaprojecthub/manifest.json :
projet, livraison, date, fichiers), au format des blocs colles.

  1. Resume, avant d'ecrire quoi que ce soit : par projet, livraison installee, nouvelle livraison, connexion (SSO
     actif ou View as) et variables d'environnement (lues comme l'application les lira : .env, puis Windows qui gagne).
  2. Accord, puis installation (un fichier modifie sur le poste n'est jamais ecrase, .env, data, .venv,
     valeurs-bnp.psd1 et les dossiers de config propres au poste jamais touches, meme suivi que les blocs colles),
     preparation (lancer-local.ps1 -SetupOnly), verdict de l'application (sa commande check), puis un onglet
     PowerShell par projet, titre "<projet> L<livraison>", qui le lance.
  3. Rien de nouveau a installer : propose le zip de deploiement pour l'integrateur (zip-livraison.ps1 de chaque
     projet ; plus d identifiant ni de jeton depuis le 08/10/2026).

Variables : la liste est celle du .env.example de chaque projet.
  KEY=valeur                         demandee (la valeur du modele sert de defaut ; vide ou __NOM__ = facultative)
  # KEY=                             facultative, montree avec -Detail
  # KEY=   (si AUTH_MODE=sso)        demandee seulement dans ce cas
  # KEY=   (machine, si X=true)      a poser dans Windows seulement, jamais dans .env

  -Source <dossier>      le zip ouvert (par defaut : le dossier au-dessus de ce script)
  -Zip <fichier>         le zip, pour le dire dans le resume
  -Base <dossier>        ou installer (par defaut : le dossier local du profil, C:\Users\<toi>)
  -Detail                montre toutes les variables, pas seulement celles a regarder
  -Installer oui|non     repond a la question sans la poser
  -ZipServeur oui|non    idem pour le zip de deploiement
  -SansPreparer          installe seulement : ni preparation, ni check, ni onglet (essais)
#>
param(
    [string]$Source = '',
    [string]$Zip = '',
    [string]$Base = '',
    [switch]$Detail,
    [ValidateSet('', 'oui', 'non')][string]$Installer = '',
    [ValidateSet('', 'oui', 'non')][string]$ZipServeur = '',
    [switch]$SansPreparer
)
$ErrorActionPreference = 'Stop'
if (-not $Source) { $Source = Split-Path -Parent $PSScriptRoot }
$Source = (Resolve-Path -LiteralPath $Source).ProviderPath.TrimEnd('\', '/')
$OnWindows = [IO.Path]::DirectorySeparatorChar -eq '\'
$Exe = (Get-Process -Id $PID).Path
$utf8 = New-Object Text.UTF8Encoding($false)
$sha = [Security.Cryptography.SHA256]::Create()
function Get-Hex([byte[]]$Bytes) { ([BitConverter]::ToString($sha.ComputeHash($Bytes))).Replace('-', '').ToLowerInvariant() }
function Stop-With([string]$Text) { Write-Host ''; Write-Host $Text -ForegroundColor Red; exit 1 }
function Banner([string]$Text, [string]$Color) { Write-Host ''; Write-Host ("########  {0}  ########" -f $Text) -ForegroundColor White -BackgroundColor $Color }
function Ask([string]$Question, [bool]$Default, [string]$Given) {
    if ($Given) { return $Given -eq 'oui' }
    $reponse = Read-Host ("{0} {1}" -f $Question, $(if ($Default) { '(O/n)' } else { '(o/N)' }))
    if (-not $reponse) { return $Default }
    return $reponse.Trim().ToLower().StartsWith('o') -or $reponse.Trim().ToLower().StartsWith('y')
}

# --- Ou vit le poste : un dossier local, jamais un lecteur reseau -----------------------------------------------------
function Test-LocalPath([string]$Path) {
    if ([string]::IsNullOrWhiteSpace($Path)) { return $false }
    if ($Path.StartsWith('\\')) { return $false }
    $root = [IO.Path]::GetPathRoot($Path)
    if (-not $root) { return $false }
    $drive = Get-PSDrive -Name $root.Substring(0, 1) -ErrorAction SilentlyContinue
    if ($drive -and $drive.DisplayRoot -and $drive.DisplayRoot.StartsWith('\\')) { return $false }
    return $true
}
function Get-LocalRoots {
    $candidats = @()
    if ($env:USERPROFILE) { $candidats += $env:USERPROFILE }
    if ($env:LOCALAPPDATA) { $candidats += (Split-Path -Parent (Split-Path -Parent $env:LOCALAPPDATA)); $candidats += $env:LOCALAPPDATA }
    if ($env:USERNAME) { $candidats += (Join-Path 'C:\Users' $env:USERNAME) }
    @($candidats | Where-Object { $_ -and (Test-LocalPath $_) -and (Test-Path -LiteralPath $_) } | Select-Object -Unique)
}
$Roots = @(if ($Base) { $Base } else { Get-LocalRoots })
if (-not $Roots) { Stop-With 'Aucun dossier local trouve sur ce poste : relancer avec -Base C:\Users\<toi>.' }
function Find-Target([string]$Project) {
    foreach ($r in $Roots) {
        $d = Join-Path $r $Project
        if (Test-Path -LiteralPath (Join-Path (Join-Path $d '.iaprojecthub') 'state.json')) { return $d }
    }
    return (Join-Path $Roots[0] $Project)
}

# --- Variables d'environnement : comme l'application les lira (.env, puis Windows qui gagne) ------------------------
function Read-EnvFile([string]$Path) {
    $values = @{}
    if (-not (Test-Path -LiteralPath $Path)) { return $values }
    foreach ($raw in [IO.File]::ReadAllLines($Path)) {
        $line = $raw.Trim()
        if (-not $line -or $line.StartsWith('#') -or $line.IndexOf('=') -lt 0) { continue }
        $i = $line.IndexOf('=')
        $values[$line.Substring(0, $i).Trim()] = $line.Substring($i + 1).Trim().Trim('"').Trim("'")
    }
    return $values
}
function Read-Spec([string]$Path) {
    $spec = [ordered]@{}
    if (-not (Test-Path -LiteralPath $Path)) { return $spec }
    foreach ($raw in [IO.File]::ReadAllLines($Path)) {
        $active = [regex]::Match($raw, '^\s*([A-Z][A-Z0-9_]*)\s*=(.*)$')
        $comment = [regex]::Match($raw, '^\s*#\s*([A-Z][A-Z0-9_]*)\s*=(.*)$')
        $m = if ($active.Success) { $active } elseif ($comment.Success) { $comment } else { $null }
        if (-not $m) { continue }
        $key = $m.Groups[1].Value; $rest = $m.Groups[2].Value
        $machine = $false; $ifKey = ''; $ifValue = ''
        $note = [regex]::Match($rest, '\(([^()]*)\)\s*$')
        if ($comment.Success -and $note.Success) {
            foreach ($part in $note.Groups[1].Value.Split(',')) {
                $p = $part.Trim()
                if ($p -eq 'machine') { $machine = $true }
                $cond = [regex]::Match($p, '^si\s+([A-Z][A-Z0-9_]*)\s*=\s*(\S+)$')
                if ($cond.Success) { $ifKey = $cond.Groups[1].Value; $ifValue = $cond.Groups[2].Value }
            }
            $rest = $rest.Substring(0, $note.Index)
        }
        $item = [pscustomobject]@{ Key = $key; Default = $rest.Trim().Trim('"').Trim("'"); Active = $active.Success
                                   Machine = $machine; IfKey = $ifKey; IfValue = $ifValue }
        # une ligne active l'emporte sur une ligne commentee, une ligne annotee sur une ligne commentee sans annotation
        if (-not $spec.Contains($key) -or ($active.Success -and -not $spec[$key].Active) -or
            (-not $spec[$key].Active -and -not $spec[$key].Machine -and -not $spec[$key].IfKey -and ($machine -or $ifKey))) { $spec[$key] = $item }
    }
    return $spec
}
function Get-WinValue([string]$Key, [string]$Scope) {
    try { return [Environment]::GetEnvironmentVariable($Key, $Scope) } catch { return $null }
}
function Test-Secret([string]$Key) { $Key -match 'SECRET|PASSWORD|PWD|TOKEN|KEY' }
function Get-Variables([string]$EnvFile, [string]$ExampleFile, [bool]$FirstTime) {
    $spec = Read-Spec $ExampleFile
    $dotenv = if ($FirstTime) { Read-EnvFile $ExampleFile } else { Read-EnvFile $EnvFile }
    $dotLabel = if ($FirstTime) { '.env (modele)' } else { '.env' }
    $rows = @{}
    foreach ($key in $spec.Keys) {
        $s = $spec[$key]
        $proc = Get-WinValue $key 'Process'; $user = Get-WinValue $key 'User'; $mach = Get-WinValue $key 'Machine'
        $file = if ($dotenv.ContainsKey($key)) { $dotenv[$key] } else { '' }
        $value = ''; $origin = 'nulle part'
        if ($proc) {
            $value = $proc
            $origin = if ($user -eq $proc) { 'Windows (compte)' } elseif ($mach -eq $proc) { 'Windows (machine)' } else { 'cette console' }
        } elseif ($file -and -not $s.Machine) { $value = $file; $origin = $dotLabel }
        $rows[$key] = [pscustomobject]@{ Spec = $s; Value = $value; Origin = $origin; File = $file; Proc = $proc; User = $user; Machine = $mach }
    }
    function Get-Effective([string]$Key) {
        if ($rows.ContainsKey($Key) -and $rows[$Key].Value) { return $rows[$Key].Value }
        if ($rows.ContainsKey($Key)) { return $rows[$Key].Spec.Default }
        $p = Get-WinValue $Key 'Process'; if ($p) { return $p }
        return ''
    }
    $problems = @(); $infos = @()
    foreach ($key in $spec.Keys) {
        $r = $rows[$key]; $s = $r.Spec
        $missing = -not $r.Value -or $r.Value.StartsWith('__')
        $note = ''
        # demandee : par une condition du modele (si AUTH_MODE=sso...), ou parce qu'elle se pose dans Windows
        $why = ''
        if ($s.IfKey) { if ((Get-Effective $s.IfKey) -eq $s.IfValue) { $why = 'demandee car {0}={1}' -f $s.IfKey, $s.IfValue } }
        elseif ($s.Machine) { $why = 'demandee' }
        if ($why -and $missing) {
            $note = if ($s.Machine) { 'absente ({0}) : a poser dans Windows (variable de compte ou de machine)' -f $why }
                    else { 'absente ({0}) : a mettre dans .env ou dans Windows' -f $why }
        }
        # une ligne active du modele absente de .env (arrivee avec une livraison) : l'application prend son defaut. Une
        # valeur entre doubles soulignes vient de valeurs-bnp.psd1 du poste : rien a dire.
        if (-not $why -and $missing -and $s.Active -and $s.Default -and $s.Default -notmatch '^__[A-Z0-9_]+__$') {
            $infos += [pscustomobject]@{ Key = $key; Note = ('absente de .env : l''application prend son defaut (le modele propose {0})' -f $(if (Test-Secret $key) { 'une valeur' } else { $s.Default })) }
        }
        if ($s.Machine -and $r.File) { $note = 'dans .env alors qu''elle se pose dans Windows : la retirer de .env' }
        elseif ($r.File -and $r.Proc -and $r.File -ne $r.Proc) { $note = 'dans .env et dans Windows ({0}), avec deux valeurs : Windows gagne' -f $r.Origin }
        if (-not $r.Proc -and ($r.User -or $r.Machine)) { $note = 'posee dans Windows apres l''ouverture de cette console : fermer PowerShell, le rouvrir, recoller le bloc' }
        if ($note) { $problems += [pscustomobject]@{ Key = $key; Note = $note } }
    }
    $auth = (Get-Effective 'AUTH_MODE').ToLower()
    if (-not $auth) {
        $envName = (Get-Effective 'ENVIRONMENT').ToUpper()
        $auth = if (@('PREPROD', 'PPROD', 'PRD', 'PROD') -contains $envName) { 'sso' } else { 'choose' }
    }
    [pscustomobject]@{ Rows = $rows; Spec = $spec; Problems = $problems; Infos = $infos; Sign = $(if ($auth -eq 'sso') { 'SSO actif' } else { 'View as' }) }
}

# --- 1. Ce que le zip apporte, et le poste -------------------------------------------------------------------------
$Projects = @()
foreach ($dir in @(Get-ChildItem -LiteralPath $Source -Directory | Sort-Object Name)) {
    $manifestPath = Join-Path (Join-Path $dir.FullName '.iaprojecthub') 'manifest.json'
    if (-not (Test-Path -LiteralPath $manifestPath)) { continue }
    $manifest = [IO.File]::ReadAllText($manifestPath) | ConvertFrom-Json
    $target = Find-Target $manifest.project
    $statePath = Join-Path (Join-Path $target '.iaprojecthub') 'state.json'
    $installed = $null
    if (Test-Path -LiteralPath $statePath) { try { $installed = [int](([IO.File]::ReadAllText($statePath) | ConvertFrom-Json).delivery) } catch { } }
    $new = [int]$manifest.delivery
    $state = if ($null -eq $installed) { 'a installer' } elseif ($installed -lt $new) { 'a mettre a jour' } elseif ($installed -eq $new) { 'a jour' } else { 'plus ancienne' }
    $vars = Get-Variables (Join-Path $target '.env') (Join-Path $dir.FullName '.env.example') (-not (Test-Path -LiteralPath (Join-Path $target '.env')))
    $Projects += [pscustomobject]@{ Name = $manifest.project; Dir = $dir.FullName; Manifest = $manifest; Target = $target; Installed = $installed
                                    New = $new; State = $state; Vars = $vars }
}
if (-not $Projects) { Stop-With "Ce zip ne porte aucune application du kit (pas de .iaprojecthub\manifest.json)." }

Write-Host ''
if ($Zip) { $z = Get-Item -LiteralPath $Zip; Write-Host ("Zip {0} ({1})" -f $z.Name, $z.LastWriteTime.ToString('dd/MM/yyyy HH:mm')) -ForegroundColor Cyan }
# colonnes ecrites a la main : Format-Table coupe les titres dans une console etroite
$width = [Math]::Max(6, ($Projects | ForEach-Object { $_.Name.Length } | Measure-Object -Maximum).Maximum)
$line = "  {0,-$width}  {1,-14}  {2,-30}  {3,-10}  {4}"
Write-Host ''
Write-Host ($line -f 'Projet', 'Installee', 'Nouvelle', 'Connexion', 'Variables')
foreach ($p in $Projects) {
    $nouvelle = if ($p.State -eq 'a jour') { 'livraison {0} (deja a jour)' -f $p.New } elseif ($p.State -eq 'plus ancienne') { 'livraison {0} (plus ancienne)' -f $p.New } else { 'livraison {0}' -f $p.New }
    $variables = if ($p.Vars.Problems.Count) { '{0} a regarder' -f $p.Vars.Problems.Count } else { 'ok' }
    Write-Host ($line -f $p.Name, $(if ($null -eq $p.Installed) { 'aucune' } else { 'livraison {0}' -f $p.Installed }), $nouvelle, $p.Vars.Sign, $variables) `
        -ForegroundColor $(if ($p.Vars.Problems.Count) { 'Yellow' } elseif ($p.State -in @('a installer', 'a mettre a jour')) { 'Green' } else { 'Gray' })
}
Write-Host ''
foreach ($p in $Projects) { Write-Host ("  {0} : {1}" -f $p.Name, $p.Target) -ForegroundColor Gray }
foreach ($p in $Projects) {
    foreach ($pb in $p.Vars.Problems) { Write-Host ("  {0} : {1} {2}" -f $p.Name, $pb.Key, $pb.Note) -ForegroundColor Yellow }
    foreach ($i in $p.Vars.Infos) { Write-Host ("  {0} : {1} {2}" -f $p.Name, $i.Key, $i.Note) -ForegroundColor Gray }
    if ($Detail) {
        foreach ($key in $p.Vars.Rows.Keys | Sort-Object) {
            $r = $p.Vars.Rows[$key]
            $shown = if (-not $r.Value) { '-' } elseif (Test-Secret $key) { 'definie (masquee)' } else { $r.Value }
            Write-Host ("  {0,-24} {1,-26} {2,-18} {3}" -f $p.Name, $key, $r.Origin, $shown) -ForegroundColor Gray
        }
    }
}

# --- 2. Installer ---------------------------------------------------------------------------------------------------
function Test-Protected([string]$Path) {
    # propres au poste : jamais ecrits par une livraison (reglages, base, correspondances de colonnes, logo)
    if ($Path.EndsWith('/README.md')) { return $false }
    $Path -eq '.env' -or $Path -eq 'valeurs-bnp.psd1' -or $Path.StartsWith('data/') -or $Path.StartsWith('.venv') -or
        $Path.StartsWith('config/columns/') -or $Path.StartsWith('config/branding/') -or $Path.StartsWith('.llm-backup/')
}
function Install-Project($P) {
    $Target = $P.Target; $manifest = $P.Manifest
    if (-not (Test-LocalPath $Target)) { throw "$Target est sur un lecteur reseau : installation refusee." }
    [void][IO.Directory]::CreateDirectory((Join-Path $Target '.iaprojecthub'))
    $statePath = Join-Path (Join-Path $Target '.iaprojecthub') 'state.json'
    $state = @{}
    if (Test-Path -LiteralPath $statePath) {
        $saved = [IO.File]::ReadAllText($statePath) | ConvertFrom-Json
        foreach ($prop in $saved.files.PSObject.Properties) { $state[$prop.Name] = $prop.Value }
    }
    $values = @{}
    $valuesPath = Join-Path $Target 'valeurs-bnp.psd1'
    if (Test-Path -LiteralPath $valuesPath) { try { $values = Import-PowerShellDataFile $valuesPath } catch { } }
    $textFiles = @{}; foreach ($t in $manifest.text_files) { $textFiles[$t] = $true }
    $report = [ordered]@{ 'Crees' = @(); 'Mis a jour' = @(); 'En conflit' = @(); 'Supprimes' = @(); 'Gardes (modifies chez toi)' = @() }
    $same = 0; $newState = @{}
    foreach ($prop in $manifest.files.PSObject.Properties) {
        $path = $prop.Name
        if (Test-Protected $path) { continue }
        $bytes = [IO.File]::ReadAllBytes([IO.Path]::Combine($P.Dir, $path.Replace('/', [IO.Path]::DirectorySeparatorChar)))
        if ((Get-Hex $bytes) -ne $prop.Value) { throw "$($P.Name) : $path ne correspond pas a la fiche du zip (zip abime ?). Rien de plus n'a ete ecrit." }
        if ($textFiles.ContainsKey($path) -and $values.Count) {
            $text = $utf8.GetString($bytes)
            foreach ($key in $manifest.placeholders) {
                $token = '_' + '_' + $key + '_' + '_'
                if ($text.Contains($token) -and $values.ContainsKey($key)) { $text = $text.Replace($token, [string]$values[$key]) }
            }
            $bytes = $utf8.GetBytes($text)
        }
        $newHash = Get-Hex $bytes
        $local = [IO.Path]::Combine($Target, $path.Replace('/', [IO.Path]::DirectorySeparatorChar))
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
        $local = [IO.Path]::Combine($Target, $path.Replace('/', [IO.Path]::DirectorySeparatorChar))
        if (-not (Test-Path -LiteralPath $local)) { continue }
        if ((Get-Hex ([IO.File]::ReadAllBytes($local))) -eq $state[$path]) { Remove-Item -LiteralPath $local -Force; $report['Supprimes'] += $path }
        else { $report['Gardes (modifies chez toi)'] += $path }
    }
    $saved = [ordered]@{ delivery = [int]$manifest.delivery; date = $manifest.date; source = 'zip'; files = $newState }
    [IO.File]::WriteAllText($statePath, ($saved | ConvertTo-Json -Depth 4), $utf8)
    Write-Host ("  {0} : livraison {1} du {2} installee dans {3} (identiques : {4})" -f $P.Name, $manifest.delivery, $manifest.date, $Target, $same) -ForegroundColor Green
    foreach ($k in $report.Keys) {
        $items = $report[$k]
        if (-not $items.Count) { continue }
        Write-Host ("     {0} : {1}" -f $k, $items.Count) -ForegroundColor $(if ($k -eq 'En conflit') { 'Yellow' } else { 'Gray' })
        if ($k -eq 'En conflit' -or $items.Count -le 10) { $items | ForEach-Object { Write-Host "        $_" -ForegroundColor Gray } }
    }
}
function Get-Cli([string]$Target) {
    $pyproject = Join-Path $Target 'pyproject.toml'
    if (-not (Test-Path -LiteralPath $pyproject)) { return $null }
    $m = [regex]::Match([IO.File]::ReadAllText($pyproject), '(?m)^\[project\.scripts\]\s*\r?\n\s*([A-Za-z0-9_.-]+)\s*=')
    if (-not $m.Success) { return $null }
    $bin = if ($OnWindows) { Join-Path (Join-Path $Target '.venv') 'Scripts' } else { Join-Path (Join-Path $Target '.venv') 'bin' }
    $cli = Join-Path $bin ($m.Groups[1].Value + $(if ($OnWindows) { '.exe' } else { '' }))
    if (Test-Path -LiteralPath $cli) { return $cli }
    return $null
}
function Start-Tab($P) {
    $lanceur = [IO.Path]::Combine($P.Target, 'tools', 'local', 'lancer-local.ps1')
    if (-not (Test-Path -LiteralPath $lanceur)) { return $null }
    $port = [regex]::Match([IO.File]::ReadAllText($lanceur), '\[int\]\$Port\s*=\s*(\d+)').Groups[1].Value
    if ($port) {
        # une version deja lancee sert l'ancien code : on l'arrete d'abord (son onglet se ferme ou rend la main)
        try { Get-NetTCPConnection -LocalPort ([int]$port) -State Listen -ErrorAction Stop | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }; Start-Sleep -Milliseconds 500 } catch { }
    }
    $title = '{0} L{1}' -f $P.Name, $P.New
    $command = "`$Host.UI.RawUI.WindowTitle = '{0}'; & '{1}'" -f $title.Replace("'", "''"), $lanceur.Replace("'", "''")
    $encoded = [Convert]::ToBase64String([Text.Encoding]::Unicode.GetBytes($command))
    $wt = Get-Command 'wt.exe' -ErrorAction SilentlyContinue
    if ($wt) {
        Start-Process -FilePath $wt.Source -ArgumentList ('-w 0 new-tab --title "{0}" --suppressApplicationTitle -d "{1}" "{2}" -NoExit -NoProfile -ExecutionPolicy Bypass -EncodedCommand {3}' -f $title, $P.Target, $Exe, $encoded)
        $where = 'onglet'
    } else {
        Start-Process -FilePath $Exe -WorkingDirectory $P.Target -ArgumentList ('-NoExit -NoProfile -ExecutionPolicy Bypass -EncodedCommand {0}' -f $encoded)
        $where = 'fenetre'
    }
    return ('{0} : {1} "{2}"{3}' -f $P.Name, $where, $title, $(if ($port) { ", http://localhost:$port" } else { '' }))
}

$ToInstall = @($Projects | Where-Object { $_.State -in @('a installer', 'a mettre a jour') })
$UpToDate = @($Projects | Where-Object { $_.State -eq 'a jour' })
if ($ToInstall) {
    Write-Host ''
    if (-not (Ask ("Installer {0} ?" -f (($ToInstall | ForEach-Object { '{0} L{1}' -f $_.Name, $_.New }) -join ', ')) $true $Installer)) {
        Write-Host 'Rien n''a ete installe.' -ForegroundColor Yellow; exit 0
    }
    $Launched = @(); $Checks = @()
    foreach ($p in $ToInstall) {
        Write-Host ''
        Write-Host ("=== {0}" -f $p.Name) -ForegroundColor Cyan
        Install-Project $p
        if ($SansPreparer) { continue }
        $lanceur = [IO.Path]::Combine($p.Target, 'tools', 'local', 'lancer-local.ps1')
        if (Test-Path -LiteralPath $lanceur) {
            Write-Host '  Preparation (paquets, base) :' -ForegroundColor Cyan
            & $Exe -NoProfile -ExecutionPolicy Bypass -File $lanceur -SetupOnly
            if ($LASTEXITCODE -ne 0) { $Checks += ('{0} : preparation en echec, voir le message rouge ci-dessus' -f $p.Name); continue }
        }
        $cli = Get-Cli $p.Target
        if ($cli) {
            Write-Host '  Verdict de l''application (check) :' -ForegroundColor Cyan
            Push-Location -LiteralPath $p.Target
            try { & $cli check | Out-Host; $code = $LASTEXITCODE } finally { Pop-Location }
            $Checks += ('{0} : check {1}' -f $p.Name, $(if ($code -eq 0) { 'ok' } else { 'a regarder (ci-dessus)' }))
        }
        $tab = Start-Tab $p
        if ($tab) { $Launched += $tab }
    }
    Banner 'INSTALLATION TERMINEE' 'DarkGreen'
    foreach ($c in $Checks) { Write-Host "  $c" -ForegroundColor Green }
    if ($Launched) { Write-Host '  Lancees (le navigateur s''ouvre quand l''application repond) :' -ForegroundColor Green; $Launched | ForEach-Object { Write-Host "     $_" -ForegroundColor Green } }
    if ($UpToDate) { Write-Host ('  Deja a jour : {0}' -f (($UpToDate | ForEach-Object { $_.Name }) -join ', ')) -ForegroundColor Gray }
    Write-Host '  Une fois teste, recoller le bloc : rien de nouveau, il propose le zip de deploiement.' -ForegroundColor Green
    exit 0
}

# --- 3. Rien de nouveau : le zip de deploiement pour l'integrateur ---------------------------------------------------
if (-not $UpToDate) { Write-Host 'Rien a installer : le poste a deja des livraisons plus recentes que ce zip.' -ForegroundColor Yellow; exit 0 }
Write-Host 'Rien de nouveau a installer.' -ForegroundColor Green
$names = ($UpToDate | ForEach-Object { '{0} L{1}' -f $_.Name, $_.New }) -join ', '
if (-not (Ask ("Faire le zip de deploiement pour l'integrateur ({0}) ?" -f $names) $false $ZipServeur)) {
    Write-Host ('Pas de zip. Plus tard : recoller le bloc, ou powershell -ExecutionPolicy Bypass -File <dossier>\tools\local\zip-livraison.ps1') -ForegroundColor Gray
    exit 0
}
$Out = Join-Path $(if ($env:USERPROFILE) { $env:USERPROFILE } else { $HOME }) 'livraisons-serveur'
$start = (Get-Date).AddSeconds(-2); $failed = @()
# Plus d'identifiant ni de jeton Artifactory (08/10/2026) : le zip ne verifie plus les paquets dans l'Artifactory
foreach ($p in $UpToDate) {
    $script = [IO.Path]::Combine($p.Target, 'tools', 'local', 'zip-livraison.ps1')
    if (-not (Test-Path -LiteralPath $script)) { $failed += ('{0} (pas de zip-livraison.ps1)' -f $p.Name); continue }
    Write-Host ("=== {0}" -f $p.Name) -ForegroundColor Cyan
    & $Exe -NoProfile -ExecutionPolicy Bypass -File $script
    if ($LASTEXITCODE -ne 0) { $failed += ('{0} (voir le message rouge ci-dessus)' -f $p.Name) }
}
$made = @()
if (Test-Path -LiteralPath $Out) { $made = @(Get-ChildItem -LiteralPath $Out -Filter '*.zip' | Where-Object { $_.LastWriteTime -ge $start } | ForEach-Object { $_.Name }) }
Banner 'ZIPS DE DEPLOIEMENT' $(if ($failed) { 'DarkYellow' } else { 'DarkGreen' })
$made | ForEach-Object { Write-Host "  $Out\$_" -ForegroundColor Green }
$failed | ForEach-Object { Write-Host "  Sans zip : $_" -ForegroundColor Yellow }
Write-Host '  A envoyer a l''integrateur par le canal habituel : jamais par un depot public (ils portent les adresses de l''Artifactory).' -ForegroundColor Green
if ($made -and $OnWindows) { try { Invoke-Item -LiteralPath $Out } catch { } }
