# ITO Production Service Management

Le pilotage des services de production d'ITO Production vendus aux entités du groupe : le registre des contrats et des
services réellement souscrits, datés ligne à ligne, et le budget des services (volumes par prix unitaire, fichiers
refacturés tels quels, facturation combinée), par année et par catégorie (Budget, Forecast, Estimate).

C'est l'implémentation du prototype `ito-production-service-management-proto`, reprise avec ce que l'équipe métier a
demandé en atelier le 10/12/2026 : les contrats et le budget d'abord, avec **les vraies données et tout leur historique**,
chargés depuis les fichiers Excel du métier en passant par **Data Platform**, puis lus ici dans PostgreSQL. Elle est bâtie
sur le socle de **HC Monitoring** : même connexion (SSO), même administration, même journal scellé, mêmes droits partagés
avec IA Project Hub, même chaîne de livraison.

Écrans en anglais. Toutes les personnes de ce dépôt sont inventées ; aucune ligne d'un fichier du métier n'y entre.

## Où en est le travail

| Lot | Contenu | État |
|---|---|---|
| 1 | Socle : connexion (choose et SSO), rôles, People, Audit, Logs, Data Platform, Data copy, sauvegardes | en cours |
| 2 | Chargement des fichiers du métier (catalogue des services, registre des contrats, fichier budget) par Data Platform, avec l'historique : écran Business files et ligne de commande | fait le 10/12/2026, à essayer sur les vrais fichiers |
| 3 | Contracts et Budget : grilles en cascade avec vues prédéfinies et niveaux libres, deux exercices comparés | fait le 10/12/2026, à essayer sur les vrais fichiers |
| 4 | Saisies par-dessus les chargements : lignes du budget corrigées, dérogations et leur vie, exercice déclaré et corrigé dans l'Estimate, contrats en brouillon puis validés avec leurs services datés | fait le 10/12/2026, hypothèses à confirmer avec l'équipe |
| 5 | Cycle du budget : formule sur les lignes d'un groupe, Budget de l'année suivante préparé depuis l'Estimate, photo datée de l'Estimate | fait le 10/12/2026 |
| 6 | Refacturations reçues (nouveau fichier du métier, format supposé : `docs/format-refacturations.md`), facture d'une entité (services puis refacturations, par pays quand la facturation est centralisée) et rapport des coûts, en Excel | fait le 10/12/2026, format à confirmer avec le responsable des refacturations |
| 7 | Contrôles automatiques d'un exercice (alertes marquées vues avec une note), tableau croisé gardé par personne, rapports types, en Excel | fait le 10/12/2026, liste des contrôles à compléter avec l'équipe |
| 8 | Périmètre des rôles (codes Regent d'un bénéficiaire, services d'un Service Owner), aucun coût pour un bénéficiaire, revues de service et documents communs (liens seulement) | fait le 10/12/2026 |
| 9 | Catalogue tenu dans l'outil par-dessus le fichier chargé (ajout, changement, retrait, « File differs » gardé ou abandonné) et export Excel pour le portail du catalogue | fait le 11/12/2026 |
| 10 | Référentiel des entités, cinquième fichier du métier (format supposé : `docs/format-referentiel-entites.md`) : seule source des codes Regent et des noms, entités choisies dans une liste | fait le 11/12/2026, en attendant le référentiel officiel |
| 11 | Champs ajoutés par le BPE à un contrat ou à une ligne de budget (texte, nombre, date, liste), renseignés dans les fenêtres, niveaux des grilles | fait le 11/12/2026, liste des champs attendue de l'équipe |
| 12 | Recertification du catalogue : campagne ouverte par le BPE, chaque Service Owner confirme ses services ou demande une correction | fait le 11/12/2026 |

Chaque lot commence par un plan accepté par le responsable du kit.

## Les rôles

| Rôle | Écrans | Ce qu'il fait |
|---|---|---|
| BPE | Contracts, Budget, Documents, People, Audit | Tient les contrats et le budget, déclare les personnes et leur périmètre, publie les liens des documents, lit le journal |
| Service Owner | Contracts, Budget, Documents | Lit les contrats et le budget de ses services, prix compris |
| Beneficiary | Contracts, Budget, Documents | Lit les contrats, le budget et la facture de ses codes Regent, sans montant initial, remise ni coût |
| CTO Office | Contracts, Budget, Documents | Lit l'ensemble, coûts et contrôles compris |
| Tech Admin | Data loading (Data Platform, Data copy), People, Audit, Logs | Fait tourner l'installation : chargement des fichiers, copies de données, journal technique |

Le BPE et l'administrateur technique sont **toujours deux personnes différentes** : un identifiant de `TECH_ADMINS`
qui tiendrait aussi le rôle BPE s'ouvre en administrateur technique seulement, et `ito-production-service-management
check` le signale. Le périmètre par entité ou par pôle viendra avec le référentiel officiel des entités.

## La connexion

Deux modes, réglés par `AUTH_MODE` :

- **`choose`** (poste de travail, serveur de développement) : pas de page de connexion. L'application s'ouvre sous la
  première personne BPE ; **View as**, dans le menu du compte, passe sous n'importe quelle autre
  personne active. Refusé en production.
- **`sso`** : le SSO de la banque, en OpenID Connect, par la librairie **sso_cib** du CTO Office. Le mécanisme est dans
  le socle commun (`bnp_shared.sso`) ; ITO Production Service Management y ajoute ses deux adresses, `/sso/login` et `/sso/callback`.

Avec le SSO :

- **Réglages** : `AUTH_MODE=sso`, `OIDC_ISSUER_URL`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` (sans eux, l'application
  refuse de démarrer en disant lequel manque). Facultatifs : `OIDC_REDIRECT_URI` (sinon `APP_BASE_URL` +
  `/sso/callback`), `OIDC_SCOPES`, `OIDC_USE_PKCE`, `OIDC_AUTHORIZATION_ENDPOINT`, `OIDC_TOKEN_ENDPOINT`.
  `ito-production-service-management check` dit si le serveur d'identité répond et donne l'adresse de retour à faire enregistrer, jamais
  le secret.
- **Qui entre** : la personne est cherchée dans People par l'UID de la banque, puis par l'identifiant du SSO, puis
  par l'email, puis par les mots de son nom. Une seule personne doit correspondre : elle prend alors l'UID (ou
  l'identifiant) du SSO, et l'email du SSO s'il lui manquait ; chaque changement est dans l'Audit.
- **Sans accès** (inconnu, rendu inactif, sans rôle) : page **No access to ITO Production Service Management**, avec ce que le SSO a donné
  et un bouton Contact the team dont le mail est déjà rempli. La tentative est dans l'Audit.
- **Retour du SSO qui échoue** : l'application relance la connexion toute seule, une fois ; la page qui dit pourquoi
  ne vient qu'au second échec de suite.
- **View as avec le SSO** : l'administrateur technique seul, dans tous les environnements ; il revient à lui-même par
  la même liste. Chaque passage est dans l'Audit, avec la personne que le SSO avait reconnue.
- **Administrateurs techniques** : `TECH_ADMINS` (identifiants du SSO, séparés par des virgules) les déclare à chaque
  démarrage. Une base neuve s'ouvre donc à eux.
- sso_cib n'existe que sur l'Artifactory de la banque : le dépôt désigne une doublure pour le poste de développement
  (`libs/sso-cib-standin`), que le `Dockerfile` retire et que le lanceur du poste remplace par le vrai paquet.

## Faire tourner l'application

Il faut Python 3.14 et **uv** (`brew install uv` sur le poste de développement).

```bash
uv sync -p 3.14 --extra web --extra dev --extra sso
cp .env.example .env
.venv/bin/ito-production-service-management init-db
.venv/bin/ito-production-service-management seed-demo
.venv/bin/uvicorn --factory ito_production_service_management.ui_web.app:create_app --port 8809
```

L'application répond sur `http://localhost:8809` (port réservé à ITO Production Service Management dans le kit). Elle
s'ouvre sous `BPE-LEAD` (BPE) ; View as passe sous `SO-HOSTING` (Service Owner), `BEN-ENTITY` (Beneficiary),
`CTO-OFFICE` (CTO Office) ou `TECHADMIN` (administrateur technique). Toutes ces personnes sont inventées, leurs mails
finissent en `example.invalid`.

La base est PostgreSQL : l'adresse dans `DB_POSTGRES_HOST`, `DB_POSTGRES_PORT`, `DB_POSTGRES_DATABASE`,
`DB_POSTGRES_USER`, `DB_POSTGRES_PASSWORD`, le schéma dans `DATABASE_SCHEMA` (voir `.env.example`). Data Platform :
`DATA_URL`, `DATA_TOKEN`, et pour chaque fichier sa source (`DATA_<KIND>_SOURCE`, par défaut `psm_<kind>`). Pour les
tests, `make test-db` lance un PostgreSQL dans Docker.

### La ligne de commande

| Commande | Ce qu'elle fait |
|---|---|
| `ito-production-service-management init-db` | Crée ou met à jour la base (copie la base avant une migration) |
| `ito-production-service-management first-admin <identifiant>` | Déclare la première personne, BPE par défaut |
| `ito-production-service-management seed-demo` | Déclare les personnes fictives dans une base vide (refusé en production et dès qu'une vraie personne est déclarée) |
| `ito-production-service-management seed-demo --if-empty` | La même chose, seulement si personne n'est déclaré (démarrage du conteneur) |
| `ito-production-service-management seed-demo --replace` | Remet les personnes fictives par-dessus des personnes fictives, après une copie de la base |
| `ito-production-service-management seed-demo --empty` | L'administrateur technique TECHADMIN seul (la base neuve du poste) |
| `ito-production-service-management backup` | Copie la base maintenant, dans `data/backups` |
| `ito-production-service-management restore` | Liste les copies ; `restore <nom> --yes` en remet une (la base remplacée est copiée d'abord) |
| `ito-production-service-management reset --yes` | Hors production : vide toutes les tables, journal compris, après une copie, puis déclare les personnes fictives (`--empty` : TECHADMIN seul) |
| `ito-production-service-management load-file <type> <fichier>` | Essaie un fichier du métier (`services` : le catalogue, `contracts` : le registre, `budget`) : ce qu'il contient, les lignes refusées et à regarder ; rien n'est écrit. `--yes` le charge après une copie de la base, par Data Platform |
| `ito-production-service-management undo-load <type> --yes` | Défait le dernier chargement d'un type, après une copie de la base ; ses lignes restent, le chargement d'avant est relu |
| `ito-production-service-management new-secret` | Tire une clé pour signer les cookies de connexion |
| `ito-production-service-management check` | Diagnostic : environnement, SSO, base, personnes, Data Platform, sauvegardes, variables du `.env`. Ne modifie rien |

### La sauvegarde de la base

La base ne doit jamais se perdre. Des copies (chaque ligne de chaque table, en JSON compressé) sont prises dans `data/backups` : une par jour (l'application la fait
elle-même, au démarrage puis chaque heure si elle manque), avant une migration, une restauration, une copie de
données ou un chargement, et à la main par `ito-production-service-management backup`. Les copies de plus de 30 jours partent, les 10
dernières restent toujours. La même ronde horaire efface les fichiers essayés et jamais chargés au bout d'un jour et
vérifie la chaîne du journal.

Les copies sont dans le même volume que la base : elles protègent d'une erreur, pas de la perte du volume, que
l'intégrateur sauvegarde comme ses autres volumes.

## Poser l'application sur un poste de travail

Le poste ne peut rien télécharger : tout y arrive en texte collé dans la console.

```bash
.venv/bin/python tools/delivery/build_delivery.py --record
```

Les blocs à coller sont écrits dans `tools/delivery/out/` : mise à jour depuis la
livraison précédente, installation complète. Sur le poste, `tools/local/lancer-local.ps1` (dans le Terminal : `tools/local/lancer-local.sh`) trouve Python, installe uv
puis les paquets (au besoin depuis le miroir interne de `valeurs-bnp.psd1`), crée la base, y déclare les personnes
fictives et ouvre le navigateur sur `http://localhost:8809`. Une livraison n'écrase jamais un fichier modifié sur le
poste, ni `.env`, `data\`, `.venv`, `valeurs-bnp.psd1` ou le logo de la banque.

La livraison, la publication et la création d'un dépôt GitHub ne se font qu'avec l'accord du responsable du kit.

## Installer sur le serveur de la banque

`tools/local/zip-livraison.ps1` fait, sur le poste, le zip de l'intégrateur : `Dockerfile` (Python 3.14, paquets par
`uv sync` depuis l'Artifactory seul), `docker-compose.yaml` (service, conteneur et volume `ito-production-service-management`, port 8809,
`user 1000:1000`, `read_only`, `.env-dev`), `REMISE-A-ZERO.txt` et `VARIABLES-A-REPORTER.txt`. Les adresses de la banque
viennent de `deploiement-bnp.psd1` du poste, jamais du dépôt.

Au démarrage, l'image met la base à jour puis sert l'application ; `/health` répond quand elle est prête. En
`ENVIRONMENT=DEV`, les personnes fictives sont déclarées au premier démarrage. En production, il faut
`AUTH_MODE=sso`, les trois réglages `OIDC_*` et `SECRET_KEY` : sans eux, l'application refuse de démarrer.

## Vérifier le travail

```bash
make check
PYTHONPATH=libs/ui .venv/bin/python -m bnp_ui.audit .
PYTHONPATH=libs/ui uv run --no-project --with playwright python -m bnp_ui.responsive .
```

Style, types, tests avec la couverture (90 % minimum), conformité au kit UI, et rendu à toutes les largeurs (le
contrôle lance puis arrête lui-même le serveur). `tests/web/test_production_guards.py` tient la table des adresses
de l'application comme un contrat et refuse chaque formulaire sans son jeton.

## Exigences

[docs/exigences.md](docs/exigences.md) : une exigence par action d'un utilisateur, « En tant que ..., je veux ...,
pour ... ». Un test qui la prouve la déclare (`@pytest.mark.exigence("EX-012")`).

## Pour aller plus loin

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) : comment le code est rangé
- `docs/format-*.md` : les colonnes des fichiers du métier, leurs règles de chargement et les hypothèses prises (à confirmer avec l'équipe)

## Version

La version de `pyproject.toml` est le numéro de la livraison (`0.<livraison>.0`), écrite par le script de livraison.
Elle s'affiche en bas du menu du compte, à côté de la version du kit UI.
