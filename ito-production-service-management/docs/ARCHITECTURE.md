# Architecture

ITO Production Service Management est une application FastAPI + Jinja sur PostgreSQL, sans ORM : le contrat
`bnp_shared.sql_store` (tables décrites dans `models.py`, lectures par `session.read`, écritures par les `Table`). Le
socle vient de HC Monitoring ; le kit UI (`libs/ui/bnp_ui`) et bnp-shared (`libs/shared/bnp_shared`) sont des copies,
jamais modifiées ici.

```
apps/ito_production_service_management/ito_production_service_management/
  models.py          tables psm_ et leurs lignes
  settings.py        réglages (.env), dont les sources Data Platform de chaque fichier
  jobs.py            ligne de commande
  diagnostics.py     ito-production-service-management check
  demo_data.py       personnes fictives, une par rôle
  services/          règles, droits, écritures
  ui_web/            écrans minces (routes, gabarits, static)
migrations/          0001_initial.sql, LIVREES.txt
```

## Les services

- `access.py` : rôles (BPE, Service Owner, Beneficiary, CTO Office, Tech Admin), menus, `require`.
- `rights.py` : les droits partagés avec IA Project Hub (`/health/droits`), l'écran People du kit.
- `admin.py` : personnes, connexion par le SSO, retrait des lignes Tech Admin (le rôle vient de `TECH_ADMINS` seul).
- `journal.py` : le journal scellé (`audit_events`, `psm_journal_seals`) ; `audit_view.py` le lit en phrases.
- `data_platform.py` : chaque fichier du métier passe d'abord par Data Platform : envoyé à sa source, relu, comparé,
  puis chargé ici depuis ce que Data rend ; retiré de Data si le chargement échoue ou si le fichier est défait.
  `data_link.py` : où en est le lien avec Data (page Data Platform).
- `backup.py`, `snapshot.py`, `data_copy.py` : copies de la base, copie des données d'une installation à une autre.
- `housekeeping.py`, `techlog.py`, `page.py`, `counters.py`, `prefs.py`, `exports.py` : le reste du socle.

## Les écrans

- `routes/auth.py` : connexion (`choose`, `sso`), View as, page No access.
- `routes/business.py` : Contracts et Budget (en attente des fichiers du métier).
- `routes/admin.py` : People, Audit, Logs, Data Platform, Data copy.
- `app.py` : santé, droits partagés, hub, sondage, tâches pour le Portail Manager, erreurs, tour horaire (copie du
  jour, ménage, retraits dus à Data, vérification du journal).

## La base

PostgreSQL, schéma `DATABASE_SCHEMA`. Une migration `.sql` par lot dans `migrations/`, écrite dans `LIVREES.txt` une
fois livrée et jamais changée ensuite. Tant que rien n'est livré, `0001_initial.sql` se réécrit.

## Les fichiers du métier (lot 2)

- `services/files.py` : lecture d'un classeur Excel ou de son export CSV (`;`, virgule décimale), cellules rendues
  simples (texte, nombre, date AAAA-MM-JJ) puis lues par des règles communes (montants `1 227 €`, pourcentages, dates
  impossibles `00/01/1900`, `#REF!`).
- `services/catalogue_file.py`, `contracts_file.py`, `budget_file.py` : un fichier chacun, lu par la position de ses
  colonnes, avec ce qu'il refuse (la ligne empêche le chargement) et ce qu'il signale (chargé, à regarder).
- `services/business.py` : essai sans rien écrire, chargement par Data Platform (les lignes envoyées, relues, puis lues
  à nouveau depuis ce que Data rend), journal `file.load` / `file.unload`, chargement défait.
- Tables `psm_entities`, `psm_services`, `psm_contract_versions` (une ligne par version), `psm_contract_services`,
  `psm_contract_chases`, `psm_contract_reviews`, `psm_budget_lines`, `psm_load_notes` : chaque ligne porte son
  chargement ; tous les chargements restent, l'historique avec eux.

## Les grilles (lot 3)

`services/grids.py` lit les lignes des chargements en place et les range en cascade (`cascade`) : chaque groupe de
chaque niveau, trié par son libellé (vide en dernier), avec ses mesures, puis les lignes sous le dernier niveau. Les
niveaux viennent de l'adresse (`?by=`, dans l'ordre donné) ou de la première vue. Le serveur envoie toutes les lignes,
repliées sous le premier niveau ; `app.js` les déplie (`trees`) et réordonne les niveaux tirés (`levels`).

- Contracts : la dernière version de chaque contrat du registre (numéro de version, puis ligne), ou ses services.
- Budget : un exercice (année et catégorie) se lit dans le dernier chargement non défait qui le porte, ce qui permet de
  charger un Forecast seul sans perdre le Budget. Les lignes d'effectif ne sont jamais montrées. Deux exercices
  comparés : chaque ligne porte son côté, chaque groupe compte les deux.

## Les saisies (lot 4)

Ce qui est saisi reste dans ses propres tables (`psm_declarations`, `psm_budget_changes`, `psm_derogation_events`,
`psm_tool_contracts`, `psm_tool_contract_services`, `psm_contract_changes`), jamais dans celles d'un chargement :
défaire ou refaire un chargement ne touche aucune saisie.

- Une ligne du budget se nomme par sa clé (Line ID, codes Regent du destinataire et du bénéficiaire, service,
  variante) dans son exercice. `grids.budget_rows` lit le fichier en place puis applique la dernière correction non
  abandonnée et la dérogation (`budget_entries.effective`) : tant que rien ne la change, une ligne garde les montants
  du fichier ; sinon volume x prix unitaire x (1 - remise), ou le prix fixe de la dérogation. Une correction garde
  le volume et le prix du fichier sur lequel elle a été faite : s'ils changent, la ligne est « File differs ».
- Un exercice déclaré (Budget, Forecast) refuse toute saisie ; une correction va dans l'Estimate, où une ligne
  absente est ajoutée (`kind = add`, ses champs en JSON). Un Estimate fait de lignes ajoutées seules apparaît dans la
  liste des exercices.
- Un contrat de l'outil partage sa clé (référence SC sans version) avec le registre ; il n'est pas créé si le
  registre le porte, et signalé si un registre chargé ensuite le porte.

## Le cycle du budget (lot 5)

- Une formule s'applique aux lignes d'un groupe de la grille, relues au moment de l'appliquer (refus si leur nombre a
  changé depuis l'aperçu). Chaque ligne reçoit sa correction du lot 4, rattachée au lot (`psm_budget_batches`, la
  règle en JSON, les montants avant et après) : elle reste par-dessus les chargements et se défait ligne à ligne.
- Le Budget N+1 se prépare une fois depuis l'Estimate N : chaque ligne devient une ligne ajoutée de l'outil, son prix
  unitaire relevé de l'inflation et son volume de la croissance de son domaine ; une dérogation de l'outil est reprise.
  Une ligne ajoutée que le fichier chargé ensuite porte aussi n'est signalée que si le volume ou le prix diffèrent ;
  gardée, elle devient une correction sur le fichier.
- Une photo garde les lignes de l'Estimate telles que la grille les montre (`psm_snapshot_lines`, une ligne JSON
  chacune), sans le lien vers leurs saisies : elle ne bouge plus quand l'Estimate change.

## Refacturations et facture (lot 6)

- Les refacturations reçues de la finance sont un quatrième fichier du métier (`recharges`), chargé par Data Platform
  comme les autres et jamais modifié dans l'outil. Leur format est supposé (`docs/format-refacturations.md`).
- La facture d'une entité réunit les lignes de l'exercice dont elle est le destinataire (par pays dès qu'il y en a
  plusieurs : facturation centralisée), puis ses refacturations du même exercice. Le rapport des coûts donne, par
  entité, montant initial, remise, montant facturé, refacturations et total.

## Contrôles, tableau croisé, rapports (lot 7)

- Les contrôles sont des règles du code (`services/checks.py`), relancées à chaque lecture. Une alerte vue garde ce que
  la règle disait : si la ligne change et que la règle dit autre chose, l'alerte revient.
- Le tableau croisé et les rapports lisent les lignes telles que la grille les montre (saisies comprises). Un tableau
  gardé est l'adresse de la page, pour sa personne seule.

## Périmètre et documents (lot 8)

- Le catalogue des rôles déclare deux dimensions (contrat des droits partagés, lu par IA Project Hub) : `entity` pour
  Beneficiary, `service` pour Service Owner. Les valeurs viennent des fichiers en place ; donner une valeur inconnue est
  refusé. Le périmètre d'un rôle est remplacé à chaque attribution et retiré avec le rôle.
- `services/scope.py` filtre contrats, lignes, factures, tableau croisé et rapports. Un bénéficiaire ne lit jamais le
  montant initial, la remise ni le prix unitaire.
- Les revues de service et les documents communs ne sont que des liens vers l'espace documentaire.

## Catalogue, entités, champs ajoutés, recertification (lots 9 à 12)

- Le catalogue se lit toujours fusionné (`services/catalogue.py`) : le fichier chargé, puis les changements du BPE
  par-dessus, chacun avec sa valeur d'avant et ce que disait le fichier ; un fichier chargé ensuite qui contredit un
  champ changé le signale « File differs », le BPE garde le changement ou revient au fichier. Un service ajouté dans
  l'outil ne se défait pas, il se retire. L'export pour le portail reprend les colonnes du fichier des services.
- Le référentiel des entités est un fichier du métier comme les autres ; chargé, il remplace la légende du fichier
  budget partout (`services/entities.py`) : choix d'une entité, noms des grilles et de la facture, périmètres, contrôles
  des fichiers chargés ensuite.
- Un champ ajouté est un niveau de grille comme une colonne des fichiers ; renommé, il garde ses valeurs ; retiré, il
  n'est plus montré, ses valeurs restent. Une valeur n'est jamais écrasée : la dernière écrite fait foi.
- La recertification fige à l'ouverture la liste des services actifs ; les Service Owners se lisent sur `psm_perimeters`.

## Ce qui viendra

Le référentiel officiel des entités par Data Platform ; la liste des champs à ajouter ; les
étapes du contrat entre brouillon et validé, puis signature et résiliation, quand l'équipe les aura envoyées.
