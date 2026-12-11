# Format du registre des contrats (fichier de l'équipe)

Repris du prototype (ito-production-service-management-proto, 10/12/2026). Le chargement le lit tel quel : `services/contracts_file.py`, colonne par colonne à la position dite ici ; les vrais intitulés ne sont pas dans le code, seuls quelques titres qui ne nomment rien d'interne sont vérifiés.

Relevé le 10/12/2026 depuis des photos du fichier Excel de l'équipe et de son export CSV, montrés par le responsable du
kit. **Seule la structure est reprise ici** : aucune valeur, aucun nom d'entité, de personne, de service ni d'adresse.
Les colonnes qui portent le nom d'un outil interne de la banque sont rendues génériques (« outil A ») ; leurs vrais
intitulés restent sur le poste, hors du dépôt, dans la correspondance des colonnes de l'implémentation.

## Le fichier

- Un classeur Excel, une feuille « Contracts Inventory ». L'export CSV est en `;`, avec la virgule décimale à la française.
- **Deux lignes d'en-tête** : une ligne de groupes (cellules fusionnées), puis une ligne de colonnes. Les données
  commencent à la troisième ligne.
- **Une ligne par version de contrat** et non par contrat : un même couple bénéficiaire / prestataire a une ligne par
  version (V01, V02, V03...), chacune avec son statut. Une version remplacée est marquée retirée ou annulée.
- Environ **365 colonnes** :
  - 75 colonnes de description ;
  - 145 paires de colonnes « service, criticité ».
- Certaines colonnes sont calculées par formule (statut du contrat, nombres de jours). Une date vide calculée s'affiche parfois `00/01/1900`, et quelques colonnes de date portent du texte (« pas commencé », « à envoyer »).
- Plusieurs intitulés reviennent à l'identique dans le même fichier : « Last Review Date », « Expire Date »,
  « Comment »... (voir les revues annuelles). Le chargement doit donc lire une colonne par sa **position dans son groupe**, et non par son seul intitulé.

## Les colonnes, groupe par groupe

### 1. Contract Management (colonnes A à AH)

| Col. | Colonne | Type | Remarque |
|---|---|---|---|
| A | Cluster | liste | la même valeur pour tout le fichier (le périmètre de l'activité) |
| B | Region | liste | AMER, EMEA... |
| C | Requirement | liste | type de demande : nouveau contrat, re-papering / mise à jour ; souvent N/A |
| D | Entity Status | liste | par exemple « entité avec un contrat signé » ; souvent N/A |
| E | Status | liste | par exemple actif, brouillon en validation par le bénéficiaire ; souvent N/A |
| F | Next Action | texte | par exemple « à relancer » |
| G | Next Action Date | texte | parfois un mois écrit en toutes lettres, pas une date |
| H à P | 1re revue annuelle | 9 colonnes | voir ci-dessous |
| Q à Y | 2e revue annuelle | 9 colonnes | mêmes intitulés |
| Z à AH | 3e revue annuelle | 9 colonnes | mêmes intitulés |

Une revue annuelle compte neuf colonnes, répétées trois fois avec les mêmes intitulés (seule la première change :
« 1st / 2nd / 3rd Annual Review done ») :

1. revue faite ;
2. date de la dernière revue ;
3. date d'expiration ;
4. modèle de contrat à jour ;
5. informations du prestataire et du bénéficiaire à jour ;
6. tous les services fournis sont inclus (oui / non) ;
7. contrainte légale, fiscale ou réglementaire ;
8. conclusion ;
9. commentaire.

Dans l'outil, c'est une table des revues d'un contrat, sans limite à trois.

### 2. Beneficiary Information (AI à AL) et Provider Information (AM à AP)

Quatre colonnes de chaque côté, dans le même ordre :

- métier (Business) ;
- pays ;
- nom de l'entité juridique ;
- **code Regent** de l'entité (l'identifiant numérique que l'équipe utilise à la place de l'entité juridique, obligatoire selon l'atelier du 10/12/2026).

Ces colonnes viennent du référentiel des entités : dans l'outil, une entité se choisit, elle ne se tape pas.

### 3. Factory Management (AQ à AZ)

| Colonne | Type | Remarque |
|---|---|---|
| Request Date | date | |
| identifiant de la demande dans l'outil de demandes (outil A) | texte | |
| Draft Delivered on | date | |
| Days to create the draft | nombre | calculé |
| Draft sent to the beneficiary on | date | |
| Days to send the draft to the beneficiary since the draft was created | nombre | calculé |
| Draft signed by beneficiary on | date | |
| Contract fully signed on | date | |
| Days to fully sign a contract since it is requested | nombre | calculé |
| Sprint N° | nombre | |

Les trois colonnes de jours se recalculent dans l'outil à partir des dates ; elles ne se chargent pas.

### 4. Références et contrat (BA à BI)

| Col. | Colonne | Type | Remarque |
|---|---|---|---|
| BA | référence dans l'outil contractuel B | texte | |
| BB | référence dans l'outil contractuel C | texte | |
| BC | CONTRACT REFERENCE | texte | la **référence SC** : un préfixe (`SC_` pour les conditions particulières, `SLA_` pour les anciens contrats), le périmètre, le code Regent du prestataire, celui du bénéficiaire, puis la version `V01`, `V02`... Quelques anciennes références suivent un autre modèle |
| BD | lien vers l'espace documentaire | adresse | le contrat signé ; parfois un texte à la place d'un lien |
| BE | Contract Status | liste, calculée | voir la règle ci-dessous ; valeurs vues : Active, Sent to Client, To be Sent, Cancelled, Retired |
| BF | Contract Services | texte | la liste des services du contrat, en un seul texte (« code - nom » séparés par des virgules ; les anciens contrats ont des noms sans code) |
| BG | Criticality of services (Support column) | texte | colonne d'aide : chaque service suivi de `_Critical` ou `_Not Critical` |
| BH | Document Type | liste | contrat, conditions particulières, contrat d'un outil contractuel... |
| BI | Contract Version | texte | `V2`, `V2.1`, `SC 03/2022`, `SC V3 jj/mm/aaaa`... |

Règle du statut (formule de la colonne BE) :

- **Active** quand la date de signature par le prestataire (BM) est remplie ;
- **Sent to Client** quand la date d'envoi (BJ) est remplie mais pas la signature du prestataire ;
- **To be Sent** sinon.

Cancelled et Retired sont écrits à la main par-dessus la formule.
Les colonnes BF et BG répètent ce que disent les paires de colonnes de services. Dans l'outil, elles se déduisent des lignes de service et ne se chargent pas ; le chargement peut seulement vérifier qu'elles concordent.

### 5. Dates and Appendixes Information (BJ à BW)

| Col. | Colonne | Type |
|---|---|---|
| BJ | Contract Sent Date | date |
| BK | Contract Final Draft Validated | date |
| BL | Signed by Beneficiary Date | date |
| BM | Signed by Provider Date | date |
| BN à BR | Contract Sent Date 1st Chase ... 5th Chase | 5 dates (relances) |
| BS | Last Updated | date (parfois du texte) |
| BT | Services Commencement Date | date |
| BU | Schedule A - Personal Data | oui / non |
| BV | Schedule B - Cross Border Transfer | oui / non |
| BW | Schedule D - Subcontracting Consent | oui / non |

Les cinq relances deviennent dans l'outil une liste de relances datées, sans limite à cinq.

### 6. Services (BX jusqu'à la fin)

145 paires de colonnes : « Service #01 », « Service #01 Criticality », ..., « Service #145 », « Service #145 Criticality ».

- **Service #nn** : le service, écrit « code - nom » (code `SC` suivi de trois chiffres) ; les anciens contrats ont un
  nom sans code.
- **Service #nn Criticality** : Critical ou Not Critical (mis en couleur dans le fichier).
- Une paire vide termine la liste du contrat.

Chaque paire remplie devient une **ligne de service** du contrat (service, criticité), datée à partir de la date de
début des services (BT) faute d'autre date. Le fichier ne garde que l'état du jour : l'historique des lignes commence au
chargement.

## Ce que le chargement doit dire

- Une ligne sans référence SC ni code Regent : refusée, avec sa raison.
- Un service dont le code n'est pas au catalogue (ou un ancien nom sans code) : gardé tel quel et signalé, pour être
  rattaché à la main.
- Une date impossible (`00/01/1900`), ou du texte dans une colonne de date : la date est laissée vide et la ligne est signalée.
- BF ou BG ne disent pas la même chose que les paires de services : signalé, les paires font foi.
- Un statut écrit à la main différent de celui que donne la règle : gardé et signalé.

## Questions ouvertes

TO CONFIRM

- Les colonnes Requirement, Entity Status et Status, souvent à N/A, sont-elles encore tenues ? Que signifient-elles par rapport à Contract Status ?
- Les revues annuelles des trois blocs : restent-elles à reprendre maintenant que les revues contractuelles ne sont plus faites (atelier du 10/12/2026) ?
- Le Sprint N° : à quoi sert-il encore ?
- Les références des deux outils contractuels : à reprendre seulement comme références, ou faut-il des liens vers ces outils ?

## Hypothèses retenues pour l'implémentation

Prises par le responsable du kit le 10/12/2026 pour avancer sans attendre l'équipe. Chacune reste TO CONFIRM à la
prochaine revue ; changer d'avis ne demande qu'un nouveau chargement.

- **Clé** : un contrat = la référence SC sans son suffixe de version ; une ligne du fichier = une version de ce
  contrat. Une ligne sans référence est refusée.
- **Statut** : la règle (Active / Sent to Client / To be Sent) est recalculée par l'outil et fait foi ; Cancelled et
  Retired écrits à la main sont gardés. Requirement, Entity Status et Status sont chargés comme informations du
  contrat, sans effet sur son statut.
- **Revues annuelles** : les trois blocs sont chargés dans la table des revues du contrat, pour l'historique ; l'outil
  n'en demande pas de nouvelles (pas de rappel).
- **Sprint N°** : chargé avec la demande, non montré dans les listes par défaut.
- **Références des outils contractuels** : gardées comme texte, sans lien.
