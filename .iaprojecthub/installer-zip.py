#!/usr/bin/env python3
"""Installe sur le poste les applications du kit qu'un zip kit-livraison-*.zip apporte (Python 3.14 ou plus récent, rien d'autre).

Le zip vient du depot public cree a la demande (tools/depot-public.py, page du depot : Code puis Download ZIP). Ce
script voyage dedans (.iaprojecthub/installer-zip.py) et le bloc que donne le README du depot (BLOC_ZIP de
depot-public.py) le lance dans le Terminal. Il ne connait aucune application : chaque dossier du zip porte sa fiche
(.iaprojecthub/manifest.json : projet, livraison, date, fichiers).

  1. Resume, avant d'ecrire quoi que ce soit : par projet, livraison installee, nouvelle livraison, connexion (SSO
     actif ou View as) et variables d'environnement (lues comme l'application les lira : .env, puis le terminal qui
     gagne).
  2. Accord, puis installation (un fichier modifie sur le poste n'est jamais ecrase, .env, data, .venv,
     valeurs-bnp.psd1 et les dossiers de config propres au poste jamais touches), preparation (lancer-local.sh
     -SetupOnly), verdict de l'application (sa commande check), puis un onglet du Terminal par projet (une fenetre si
     le poste refuse), titre "<projet> L<livraison>", qui le lance.
  3. Rien de nouveau a installer : propose le zip de deploiement pour l'integrateur (zip-livraison.ps1 de chaque
     projet, qui demande PowerShell).

Variables : la liste est celle du .env.example de chaque projet.
  KEY=valeur                         demandee (la valeur du modele sert de defaut ; vide ou __NOM__ = facultative)
  # KEY=                             facultative, montree avec --detail
  # KEY=   (si AUTH_MODE=sso)        demandee seulement dans ce cas
  # KEY=   (machine, si X=true)      a poser dans ~/.zshrc seulement, jamais dans .env

  --source <dossier>     le zip ouvert (par defaut : le dossier au-dessus de ce script)
  --zip <fichier>        le zip, pour le dire dans le resume
  --base <dossier>       ou installer (par defaut : ~/DevIA, avec livraisons-serveur et deploiement-bnp.psd1)
  --detail               montre toutes les variables, pas seulement celles a regarder
  --installer oui|non    repond a la question sans la poser
  --zip-serveur oui|non  idem pour le zip de deploiement
  --sans-preparer        installe seulement : ni preparation, ni check, ni fenetre (essais)
  --sans-fenetre         prepare et verifie, mais donne la commande de lancement au lieu d'ouvrir une fenetre (Cockpit,
                         touche i : il enchaine sur le zip de deploiement et la demande de dev)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

ROUGE, VERT, JAUNE, CYAN, GRIS = "31", "32", "33", "36", "90"
DOSSIER_PROJETS = Path.home() / "DevIA"

# Fichiers de profil du terminal, lus a l'ouverture d'une nouvelle fenetre
PROFILS = (".zshenv", ".zprofile", ".zshrc")


def dire(texte: str, couleur: str = "") -> None:
    print("\033[%sm%s\033[0m" % (couleur, texte) if couleur else texte, flush=True)


def arreter(texte: str) -> None:
    dire("")
    dire(texte, ROUGE)
    sys.exit(1)


def bandeau(texte: str, fond: str) -> None:
    dire("")
    dire("\033[1;37;%sm########  %s  ########" % (fond, texte))


def demander(question: str, defaut: bool, donne: str) -> bool:
    if donne:
        return donne == "oui"
    try:
        reponse = input("%s %s : " % (question, "(O/n)" if defaut else "(o/N)")).strip().lower()
    except EOFError:
        return defaut
    return reponse.startswith(("o", "y")) if reponse else defaut


def empreinte(donnees: bytes) -> str:
    return hashlib.sha256(donnees).hexdigest()


# --- Ou vit le poste : un dossier local, jamais un partage ni un dossier synchronise -----------------------------------
def est_local(chemin: Path) -> bool:
    existant = chemin
    while not existant.exists() and existant != existant.parent:
        existant = existant.parent
    if "Mobile Documents" in chemin.parts or "CloudStorage" in chemin.parts:
        return False
    # df -l ne repond que pour un disque local
    resultat = subprocess.run(["df", "-l", str(existant)], capture_output=True, text=True)
    return resultat.returncode == 0 and len(resultat.stdout.splitlines()) > 1


# --- Variables d'environnement : comme l'application les lira (.env, puis le terminal qui gagne) -----------------------
def lire_lignes(chemin: Path) -> list[str]:
    return chemin.read_text(encoding="utf-8-sig", errors="replace").splitlines() if chemin.is_file() else []


def nettoyer(valeur: str) -> str:
    return valeur.strip().strip('"').strip("'")


def lire_env(chemin: Path) -> dict[str, str]:
    valeurs = {}
    for brute in lire_lignes(chemin):
        ligne = brute.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, valeur = ligne.split("=", 1)
        valeurs[cle.strip()] = nettoyer(valeur)
    return valeurs


@dataclass
class Spec:
    cle: str
    defaut: str
    active: bool
    machine: bool
    si_cle: str
    si_valeur: str


def lire_modele(chemin: Path) -> dict[str, Spec]:
    specs: dict[str, Spec] = {}
    for brute in lire_lignes(chemin):
        active = re.match(r"^\s*([A-Z][A-Z0-9_]*)\s*=(.*)$", brute)
        commentee = re.match(r"^\s*#\s*([A-Z][A-Z0-9_]*)\s*=(.*)$", brute)
        trouve = active or commentee
        if not trouve:
            continue
        cle, reste = trouve.group(1), trouve.group(2)
        machine, si_cle, si_valeur = False, "", ""
        note = re.search(r"\(([^()]*)\)\s*$", reste)
        if commentee and note:
            for morceau in note.group(1).split(","):
                morceau = morceau.strip()
                machine = machine or morceau == "machine"
                condition = re.match(r"^si\s+([A-Z][A-Z0-9_]*)\s*=\s*(\S+)$", morceau)
                if condition:
                    si_cle, si_valeur = condition.group(1), condition.group(2)
            reste = reste[: note.start()]
        # une ligne active l'emporte sur une ligne commentee, une ligne annotee sur une ligne commentee sans annotation
        deja = specs.get(cle)
        if deja is None or (active and not deja.active) or (
            not deja.active and not deja.machine and not deja.si_cle and (machine or si_cle)
        ):
            specs[cle] = Spec(cle, nettoyer(reste), bool(active), machine, si_cle, si_valeur)
    return specs


def lire_profils() -> dict[str, str]:
    """Les variables exportees par le profil du terminal, pour dire d'ou vient une valeur."""
    valeurs = {}
    for nom in PROFILS:
        for ligne in lire_lignes(Path.home() / nom):
            trouve = re.match(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.*)$", ligne)
            if trouve:
                valeurs[trouve.group(1)] = nettoyer(trouve.group(2))
    return valeurs


def est_secret(cle: str) -> bool:
    return bool(re.search("SECRET|PASSWORD|PWD|TOKEN|KEY", cle))


@dataclass
class Ligne:
    spec: Spec
    valeur: str
    origine: str
    fichier: str
    terminal: str
    profil: str


@dataclass
class Variables:
    lignes: dict[str, Ligne]
    problemes: list[tuple[str, str]]
    infos: list[tuple[str, str]]
    connexion: str


def lire_variables(fichier_env: Path, modele: Path, premiere_fois: bool) -> Variables:
    specs = lire_modele(modele)
    dotenv = lire_env(modele if premiere_fois else fichier_env)
    libelle = ".env (modele)" if premiere_fois else ".env"
    profils = lire_profils()
    lignes = {}
    for cle, spec in specs.items():
        terminal, profil = os.environ.get(cle, ""), profils.get(cle, "")
        fichier = dotenv.get(cle, "")
        valeur, origine = "", "nulle part"
        if terminal:
            valeur, origine = terminal, "profil du terminal" if profil == terminal else "ce terminal"
        elif fichier and not spec.machine:
            valeur, origine = fichier, libelle
        lignes[cle] = Ligne(spec, valeur, origine, fichier, terminal, profil)

    def effective(cle: str) -> str:
        if cle in lignes:
            return lignes[cle].valeur or lignes[cle].spec.defaut
        return os.environ.get(cle, "")

    problemes, infos = [], []
    for cle, ligne in lignes.items():
        spec = ligne.spec
        manque = not ligne.valeur or ligne.valeur.startswith("__")
        note = ""
        # demandee : par une condition du modele (si AUTH_MODE=sso...), ou parce qu'elle se pose dans le profil
        pourquoi = ""
        if spec.si_cle:
            if effective(spec.si_cle) == spec.si_valeur:
                pourquoi = "demandee car %s=%s" % (spec.si_cle, spec.si_valeur)
        elif spec.machine:
            pourquoi = "demandee"
        if pourquoi and manque:
            note = ("absente (%s) : a exporter dans ~/.zshrc" % pourquoi if spec.machine
                    else "absente (%s) : a mettre dans .env ou a exporter dans ~/.zshrc" % pourquoi)
        # une ligne active du modele absente de .env (arrivee avec une livraison) : l'application prend son defaut. Une
        # valeur entre doubles soulignes vient de valeurs-bnp.psd1 du poste : rien a dire.
        if not pourquoi and manque and spec.active and spec.defaut and not re.match(r"^__[A-Z0-9_]+__$", spec.defaut):
            montre = "une valeur" if est_secret(cle) else spec.defaut
            infos.append((cle, "absente de .env : l'application prend son defaut (le modele propose %s)" % montre))
        if spec.machine and ligne.fichier:
            note = "dans .env alors qu'elle se pose dans ~/.zshrc : la retirer de .env"
        elif ligne.fichier and ligne.terminal and ligne.fichier != ligne.terminal:
            note = "dans .env et dans le terminal (%s), avec deux valeurs : le terminal gagne" % ligne.origine
        if not ligne.terminal and ligne.profil:
            note = "posee dans le profil apres l'ouverture de ce terminal : ouvrir une nouvelle fenetre, recoller le bloc"
        if note:
            problemes.append((cle, note))
    auth = effective("AUTH_MODE").lower()
    if not auth:
        auth = "sso" if effective("ENVIRONMENT").upper() in ("PREPROD", "PPROD", "PRD", "PROD") else "choose"
    return Variables(lignes, problemes, infos, "SSO actif" if auth == "sso" else "View as")


# --- Ce que le zip apporte, et le poste --------------------------------------------------------------------------------
@dataclass
class Projet:
    nom: str
    dossier: Path
    fiche: dict
    cible: Path
    installee: int | None
    nouvelle: int
    etat: str
    variables: Variables
    fenetre: str = field(default="")


def trouver_cible(projet: str, racines: list[Path]) -> Path:
    for racine in racines:
        if (racine / projet / ".iaprojecthub/state.json").is_file():
            return racine / projet
    return racines[0] / projet


def lire_projets(source: Path, racines: list[Path]) -> list[Projet]:
    projets = []
    for dossier in sorted(d for d in source.iterdir() if d.is_dir()):
        chemin_fiche = dossier / ".iaprojecthub/manifest.json"
        if not chemin_fiche.is_file():
            continue
        fiche = json.loads(chemin_fiche.read_text(encoding="utf-8"))
        cible = trouver_cible(fiche["project"], racines)
        installee = None
        try:
            installee = int(json.loads((cible / ".iaprojecthub/state.json").read_text(encoding="utf-8"))["delivery"])
        except (OSError, ValueError, KeyError):
            pass
        nouvelle = int(fiche["delivery"])
        if installee is None:
            etat = "a installer"
        elif installee < nouvelle:
            etat = "a mettre a jour"
        elif installee == nouvelle:
            etat = "a jour"
        else:
            etat = "plus ancienne"
        variables = lire_variables(cible / ".env", dossier / ".env.example", not (cible / ".env").exists())
        projets.append(Projet(fiche["project"], dossier, fiche, cible, installee, nouvelle, etat, variables))
    return projets


def montrer_resume(projets: list[Projet], zip_source: str, detail: bool) -> None:
    dire("")
    if zip_source and Path(zip_source).exists():
        date = datetime.fromtimestamp(Path(zip_source).stat().st_mtime).strftime("%d/%m/%Y %H:%M")
        dire("Zip %s (%s)" % (Path(zip_source).name, date), CYAN)
    largeur = max(6, *(len(p.nom) for p in projets))
    modele = "  {:<%d}  {:<14}  {:<30}  {:<10}  {}" % largeur
    dire("")
    dire(modele.format("Projet", "Installee", "Nouvelle", "Connexion", "Variables"))
    for p in projets:
        if p.etat == "a jour":
            nouvelle = "livraison %d (deja a jour)" % p.nouvelle
        elif p.etat == "plus ancienne":
            nouvelle = "livraison %d (plus ancienne)" % p.nouvelle
        else:
            nouvelle = "livraison %d" % p.nouvelle
        nb = len(p.variables.problemes)
        couleur = JAUNE if nb else VERT if p.etat in ("a installer", "a mettre a jour") else GRIS
        dire(modele.format(p.nom, "aucune" if p.installee is None else "livraison %d" % p.installee, nouvelle,
                           p.variables.connexion, "%d a regarder" % nb if nb else "ok"), couleur)
    dire("")
    for p in projets:
        dire("  %s : %s" % (p.nom, p.cible), GRIS)
    for p in projets:
        for cle, note in p.variables.problemes:
            dire("  %s : %s %s" % (p.nom, cle, note), JAUNE)
        for cle, note in p.variables.infos:
            dire("  %s : %s %s" % (p.nom, cle, note), GRIS)
        if detail:
            for cle in sorted(p.variables.lignes):
                ligne = p.variables.lignes[cle]
                montre = "-" if not ligne.valeur else "definie (masquee)" if est_secret(cle) else ligne.valeur
                dire("  {:<24} {:<26} {:<18} {}".format(p.nom, cle, ligne.origine, montre), GRIS)


# --- Installer ---------------------------------------------------------------------------------------------------------
def est_protege(chemin: str) -> bool:
    # propres au poste : jamais ecrits par une livraison (reglages, base, correspondances de colonnes, logo)
    if chemin.endswith("/README.md"):
        return False
    return chemin in (".env", "valeurs-bnp.psd1") or chemin.startswith(
        ("data/", ".venv", "config/columns/", "config/branding/", ".llm-backup/"))


def lire_valeurs(chemin: Path) -> dict[str, str]:
    """valeurs-bnp.psd1, ligne a ligne : le poste n'a pas PowerShell pour le lire."""
    valeurs = {}
    for ligne in lire_lignes(chemin):
        trouve = re.match(r"""^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(?:'([^']*)'|"([^"]*)")""", ligne)
        if trouve:
            valeurs[trouve.group(1)] = trouve.group(2) if trouve.group(2) is not None else trouve.group(3)
    return valeurs


def installer_projet(p: Projet) -> None:
    fiche, cible = p.fiche, p.cible
    if not est_local(cible):
        raise SystemExit("%s n'est pas sur un disque local : installation refusee." % cible)
    (cible / ".iaprojecthub").mkdir(parents=True, exist_ok=True)
    chemin_etat = cible / ".iaprojecthub/state.json"
    etat = {}
    if chemin_etat.is_file():
        etat = json.loads(chemin_etat.read_text(encoding="utf-8")).get("files", {})
    valeurs = lire_valeurs(cible / "valeurs-bnp.psd1")
    textes = set(fiche.get("text_files", []))
    rapport: dict[str, list[str]] = {"Crees": [], "Mis a jour": [], "En conflit": [], "Supprimes": [],
                                     "Gardes (modifies chez toi)": []}
    identiques = 0
    nouvel_etat = {}
    for chemin, attendu in fiche["files"].items():
        if est_protege(chemin):
            continue
        donnees = (p.dossier / chemin).read_bytes()
        if empreinte(donnees) != attendu:
            raise SystemExit("%s : %s ne correspond pas a la fiche du zip (zip abime ?). Rien de plus n'a ete ecrit." % (p.nom, chemin))
        if chemin in textes and valeurs:
            texte = donnees.decode("utf-8")
            for cle in fiche.get("placeholders", []):
                jeton = "_" + "_" + cle + "_" + "_"
                if jeton in texte and cle in valeurs:
                    texte = texte.replace(jeton, valeurs[cle])
            donnees = texte.encode("utf-8")
        nouvelle = empreinte(donnees)
        local = cible / chemin
        if local.exists():
            actuelle = empreinte(local.read_bytes())
            if actuelle == nouvelle:
                nouvel_etat[chemin] = nouvelle
                identiques += 1
            elif etat.get(chemin) == actuelle:
                local.write_bytes(donnees)
                nouvel_etat[chemin] = nouvelle
                rapport["Mis a jour"].append(chemin)
            else:
                local.with_name(local.name + ".iaprojecthub-new").write_bytes(donnees)
                if chemin in etat:
                    nouvel_etat[chemin] = etat[chemin]
                rapport["En conflit"].append("%s (nouvelle version dans %s.iaprojecthub-new)" % (chemin, chemin))
        else:
            local.parent.mkdir(parents=True, exist_ok=True)
            local.write_bytes(donnees)
            nouvel_etat[chemin] = nouvelle
            rapport["Crees"].append(chemin)
    for chemin, connue in etat.items():
        if chemin in nouvel_etat or chemin in fiche["files"] or est_protege(chemin):
            continue
        local = cible / chemin
        if not local.exists():
            continue
        if chemin.endswith(".mp4"):  # une video n'est livree qu'a son changement (02/12/2026) : elle reste d'ici la
            nouvel_etat[chemin] = connue
            continue
        if empreinte(local.read_bytes()) == connue:
            local.unlink()
            rapport["Supprimes"].append(chemin)
        else:
            rapport["Gardes (modifies chez toi)"].append(chemin)
    sauve = {"delivery": int(fiche["delivery"]), "date": fiche["date"], "source": "zip", "files": nouvel_etat}
    chemin_etat.write_text(json.dumps(sauve, indent=1), encoding="utf-8")
    dire("  %s : livraison %s du %s installee dans %s (identiques : %d)" % (p.nom, fiche["delivery"], fiche["date"], cible, identiques), VERT)
    for titre, elements in rapport.items():
        if not elements:
            continue
        dire("     %s : %d" % (titre, len(elements)), JAUNE if titre == "En conflit" else GRIS)
        if titre == "En conflit" or len(elements) <= 10:
            for element in elements:
                dire("        %s" % element, GRIS)


def trouver_cli(cible: Path) -> Path | None:
    pyproject = cible / "pyproject.toml"
    if not pyproject.is_file():
        return None
    trouve = re.search(r"(?m)^\[project\.scripts\]\s*\r?\n\s*([A-Za-z0-9_.-]+)\s*=", pyproject.read_text(encoding="utf-8"))
    if not trouve:
        return None
    cli = cible / ".venv/bin" / trouve.group(1)
    return cli if cli.exists() else None


def liberer_port(port: str) -> None:
    """Une version deja lancee sert l'ancien code : on l'arrete d'abord (sa fenetre rend la main)."""
    sortie = subprocess.run(["lsof", "-nP", "-iTCP:%s" % port, "-sTCP:LISTEN", "-t"], capture_output=True, text=True).stdout
    for pid in sortie.split():
        try:
            os.kill(int(pid), signal.SIGTERM)
        except (OSError, ValueError):
            pass
    if sortie.strip():
        time.sleep(0.5)


# Un onglet de la fenetre du Terminal au premier plan. Terminal n'a pas de commande pour cela : le raccourci Cmd+T passe par
# System Events, que macOS doit autoriser. Refuse, ou Terminal n'est plus devant : une fenetre, jamais la commande dans
# l'onglet de l'installeur. Variante dans menu-poste.command, qui revient ensuite sur son onglet.
SCRIPT_ONGLET = """on run argv
  set commande to item 1 of argv
  set titre to item 2 of argv
  tell application "Terminal"
    activate
    delay 0.3
    set cible to missing value
    if (count of windows) > 0 then
      set fenetre to id of front window
      set avant to count of tabs of front window
      try
        tell application "System Events"
          if frontmost of process "Terminal" then keystroke "t" using command down
        end tell
        delay 0.5
        -- selon macOS, le nouvel onglet est un onglet de la meme fenetre ou une fenetre a part, groupee avec elle
        if id of front window is not fenetre or (count of tabs of front window) > avant then set cible to selected tab of front window
      end try
    end if
    if cible is missing value then
      set onglet to do script commande
      set forme to "fenetre"
    else
      set onglet to do script commande in cible
      set forme to "onglet"
    end if
    try
      set current settings of onglet to settings set "Cockpit"
    end try
    set custom title of onglet to titre
    set title displays custom title of onglet to true
    try
      set title displays shell path of onglet to false
      set title displays device name of onglet to false
      set title displays window size of onglet to false
    end try
    return forme
  end tell
end run"""


def ouvrir_fenetre(p: Projet, sans_fenetre: bool) -> str | None:
    lanceur = p.cible / "tools/local/lancer-local.sh"
    if not lanceur.is_file():
        return None
    trouve = re.search(r"(?m)^Port=(\d+)$", lanceur.read_text(encoding="utf-8"))
    port = trouve.group(1) if trouve else ""
    adresse = ", http://localhost:%s" % port if port else ""
    commande = "zsh %s" % shlex.quote(str(lanceur))
    if sans_fenetre:
        return "%s : a lancer%s : %s" % (p.nom, adresse, commande)
    if port:
        liberer_port(port)
    titre = "%s L%d" % (p.nom, p.nouvelle)
    # le poste peut refuser le pilotage du Terminal : la commande reste donnee, rien n'est perdu
    # le printf efface le dossier que Terminal met devant le titre : le nom du projet arrive en premier
    a_lancer = "printf '\\033]7;\\007'; cd %s; %s" % (shlex.quote(str(p.cible)), commande)
    resultat = subprocess.run(["osascript", "-e", SCRIPT_ONGLET, a_lancer, titre], capture_output=True, text=True)
    if resultat.returncode != 0:
        return "%s : onglet refuse par le poste%s, a lancer : %s" % (p.nom, adresse, commande)
    return '%s : %s "%s"%s  (plus tard : %s)' % (p.nom, resultat.stdout.strip(), titre, adresse, commande)


def installer(a_installer: list[Projet], a_jour: list[Projet], args: argparse.Namespace) -> None:
    noms = ", ".join("%s L%d" % (p.nom, p.nouvelle) for p in a_installer)
    dire("")
    if not demander("Installer %s ?" % noms, True, args.installer):
        dire("Rien n'a ete installe.", JAUNE)
        return
    lancees, verdicts = [], []
    for p in a_installer:
        dire("")
        dire("=== %s" % p.nom, CYAN)
        installer_projet(p)
        if args.sans_preparer:
            continue
        lanceur = p.cible / "tools/local/lancer-local.sh"
        if not lanceur.is_file():
            verdicts.append("%s : cette livraison n'a pas de lancer-local.sh, a relivrer pour ce poste" % p.nom)
            continue
        dire("  Preparation (paquets, base) :", CYAN)
        if subprocess.run(["zsh", str(lanceur), "-SetupOnly"], cwd=p.cible).returncode != 0:
            verdicts.append("%s : preparation en echec, voir le message rouge ci-dessus" % p.nom)
            continue
        cli = trouver_cli(p.cible)
        if cli:
            dire("  Verdict de l'application (check) :", CYAN)
            code = subprocess.run([str(cli), "check"], cwd=p.cible).returncode
            verdicts.append("%s : check %s" % (p.nom, "ok" if code == 0 else "a regarder (ci-dessus)"))
        fenetre = ouvrir_fenetre(p, args.sans_fenetre)
        if fenetre:
            lancees.append(fenetre)
    bandeau("INSTALLATION TERMINEE", "42")
    for verdict in verdicts:
        dire("  %s" % verdict, VERT)
    if lancees:
        dire("  A lancer ici au besoin (rien n'est lance) :" if args.sans_fenetre
             else "  Lancees (le navigateur s'ouvre quand l'application repond) :", VERT)
        for fenetre in lancees:
            dire("     %s" % fenetre, VERT)
    if a_jour:
        dire("  Deja a jour : %s" % ", ".join(p.nom for p in a_jour), GRIS)
    if not args.sans_fenetre:
        dire("  Une fois teste, recoller le bloc : rien de nouveau, il propose le zip de deploiement.", VERT)


# --- Rien de nouveau : le zip de deploiement pour l'integrateur --------------------------------------------------------
def zip_deploiement(a_jour: list[Projet], args: argparse.Namespace) -> None:
    dire("Rien de nouveau a installer.", VERT)
    pwsh = shutil.which("pwsh")
    if not pwsh:
        dire("Le zip de deploiement pour l'integrateur (zip-livraison.ps1) demande PowerShell, absent de ce poste : le faire depuis le PC.", JAUNE)
        return
    noms = ", ".join("%s L%d" % (p.nom, p.nouvelle) for p in a_jour)
    if not demander("Faire le zip de deploiement pour l'integrateur (%s) ?" % noms, False, args.zip_serveur):
        dire("Pas de zip. Plus tard : recoller le bloc, ou pwsh -File <dossier>/tools/local/zip-livraison.ps1", GRIS)
        return
    base = Path(args.base).expanduser() if args.base else DOSSIER_PROJETS
    sortie = base / "livraisons-serveur"
    debut = time.time() - 2
    echecs = []
    for p in a_jour:
        script = p.cible / "tools/local/zip-livraison.ps1"
        if not script.is_file():
            echecs.append("%s (pas de zip-livraison.ps1)" % p.nom)
            continue
        dire("=== %s" % p.nom, CYAN)
        # USERPROFILE : le script y cherche deploiement-bnp.psd1 ; -Destination : hors de Windows, son dossier par defaut n'existe pas
        commande = [pwsh, "-NoProfile", "-File", str(script), "-Destination", str(sortie)]
        if subprocess.run(commande, env={**os.environ, "USERPROFILE": str(base)}).returncode != 0:
            echecs.append("%s (voir le message rouge ci-dessus)" % p.nom)
    faits = sorted(f for f in sortie.glob("*.zip") if f.stat().st_mtime >= debut) if sortie.is_dir() else []
    bandeau("ZIPS DE DEPLOIEMENT", "43" if echecs else "42")
    for fait in faits:
        dire("  %s" % fait, VERT)
    for echec in echecs:
        dire("  Sans zip : %s" % echec, JAUNE)
    dire("  A envoyer a l'integrateur par le canal habituel : jamais par un depot public (ils portent les adresses de l'Artifactory).", VERT)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--source", default=str(Path(__file__).resolve().parent.parent))
    parser.add_argument("--zip", default="")
    parser.add_argument("--base", default="")
    parser.add_argument("--detail", action="store_true")
    parser.add_argument("--installer", choices=["oui", "non"], default="")
    parser.add_argument("--zip-serveur", choices=["oui", "non"], default="")
    parser.add_argument("--sans-preparer", action="store_true")
    parser.add_argument("--sans-fenetre", action="store_true")
    args = parser.parse_args()
    racines = [Path(args.base).expanduser() if args.base else DOSSIER_PROJETS]
    if not est_local(racines[0]):
        arreter("%s n'est pas sur un disque local : relancer avec --base <dossier local>." % racines[0])
    projets = lire_projets(Path(args.source).resolve(), racines)
    if not projets:
        arreter("Ce zip ne porte aucune application du kit (pas de .iaprojecthub/manifest.json).")
    montrer_resume(projets, args.zip, args.detail)
    a_installer = [p for p in projets if p.etat in ("a installer", "a mettre a jour")]
    a_jour = [p for p in projets if p.etat == "a jour"]
    if a_installer:
        installer(a_installer, a_jour, args)
    elif a_jour:
        zip_deploiement(a_jour, args)
    else:
        dire("Rien a installer : le poste a deja des livraisons plus recentes que ce zip.", JAUNE)


if __name__ == "__main__":
    main()
