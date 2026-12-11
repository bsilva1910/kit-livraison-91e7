<#
Etat du poste pour ITO Production Service Management (Windows PowerShell 5.1 ou PowerShell 7) : un ecran a photographier et a envoyer
quand quelque chose coince ou avant une nouvelle livraison. N'affiche aucun secret (jeton masque) ni aucune donnee.

    powershell -ExecutionPolicy Bypass -File tools\local\etat-poste.ps1

  -Mirror      verifie aussi l'acces au miroir des paquets Python (diagnostic de lancer-local.ps1)
  -Port <n>    port de l'application locale (8809 par defaut)
#>
param([switch]$Mirror, [int]$Port = 8809)
$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
Set-Location -LiteralPath $Repo
$sha = [Security.Cryptography.SHA256]::Create()
function Get-Hex([string]$File) { ([BitConverter]::ToString($sha.ComputeHash([IO.File]::ReadAllBytes($File)))).Replace('-', '').ToLowerInvariant() }
function Local-Path([string]$Rel) { Join-Path $Repo ($Rel.Replace('/', [IO.Path]::DirectorySeparatorChar)) }
function Title([string]$Text) { Write-Host ''; Write-Host $Text -ForegroundColor Cyan }
function Line([string]$Label, [string]$Value, [string]$Color = 'Gray') { Write-Host ("  {0,-28} {1}" -f $Label, $Value) -ForegroundColor $Color }
function Hide-Secret([string]$Url) { $Url -replace '//[^@/]+@', '//***@' }

Write-Host ("ITO Production Service Management - etat du poste - {0}" -f (Get-Date -Format 'dd/MM/yyyy HH:mm')) -ForegroundColor Green
function Test-LocalPath([string]$Path) {
    if ([string]::IsNullOrWhiteSpace($Path)) { return $false }
    if ($Path.StartsWith('\\')) { return $false }
    $root = [IO.Path]::GetPathRoot($Path)
    if (-not $root) { return $false }
    $drive = Get-PSDrive -Name $root.Substring(0, 1) -ErrorAction SilentlyContinue
    if ($drive -and $drive.DisplayRoot -and $drive.DisplayRoot.StartsWith('\\')) { return $false }   # lecteur mappe
    return $true
}
Line 'Dossier' $(if (-not (Test-LocalPath $Repo)) { "$Repo (lecteur reseau : deconseille)" } else { 'local' })

# 1. Livraison installee et fichiers modifies depuis
Title '1. Livraison'
$statePath = Local-Path '.iaprojecthub/state.json'
$modified = @(); $missing = @()
if (Test-Path -LiteralPath $statePath) {
    $state = [IO.File]::ReadAllText($statePath) | ConvertFrom-Json
    Line 'Installee' ("livraison {0} du {1}" -f $state.delivery, $state.date) 'Green'
    foreach ($p in $state.files.PSObject.Properties) {
        $file = Local-Path $p.Name
        if (-not (Test-Path -LiteralPath $file)) { $missing += $p.Name }
        elseif ((Get-Hex $file) -ne $p.Value) { $modified += $p.Name }
    }
    Line 'Fichiers suivis' ("{0}" -f @($state.files.PSObject.Properties).Count)
    Line 'Modifies chez toi' ("{0}" -f $modified.Count) $(if ($modified.Count) { 'Yellow' } else { 'Gray' })
    $modified | Select-Object -First 30 | ForEach-Object { Write-Host "     $_" -ForegroundColor Yellow }
    Line 'Absents du poste' ("{0}" -f $missing.Count) $(if ($missing.Count) { 'Yellow' } else { 'Gray' })
    $missing | Select-Object -First 15 | ForEach-Object { Write-Host "     $_" -ForegroundColor Yellow }
} else {
    Line 'Installee' 'aucune livraison enregistree : coller l''installation complete' 'Red'
}
$conflicts = @(Get-ChildItem -LiteralPath $Repo -Recurse -File -Filter '*.iaprojecthub-new' -ErrorAction SilentlyContinue |
    Where-Object { $_.FullName -notmatch '[\\/](\.venv|data)[\\/]' })
Line 'Conflits en attente' ("{0}" -f $conflicts.Count) $(if ($conflicts.Count) { 'Yellow' } else { 'Gray' })
$conflicts | ForEach-Object { Write-Host ("     {0}" -f $_.FullName.Substring($Repo.Length + 1)) -ForegroundColor Yellow }

# 2. Ce qui est propre au poste (jamais livre)
Title '2. Propre au poste'
$logo = @(Get-ChildItem -LiteralPath (Local-Path 'config/branding') -Filter 'logo.*' -ErrorAction SilentlyContinue)
Line 'Logo de la maison' $(if ($logo.Count) { $logo[0].Name } else { 'aucun (marque du prototype)' })
if (Test-Path -LiteralPath 'valeurs-bnp.psd1') {
    try {
        $values = Import-PowerShellDataFile 'valeurs-bnp.psd1'
        Line 'valeurs-bnp.psd1' ("lu : {0}" -f (($values.Keys | Sort-Object) -join ', '))
        if ($values.ContainsKey('PYPI_MIRROR') -and "$($values.PYPI_MIRROR)" -match 'https?://[^\s''"]+') {
            Line 'Miroir des paquets' ((Hide-Secret $Matches[0]) -replace '^(https?://[^/]+).*$', '$1/...')
        }
        $expected = @()
        if (Test-Path -LiteralPath 'valeurs-bnp.example.psd1') {
            $expected = @(Select-String -LiteralPath 'valeurs-bnp.example.psd1' -Pattern '^\s*([A-Z][A-Z0-9_]+)\s*=' | ForEach-Object { $_.Matches[0].Groups[1].Value })
        }
        $absent = @($expected | Where-Object { -not $values.ContainsKey($_) })
        Line 'Cles absentes' $(if ($absent.Count) { $absent -join ', ' } else { 'aucune' })
    } catch { Line 'valeurs-bnp.psd1' ("illisible : {0}" -f (Hide-Secret $_.Exception.Message)) 'Red' }
} else {
    Line 'valeurs-bnp.psd1' 'absent (necessaire si le poste n''a pas internet : PYPI_MIRROR)' 'Yellow'
    Line '  A faire' 'Copy-Item .\valeurs-bnp.example.psd1 .\valeurs-bnp.psd1, puis y ecrire le miroir' 'Yellow'
}

# 3. Python, base et application
Title '3. Application locale'
$py = Local-Path '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $py)) { $py = Local-Path '.venv/bin/python' }
if (Test-Path -LiteralPath $py) { Line 'Environnement Python' ((& $py --version 2>&1) -join ' ') }
else { Line 'Environnement Python' 'pas encore cree (lancer lancer-local.ps1)' 'Yellow' }
$db = Local-Path 'data/ito_production_service_management.db'
if (Test-Path -LiteralPath $db) {
    $item = Get-Item -LiteralPath $db
    Line 'Base locale' ("{0:N1} Mo, modifiee le {1}" -f ($item.Length / 1MB), $item.LastWriteTime.ToString('dd/MM/yyyy HH:mm'))
} else { Line 'Base locale' 'pas encore creee' }
try {
    Invoke-WebRequest -UseBasicParsing -Uri "http://localhost:$Port/health" -TimeoutSec 3 | Out-Null
    Line 'Application' "en marche sur http://localhost:$Port" 'Green'
} catch { Line 'Application' "arretee (ou sur un autre port que $Port)" }

if ($Mirror) { & (Join-Path $PSScriptRoot 'lancer-local.ps1') -Diagnostic }
Write-Host ''
Write-Host 'Aucun secret ni aucune donnee ci-dessus : cet ecran peut etre photographie et envoye.' -ForegroundColor Green
