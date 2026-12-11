# CLAUDE.md - ito-production-service-management

Implémentation de **ITO Production Service Management** (« ITOP Service Management » pour le responsable du kit) : le
pilotage des services de production d'ITO Production vendus aux entités du groupe. Le prototype
`~/IADev/BNP/ito-production-service-management-proto` en donne l'idée ; l'atelier du 10/12/2026 avec l'équipe métier
fixe les priorités : **les contrats et le budget**, avec les vraies données et tout leur historique (échéance : le budget
2028, 30/04/2027). Socle : **HC Monitoring** (`~/IADev/BNP/hc-monitoring`), dont ce dépôt est parti le 10/12/2026, sans
rien de son métier.

## Règles non négociables

- **Aucune donnée réelle, aucune adresse interne BNP** dans le dépôt. Valeur réelle = nom en majuscules encadré de
  deux soulignés, remplacé par la livraison depuis `valeurs-bnp.psd1`.
- **Fichiers du métier** (registre des contrats, masterfile des services, fichier du budget) : seuls les noms de
  colonnes entrent dans le dépôt (`docs/format-*.md`). Jamais une ligne d'un fichier réel, ni un nom, une référence SC,
  un centre de coûts ou une entité de la banque, même dans un test : les tests fabriquent leurs fichiers.
- **Aucun nom de personne réelle** dans les fichiers, commentaires compris (dire « le responsable du kit »,
  « l'intégrateur », « l'équipe métier », ou « consigne du JJ/MM/AAAA ») ; les personnes de `demo_data.py` sont inventées.
- **Jamais d'emoji.** Écrans en anglais ; README, CLAUDE.md et docs en français, en langage métier.
- **Python 3.14 partout**, paquets par **`uv` uniquement** (`uv sync -p 3.14 --extra web --extra dev --extra sso`),
  jamais pip. Refaire `uv lock` après tout changement de `pyproject.toml`.
- **Kit UI** (`libs/ui/bnp_ui`) et **bnp-shared** (`libs/shared/bnp_shared`) : des copies, jamais modifiées ici
  (`python -m bnp_ui.sync .` et `python -m bnp_shared.sync .` depuis leurs dépôts). Aucune couleur ni taille écrite dans
  l'application, uniquement des jetons `var(--x)` du kit. `bnp_ui.audit` à 0 erreur et 0 avertissement ;
  `bnp_ui.responsive` sans aucun écart.
- Couverture **90 % minimum**.
- Port **8809** (un port par application du kit). Tables préfixées `psm_`, schéma `ito_production_service_management`,
  préfixe bnp-data `psmd`.
- **Plan et accord du responsable du kit avant chaque lot.** Ne rien committer, pousser, publier ni livrer, et ne pas
  créer de dépôt GitHub, sans son accord.

## Contrôles

```bash
.venv/bin/ruff check . && .venv/bin/mypy && .venv/bin/pytest --cov
PYTHONPATH=libs/ui .venv/bin/python -m bnp_ui.audit .
PYTHONPATH=libs/ui uv run --no-project --with playwright python -m bnp_ui.responsive .
```

Le contrôle responsive lance puis arrête lui-même le serveur. Rien ne doit rester lancé après un essai.

## Les lots

1. **Socle** (10/12/2026, en cours) : repris de HC Monitoring sans son métier. Connexion `choose` et `sso`, rôles,
   People sur l'écran standard des droits partagés, Audit scellé, Logs, Data Platform, Data copy, sauvegardes, ligne de
   commande, santé, hub, sondage, livraison. Contracts et Budget attendent les fichiers.
2. **Chargement des fichiers du métier** (10/12/2026) : catalogue des services, registre des contrats, fichier budget,
   lus par la position de leurs colonnes (`docs/format-*.md`, `services/files.py` et `*_file.py`), essayés puis chargés
   par Data Platform (`services/business.py`), toutes les lignes ou aucune. Chaque chargement est gardé avec ses lignes
   (`load_id`), les écrans lisent le dernier non défait. Écran Business files (BPE et administrateur technique),
   `load-file`, `undo-load`. Les vrais intitulés des colonnes nomment des outils internes : ils restent hors du dépôt,
   seuls des titres neutres sont vérifiés. Les tests fabriquent leurs fichiers fictifs (`tests/business_files.py`).
3. **Contracts et Budget** (10/12/2026) : grilles en cascade comme HC Monitoring (`services/grids.py`,
   `templates/business/`, fonctions `trees` et `levels` d'`app.js`). Une vue en un clic (`*_VIEWS`, reprises des
   tableaux croisés du fichier budget et de l'atelier), puis des niveaux ajoutés, retirés, tirés dans leur ordre
   (`?by=`, vide : aucun niveau). Contracts : la dernière version de chaque contrat, ou ses services. Budget : les
   lignes à facturer d'un exercice (jamais l'effectif), ou de deux côte à côte avec l'écart ; un exercice se lit dans
   le dernier chargement non défait qui le porte. Un volume ne s'additionne que dans une même unité.
4. **Saisies** (10/12/2026) : par-dessus les chargements (décision du responsable du kit : une saisie nomme sa
   ligne ou son contrat par sa clé métier et reste à chaque nouveau chargement ; signalée « File differs » quand le
   fichier dit autre chose, gardée ou abandonnée par le BPE). `services/budget_entries.py` (ligne corrigée, dérogation
   et sa vie, exercice déclaré puis corrigé dans l'Estimate), `services/contract_entries.py` (brouillon, validé,
   services datés), `ui_web/routes/entries.py` (formulaires du BPE seul, retour à la grille telle qu'elle était).
   Chaque changement dit qui l'a demandé, l'action faite et le lien du mail (EX-070). Hypothèses à confirmer :
   dérogation posée sur une ligne (l'atelier parlait du contrat ou du client), exercice déclaré dans l'outil, étapes
   entre brouillon et validé et liste complète des champs d'un contrat (attendues par mail de l'équipe).
5. **Cycle du budget** (10/12/2026, EX-109 à EX-111 de l'atelier) : `services/budget_cycle.py`. Formule sur les
   lignes d'un groupe de la grille (aperçu, puis une correction du lot 4 par ligne, rattachée à son lot
   `psm_budget_batches`) ; Budget N+1 préparé depuis l'Estimate N (lignes « Added » ; le Line ID se répète d'un
   exercice à l'autre, donc le fichier de ce Budget chargé ensuite les rejoint : « File differs » là seulement où il
   dit autre chose) ; photo de l'Estimate (`psm_snapshots`, lignes de la grille en JSON), exercice en lecture seule
   `2026-Estimate@<id>` dans la liste, comparable.
6. **Refacturations et facture** (10/12/2026, EX-113 et EX-114 de l'atelier ; EX-092 à EX-094) : fichier « Recharges
   received » (`services/recharges_file.py`, `psm_recharges`, format supposé dans `docs/format-refacturations.md`),
   chargé comme les autres, jamais modifié. `services/invoice.py` : facture d'une entité (services par pays quand il y
   en a plusieurs, puis refacturations), rapport des coûts (BPE et CTO Office). Onglets de Budget :
   `ui_web/routes/budget_views.py` (`budget_tabs` de `routes/business.py` dit qui voit chaque onglet).
7. **Contrôles, tableau croisé, rapports** (10/12/2026, EX-115 à EX-117 ; EX-095 à EX-097) : `services/checks.py`, une
   règle par cas (hausse de plus de 30 % d'un groupe service x destinataire x bénéficiaire x pays sur l'année d'avant,
   ligne sans volume, prix hors standard sans dérogation validée dans l'outil, code Regent absent de la légende, ligne
   en double) ; une alerte vue (`psm_check_reviews`) revient si la règle dit autre chose. `services/pivot.py` : tableau
   croisé sur les niveaux de la grille, gardé par personne (`psm_user_prefs`, page `pivot:<nom>`), rapports types.
8. **Périmètre et documents** (10/12/2026, EX-122 à EX-124 ; EX-098 à EX-100) : `psm_perimeters` (dimensions `entity` et
   `service` du catalogue des rôles, valeurs prises dans la légende et le catalogue en place), `User.perimeter`,
   `services/scope.py` seul endroit du filtre ; sans périmètre, un bénéficiaire ou un Service Owner ne lit rien.
   `User.sees_costs` : jamais pour un bénéficiaire seul. `services/documents.py` : revues de service d'un contrat et
   documents communs, liens `https://` seulement (rubrique Documents).
9. **Catalogue** (11/12/2026, EX-120 de l'atelier ; EX-101, EX-102) : `services/catalogue.py`, catalogue fusionné (fichier
   chargé puis `psm_service_changes` par-dessus, comme les saisies du lot 4), lu partout (`catalogue.services`,
   `catalogue.names`) ; export pour le portail (`portal_rows`, services actifs et publiés). Écran `/catalogue`.
10. **Référentiel des entités** (11/12/2026, EX-119 ; EX-103) : cinquième fichier du métier `entities`
   (`services/entities_file.py`, `psm_entities`, format supposé `docs/format-referentiel-entites.md`) ;
   `services/entities.py` seul endroit des codes Regent et des noms (référentiel, sinon légende du fichier budget) ;
   `files.Known.where` dit lequel dans les messages ; `grids.named` remplace les noms des grilles.
11. **Champs ajoutés** (11/12/2026, EX-103 de l'atelier ; EX-104, EX-105) : `services/custom_fields.py`
   (`psm_custom_fields`, `psm_custom_values` jamais écrasées), écran Settings > Fields (`/admin/fields`), valeurs dans
   les fenêtres Contracts (bouton Fields, clé : la référence du contrat) et Budget (clé : exercice et clé de ligne),
   niveaux `f<id>` des grilles.
12. **Recertification** (11/12/2026, EX-121 ; EX-106, EX-107) : `services/recertification.py` (`psm_recertifications`,
   `psm_recert_answers`), onglet Recertification de Catalogue ; un Service Owner répond pour les services de son
   périmètre, le BPE suit et clôt, une campagne ouverte à la fois.

## Rôles

- **BPE** : tout le métier, People et Audit. La personne par défaut du poste (`BPE-LEAD`).
- **Service Owner**, **Beneficiary**, **CTO Office** : Contracts, Budget, Catalogue et Documents en lecture (le Service
  Owner répond aussi à la recertification). Lot 8 : un
  bénéficiaire lit ses codes Regent, un Service Owner ses services (périmètre donné sur People) ; CTO Office lit tout.
  Personnes fictives : `BEN-ENTITY` (90001), `SO-HOSTING` (SC901, SC902-B).
- **Tech Admin** : Data loading (Data Platform, Data copy), People, Audit, Logs. Vient du réglage `TECH_ADMINS` seul ; un
  UID de `TECH_ADMINS` qui tient aussi BPE s'ouvre en Tech Admin seulement (`BOTH_ADMINS`).

## Architecture

`docs/ARCHITECTURE.md` porte le détail.

- `services/` : **seul endroit** des règles, des droits et des écritures. Toute écriture pose sa ligne par
  `journal.record` (journal scellé, table `psm_journal_seals`, verrou 720020).
- `services/data_platform.py` : un fichier lu est d'abord envoyé à une source de Data (`DATA_<KIND>_SOURCE`, par défaut
  `psm_<kind>`), relu, comparé, puis chargé ici depuis ce que Data rend ; retiré de Data si le chargement échoue ou si
  le fichier est défait (`undone`, puis `withdraw_due` à chaque tour d'heure).
- `ui_web/` : FastAPI + Jinja, écrans minces. Une erreur métier sur un formulaire revient à la page d'origine avec la
  raison en tête (`deps.BUSINESS_ERRORS`). Une macro qui lit le contexte s'importe `with context`.
- `tests/web/test_production_guards.py` : la table des adresses est un contrat ; une route ajoutée s'y écrit.
- Un nouvel acteur d'écriture : une action dans `audit_view.TOPICS` et `VERBS`, une colonne de login dans
  `admin.LOGIN_COLUMNS`, une table dans `models.ORDERED` et `data_copy.LABELS`.
- Une migration `.sql` par lot dans `migrations/`, écrite dans `LIVREES.txt` une fois livrée, jamais changée ensuite
  (tant que rien n'est livré, `0001` se réécrit) ; une colonne ajoutée après une livraison s'écrit aussi dans
  `snapshot.ADDED`.
- **Santé** : `/health`, `/health/info` (ouverte à tous), `/health/details` et `/health/logs` (jeton de monitoring ou
  administrateur technique), `/health/acces`, `/health/droits`, `/tasks/export` (vide tant qu'aucune chose à faire
  n'est comptée).

## Données de démo

`ito-production-service-management seed-demo` déclare les personnes fictives, une par rôle : `BPE-LEAD` (BPE),
`SO-HOSTING` (Service Owner), `BEN-ENTITY` (Beneficiary), `CTO-OFFICE` (CTO Office), `TECHADMIN` (sans rôle, Tech Admin
par `TECH_ADMINS`) ; mails en `example.invalid`. Aucune donnée métier inventée : contrats, services et budget viennent
des fichiers du métier. Une base où une vraie personne est déclarée n'est jamais vidée.

## Exigences

`docs/exigences.md` : une exigence par action d'un utilisateur, « En tant que ..., je veux ..., pour ... », origine
« ajoutée le JJ/MM/AAAA par ... ». Toute action ajoutée ajoute une exigence (numéro suivant, jamais réutilisé) et un
test qui la déclare (`@pytest.mark.exigence`).

## Livraison

- Avec l'accord du responsable du kit : `caravelio/tools/livrer-tout.sh ito-production-service-management=metier` (ou
  `technique`). L'application n'est pas encore dans la chaîne du kit (`livrer-tout.sh`, `mise-a-jour-groupee.py`,
  `mesurer.py`, la table `PORTS` commune de `zip-livraison.ps1`) : à y ajouter avec son accord, à la première livraison.
- `tools/delivery/build_delivery.py --record` : empreinte dans `tools/delivery/history/`. Essai sans rien enregistrer :
  `--page` et `--out` vers le scratchpad. `installer.ps1` reste compatible Windows PowerShell 5.1.
- La version de `pyproject.toml` est le numéro de livraison (`0.<livraison>.0`), écrite par `build_delivery.py`, jamais
  à la main. Pas encore de livraison : `0.0.0`.

## Checker de la banque, à chaque release

Le pipeline de la banque passe chaque livraison : `ruff@0.16.0 format --check`, puis `uv sync --frozen` (le groupe dev
seul) et les tests.
- **Format** : `uvx ruff@0.16.0 format .` avant de livrer, puis `ruff check`.
- **`[dependency-groups] dev`** : tout ce que les tests importent.
- **Dockerfile** : `uv sync --no-dev ...` sans `--frozen`.
- **Les tests passent dans les conditions du pipeline** : `python3 ~/IADev/Perso/caravelio/tools/ci-banque.py . --etat
  /tmp/ci`. Un test ne lit jamais l'environnement où il est lancé, ni un fichier non livré.
- **Un test ne croise jamais une tâche de fond** : un test qui ouvre l'application attend la fin du premier tour de ses
  tâches (`tests/web/screens.settled`) avant d'écrire, restaurer ou vider la base ; une écriture qui verrouille beaucoup
  de tables se joue par `postgres.retried` de bnp-shared.
