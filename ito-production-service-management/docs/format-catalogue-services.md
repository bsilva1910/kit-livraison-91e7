# Format du catalogue des services (fichier de l'équipe)

Repris du prototype (ito-production-service-management-proto, 10/12/2026). Le chargement le lit tel quel : `services/catalogue_file.py`, colonne par colonne à la position dite ici ; les vrais intitulés ne sont pas dans le code, seuls quelques titres qui ne nomment rien d'interne sont vérifiés.

Relevé le 10/12/2026 depuis des photos du fichier Excel de l'équipe et de son export CSV, montrés par le responsable du
kit. **Seule la structure est reprise ici** : aucune valeur, aucun nom de personne, d'adresse, de service ni de texte de
fiche. Les intitulés qui nomment un outil interne de la banque sont rendus génériques ; les vrais intitulés restent sur
le poste, hors du dépôt.

## Le fichier

- **Plusieurs feuilles** :
  - une feuille par périmètre. Celle de l'activité est « ITO Production » ; les autres lignes métier informatiques du pôle en ont chacune une, une dizaine en tout ;
  - une feuille de suivi des revues du catalogue ;
  - une feuille de suivi du catalogue, sans doute l'historique des changements.

  Seule la feuille de l'activité a été montrée. Les deux feuilles de suivi restent à voir (questions ouvertes).
- L'export CSV de la feuille est en `;`, sur deux lignes d'en-tête :
  - la première ne porte que le groupe « Service Owner », au-dessus des colonnes Name et Email ;
  - la seconde porte les intitulés des colonnes.
- **Une ligne par service ou sous-service**, une quarantaine pour l'activité. Plusieurs lignes peuvent partager la même
  référence : un service découpé en sous-services (`SCnnn-A`, `SCnnn-B`...) garde sa référence `SCnnn` sur chaque ligne.
  **La référence seule n'est donc pas une clé** : la clé est le code en tête du nom du catalogue.
- Les dernières colonnes sont de **longs textes sur plusieurs lignes** :
  - avec des retours à la ligne et des `;` dans la cellule, entourés de guillemets dans le CSV ;
  - avec, dans le texte, des listes à tirets, des blocs par région et un tableau de KPI séparé par des tabulations.

  Le chargement doit lire un vrai CSV, avec ses champs entre guillemets, ou directement le fichier Excel.
- Pas de colonne de prix : le prix unitaire d'un service est dans le fichier budget (à recevoir).

## Les colonnes (feuille de l'activité)

| Col. | Colonne | Type | Remarque |
|---|---|---|---|
| A | Status | liste | Active, Retired, et une valeur pour les lignes gardées seulement pour le rapprochement des services dans Power BI |
| B | publié sur le portail du catalogue | oui / non | |
| C | Last time update | date | jj/mm/aaaa |
| D | Domain | liste | une dizaine de domaines (poste de travail, familles d'infrastructure, télécom et centres de données, management de la production, sécurité de production...) |
| E | Availability | liste multiple | régions écrites en mots-clés `#AMER`, `#APAC`, `#MEA`, `#EMEA`, et un code pour l'Inde ; parfois une précision entre parenthèses (utilisateurs d'un seul pays) |
| F | Reference | texte | `SC` suivi de trois chiffres ; partagée par les sous-services |
| G | Catalogue Name | texte | `SCnnn - Nom`, ou `SCnnn-X - Nom - Sous-nom` pour un sous-service : **la clé de la ligne** |
| H | Services URLs | adresse | la fiche du service sur le portail du catalogue (un numéro de fiche dans l'adresse) |
| I | Service Owner : Name | texte | une personne |
| J | Service Owner : Email | texte | son adresse |
| K | Personal Data - Role of Supplier | liste | Controller, Processor, ou vide |
| L | Allocation key | texte | `Unit Rate: Amount of <unité>` : utilisateurs, messages, serveurs, postes virtuels, To de stockage, salles de réunion, instances... ; **l'unité dans laquelle le budget compte le volume** |
| M | Service Description | texte long | commence par « disponible quand le prestataire est situé dans la région de : `#...` » ; parfois un paragraphe par région ; parfois « depuis début 2025, ce service n'est plus dans le périmètre » (rendu par une autre équipe) ; répète parfois la criticité, le rôle sur les données personnelles et la clé de répartition |
| N | Service Content | texte long | ce que fait le service, en liste à tirets, parfois par région |
| O | Service Criticality | liste | Critical, Not Critical ; parfois « dépend du bénéficiaire » écrit dans la description |
| P | Service Commitments | texte long | « The KPIs applicable for this service are: » suivi d'un tableau KPI ID, KPI Name, Type (Main ou Secondary), ou un bloc INCIDENTS (incidents du dernier mois par priorité, durée moyenne de résolution par priorité, SLA de résolution tenus ou non) |
| Q | Support | texte long | blocs SERVICE HOURS, Support ON SITE (jours et heures par région, avec le fuseau), Time constraints, Support ON CALL, SERVICE SUPPORT MATRIX (niveaux 1, 2, 3, boîte de contact, région du prestataire) |
| R... | (vides) | | colonnes vides en fin de ligne |

KPI vus dans Service Commitments (identifiant, nom), les mêmes pour tous les services :

- KPI01 Customer Satisfaction (CSAT) ;
- KPI06 Rate of Answered Calls ;
- KPI07 Average speed to Answer calls (ASA) ;
- KPI08 First contact resolution (FCR) ;
- KPI09 NPS ;
- KPI10 Resolution at first level support (FLR).

D'autres identifiants existent. La liste complète est à reprendre du fichier.

## Ce que l'outil en fait

- Une fiche de service par ligne, clé `SCnnn` ou `SCnnn-X` (code en tête du Catalogue Name). Un sous-service garde le lien vers son service.
- Le domaine, la criticité, le rôle sur les données personnelles et le statut deviennent des listes.
- Les régions deviennent une liste multiple ; la précision entre parenthèses est gardée en note.
- Le Service Owner devient une personne de l'application (nom et adresse lus du fichier sur le poste, jamais dans le dépôt).
- La clé de répartition donne l'**unité du volume** du budget.
- Les longs textes (description, contenu, support) sont gardés tels quels, retours à la ligne compris, et montrés sur la fiche.
  - Les KPI de Service Commitments peuvent se lire en lignes (identifiant, nom, Main / Secondary). La rubrique Performance étant retirée, ils ne servent pour l'instant qu'à la fiche.
- Le lien vers le portail du catalogue est gardé.
- Un service d'un contrat du registre (`Service #nn`, écrit « SCnnn - Nom ») se rattache à la fiche par son code. Un ancien nom sans code reste à rattacher à la main.

## Ce que le chargement doit dire

- Deux lignes avec le même code en tête du Catalogue Name : refusé, avec les deux lignes.
- Une ligne sans code : refusée, avec sa raison.
- Une région inconnue dans Availability, ou une clé de répartition qui ne suit pas `Unit Rate: Amount of ...` : gardées et signalées.
- Une ligne Retired : chargée et marquée retirée. Les contrats qui l'avaient la gardent dans leur historique.

## Questions ouvertes

TO CONFIRM

- Les deux feuilles de suivi (revues du catalogue, suivi du catalogue) : leurs colonnes, et faut-il reprendre leur contenu dans le journal de l'outil ?
- Les feuilles des autres lignes métier : hors périmètre, ou la même structure à charger plus tard ?
- Le statut réservé au rapprochement des services dans Power BI : reste-t-il utile une fois l'outil en place ?
- Le format attendu par le portail du catalogue pour l'export (EX-120 du prototype) : est-ce exactement ces colonnes ?
- Le prix standard d'un service : vient-il du fichier budget, ou faut-il l'ajouter au catalogue ?

## Hypothèses retenues pour l'implémentation

Prises par le responsable du kit le 10/12/2026 pour avancer sans attendre l'équipe. Chacune reste TO CONFIRM à la
prochaine revue.

- **Feuilles** : seule la feuille de l'activité est chargée ; son nom est un réglage. Les autres lignes métier sont
  hors périmètre. Les deux feuilles de suivi ne sont pas chargées : le journal de l'outil commence au chargement.
- **Statut réservé au rapprochement Power BI** : chargé comme troisième statut, caché du catalogue et de la vitrine,
  gardé pour rattacher les lignes de budget et de contrat.
- **Export pour le portail** : les mêmes colonnes, dans le même ordre, pour les services actifs et publiés.
- **Prix standard** : il ne vient pas du catalogue mais du fichier budget (voir `format-budget.md`) ; la fiche du
  service le montre par exercice.
