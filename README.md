Paquet de livraison du kit.

Sur le poste : Code puis Download ZIP, puis coller l'un de ces blocs.

Dans le Terminal :

```bash
zsh <<'BLOC'
# Installer depuis le zip GitHub (kit-livraison-* des Telechargements)
recus=(~/Downloads/kit-livraison-*(Nom))
recu=$recus[1]
if [[ -z $recu ]]; then print -P "%F{red}Aucun kit-livraison-* dans ~/Downloads : sur la page du depot GitHub, Code puis Download ZIP (le Terminal doit avoir acces au dossier Telechargements).%f"; exit 1; fi
py=
for c in python3.14 python3.15 python3 python /Library/Frameworks/Python.framework/Versions/Current/bin/python3 /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  p=$(command -v $c 2>/dev/null) || continue
  [[ $p == /usr/bin/python3 ]] && continue
  if "$p" -c 'import sys; sys.exit(sys.version_info < (3, 14))' 2>/dev/null; then py=$p; break; fi
done
if [[ -z $py ]]; then print -P "%F{red}Python 3.14 ou plus recent introuvable : l'installer (catalogue logiciel de la banque), puis ouvrir une nouvelle fenetre du Terminal.%f"; exit 1; fi
if [[ -d $recu ]]; then
  "$py" "$recu/.iaprojecthub/installer-zip.py" --source "$recu" </dev/tty
else
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  unzip -q "$recu" -d "$tmp"
  racines=($tmp/*(/))
  "$py" "$racines[1]/.iaprojecthub/installer-zip.py" --source "$racines[1]" --zip "$recu" </dev/tty
fi
BLOC
```

Dans PowerShell (ligne vide finale comprise) :

```powershell
# Installer depuis le zip GitHub (kit-livraison-*.zip des Telechargements)
& {
$dl = Join-Path $env:USERPROFILE 'Downloads'
try { $dl = (New-Object -ComObject Shell.Application).NameSpace('shell:Downloads').Self.Path } catch { }
$zip = Get-ChildItem -LiteralPath $dl -Filter 'kit-livraison-*.zip' -File | Sort-Object LastWriteTime | Select-Object -Last 1
if (-not $zip) { Write-Host "Aucun kit-livraison-*.zip dans $dl : sur la page du depot GitHub, Code puis Download ZIP." -ForegroundColor Red; return }
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('kit-livraison-' + [Guid]::NewGuid().ToString('N').Substring(0, 8))
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::ExtractToDirectory($zip.FullName, $tmp)
$racine = @(Get-ChildItem -LiteralPath $tmp -Directory)[0].FullName
try { powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $racine '.iaprojecthub\installer-zip.ps1') -Source $racine -Zip $zip.FullName }
finally { Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue }
}

```
