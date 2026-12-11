# Format du fichier budget (fichier de l'équipe)

Repris du prototype (ito-production-service-management-proto, 10/12/2026). Le chargement le lit tel quel : `services/budget_file.py`, colonne par colonne à la position dite ici ; les vrais intitulés ne sont pas dans le code, seuls quelques titres qui ne nomment rien d'interne sont vérifiés.

Relevé le 10/12/2026 depuis des photos du fichier Excel de l'équipe et de son export CSV, montrés par le responsable du
kit. **Seule la structure est reprise ici** : aucun montant, volume, nom d'entité, de personne, de service, de projet ni
de centre de coûts. Les intitulés qui nomment un outil interne de la banque sont rendus génériques (« l'outil
financier » pour l'outil où l'équipe déclare le budget) ; les vrais intitulés restent sur le poste, hors du dépôt.

## Le fichier

- **Un classeur pour trois exercices** : son nom dit budget de l'année N, forecast de l'année N, budget de l'année N+1.
  Les trois sont dans la même feuille, une ligne par exercice : ce n'est pas un fichier par exercice.
- Une vingtaine de feuilles :
  - **la feuille maîtresse**, une ligne par ligne de budget : c'est la seule à charger ;
  - **une liste de contrôle de la campagne** (voir plus bas) ;
  - **des tableaux croisés** sur la feuille maîtresse : un par service à faire confirmer par son équipe, un par
    exercice pour la communication aux bénéficiaires, une comparaison forecast N / budget N+1 ;
  - **une légende des codes Regent** (code Regent -> entité) : le référentiel des entités de l'équipe ;
  - un suivi et les factures du premier semestre, non montrés.
- L'export CSV de la feuille maîtresse est en `;`, une ligne d'en-tête, montants écrits avec le signe euro et l'espace
  des milliers (`1 227 €`), remises en pourcentage (`26%`).
- Des colonnes de recherche sont cassées (`#REF!`) sur toutes les lignes : formules dont la source a disparu.
- Des lignes sont surlignées à la main (lignes ponctuelles du forecast) : la couleur ne se lit pas au chargement.

## La feuille maîtresse, colonne par colonne

| Col. | Colonne | Type | Remarque |
|---|---|---|---|
| A | code Regent du prestataire | nombre | l'entité qui rend le service (presque toujours la même) |
| B | code Regent du destinataire de la facture | nombre | |
| C | code Regent du bénéficiaire | nombre | souvent vide : alors le bénéficiaire est le destinataire de la facture |
| D | Line ID | texte | `REGION-ANNEE-nnn` ; **pas unique** : une même ligne est répétée pour plusieurs destinataires, et d'un exercice à l'autre |
| E | Year | nombre | l'année de l'exercice |
| F | Financial category | liste | Budget, Forecast (Estimate attendu, non vu) |
| G | Recharge model | liste | refacturation analytique, facture, non déclaré à l'outil financier, N/A |
| H | Cluster (provider) | liste | le périmètre de l'activité |
| I | Invoice issuer | liste | l'entité qui émet la facture |
| J | Invoice recipient | texte | l'entité qui reçoit la facture (nom libre, souvent « métier + pays ») |
| K | Cluster (Invoice recipient) | liste | le métier du destinataire, ou « hors périmètre » |
| L | Cost nature name | liste | nature de coût : autres refacturations émises, externalisation, hors périmètre... |
| M | Service sold type | liste | code court (`1.a`, `2.a`...) ou N/A |
| N | Region (recipient) | liste | EMEA, AMER, APAC, N/A |
| O | Beneficiary / Cluster (recipient) | liste | le métier bénéficiaire, avec la précision « hors périmètre » |
| P | Beneficiary (recipient) | liste | le métier bénéficiaire, nom court : **le premier niveau des rapports** |
| Q | Country (recipient) | liste | le pays du bénéficiaire : **le deuxième niveau des rapports** |
| R | Domain (provider) | liste | le domaine du service, mêmes valeurs que le catalogue |
| S | Service type | texte | le service du catalogue, `SCnnn - Nom` ; aussi des lignes hors catalogue (matériel refacturé tel quel, projet ponctuel) |
| T | Service Details | texte | la variante du service (une offre du service, une option, un mode) |
| U | Project code | texte | le projet dans l'outil financier, `PRJ` suivi de six chiffres |
| V | Project name | texte | |
| W | Volumes | nombre | parfois décimal |
| X | Unit | liste | l'unité du volume : utilisateurs, messages, salles de réunion, effectif, clé de répartition... ; la même que la clé de répartition du catalogue |
| Y | Unit cost | montant | le prix unitaire ; vide pour une ligne à montant fixe |
| Z | Initial charge (in EUR) | montant | volumes x prix unitaire, ou montant fixe |
| AA | Discount | pourcentage | la dérogation : 0 % le plus souvent, parfois partielle, 100 % pour une ligne offerte |
| AB | Charge (in EUR) | montant | montant initial x (1 - remise) : **ce qui est facturé** |
| AC | Cost center (provider) | texte | `C` suivi de cinq chiffres |
| AD | Cost center (recipient) | texte | un code, ou « à définir » |
| AE | Comment | texte | |
| AF | Source | texte | d'où vient le volume : fichier de confirmation des volumes, confirmé par l'équipe du service, effectif, liste d'une personne, contrat, extraction d'un outil |
| AG | mise à jour après le premier envoi à l'outil financier | texte | reprise de l'année précédente, ou mise à jour |
| AH | déclaré dans l'outil financier le | date | |
| AI | à déclarer dans l'outil financier | oui / non | |
| AJ | commentaire du contrôle financier | texte | porte en fait souvent le domaine |
| AK | Flagship | texte | recherche cassée (`#REF!`) |
| AL | Macro stream | texte | recherche cassée (`#REF!`) |
| AM... | (légende) | | cellules de couleur « à corriger », « en attente de confirmation » au-dessus des données, pas des colonnes |

Les lignes « effectif » (unité effectif, montant 0) donnent le nombre de personnes d'un bénéficiaire par pays : elles
servent de base aux volumes, elles ne se facturent pas.

## La liste de contrôle de la campagne

Une ligne par bénéficiaire et pays, qui suit la campagne budgétaire :

- courriel préparé ;
- bénéficiaire, pays ;
- créé dans le forecast N, créé dans le budget N+1 (oui / non) ;
- revu ;
- une colonne par personne de l'équipe qui a fourni des volumes, une colonne par service dont l'équipe doit
  confirmer les volumes : en attente, terminé, N/A ;
- communiqué par (le rôle BPE), graphique créé, communication envoyée, commentaire, retours après communication.

C'est le **processus de la campagne** que l'outil doit porter : volumes à faire confirmer par chaque équipe de service,
puis communication au bénéficiaire et ses retours.

## Les tableaux croisés

Tous lisent la feuille maîtresse, filtrés par émetteur de facture, exercice et catégorie :

- par service, à faire confirmer : bénéficiaire > pays > service > variante, puis volumes, montant initial et montant
  facturé, par exercice et catégorie côte à côte ;
- par exercice, pour la communication : bénéficiaire > pays > destinataire de la facture > service > variante, volumes et
  montant, avec les sous-totaux ;
- forecast N contre budget N+1 : bénéficiaire > pays > service, volumes et montant des deux côte à côte.

Ce sont les **rapports standard** de l'outil (EX-116 du prototype) et ses tableaux croisés (EX-115 du prototype).

## Ce que l'outil en fait

- Une **ligne de budget** par ligne du fichier, rattachée à un exercice (année, catégorie Budget / Forecast / Estimate).
- Prestataire, destinataire de la facture et bénéficiaire viennent du **référentiel des entités** par leur code Regent
  (légende des codes Regent) ; un bénéficiaire vide reprend le destinataire de la facture.
- Le service se rattache au **catalogue** par le code en tête de Service type ; une ligne hors catalogue reste
  possible (matériel, projet ponctuel), marquée comme telle.
- Les montants se **recalculent** : montant initial = volumes x prix unitaire (ou montant fixe), montant facturé =
  montant initial x (1 - remise). Une remise est une dérogation : elle demande une raison et une approbation (EX-106 du prototype).
- Les colonnes de l'outil financier deviennent le **gel** de la ligne : déclarée le, à déclarer, changée depuis
  (EX-107 du prototype).
- La source du volume est gardée sur la ligne.
- Les colonnes cassées (`#REF!`) et la légende de couleur ne se chargent pas.
- Tout le fichier est chargé : **l'historique** des exercices présents (EX-112 du prototype).

## Ce que le chargement doit dire

- Un code Regent inconnu de la légende : ligne gardée et signalée.
- Un service qui n'est pas au catalogue : gardé, marqué hors catalogue, signalé.
- Un montant facturé qui ne vaut pas volumes x prix unitaire x (1 - remise), à l'euro près : gardé tel quel et signalé.
- Deux lignes identiques sur la clé (Line ID, exercice, destinataire, bénéficiaire, service, variante) : signalées.
- Une cellule `#REF!`, `#N/A` ou un montant illisible : la valeur est laissée vide et la ligne est signalée.

## Questions ouvertes

TO CONFIRM

- La clé d'une ligne : le Line ID n'est pas unique. Faut-il ajouter le destinataire, le service et la variante, ou l'équipe a-t-elle une autre clé ?
- La catégorie Estimate : dans ce fichier ou dans un autre ? Avec les mêmes colonnes ?
- Le code court de Service sold type (`1.a`, `2.a`...) : que signifie-t-il ? Est-ce une liste de l'outil financier ?
- Flagship et Macro stream : d'où venaient-ils ? Faut-il les reprendre ?
- Les feuilles de suivi et des factures du premier semestre : leurs colonnes ? Les factures sont-elles la facture combinée (EX-114 du prototype) ?
- Le prix unitaire standard d'un service : est-ce celui du fichier, toutes lignes confondues ? Une ligne à un autre prix est-elle une dérogation ?

## Hypothèses retenues pour l'implémentation

Prises par le responsable du kit le 10/12/2026 pour avancer sans attendre l'équipe. Chacune reste TO CONFIRM à la
prochaine revue.

- **Clé d'une ligne** : Line ID, année, catégorie, code Regent du destinataire, code Regent du bénéficiaire, service
  et variante. L'outil donne son propre identifiant ; des doublons sur cette clé sont gardés et signalés.
- **Estimate** : même structure que Budget et Forecast, dans ce fichier ou dans un autre ; le chargement accepte les
  trois catégories.
- **Service sold type** : gardé comme code, sans interprétation.
- **Flagship, Macro stream** : non chargés.
- **Suivi et factures du premier semestre** : non chargés pour l'instant ; la facture combinée se construit depuis
  les lignes.
- **Prix standard** : par service, variante et année, le prix unitaire le plus fréquent des lignes Budget de cette
  année. Une ligne à un autre prix, ou avec une remise, est une dérogation : marquée au chargement avec la raison
  « reprise de l'historique », sans approbateur.
- **Lignes effectif** : chargées à part, comme base des volumes par bénéficiaire et pays, jamais facturées.
- **Liste de contrôle de la campagne** : non chargée ; l'outil porte le processus (confirmation des volumes par
  équipe de service, communication, retours) à partir de la campagne suivante.
