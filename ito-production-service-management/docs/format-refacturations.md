# Format du fichier des refacturations reçues (hypothèse, lot 6)

L'atelier du 10/12/2026 n'a pas montré ce fichier : il dit seulement que les refacturations de logiciel et de matériel
sont calculées par la finance et ajoutées telles quelles à la facture, jamais modifiées. Le format ci-dessous est une
**hypothèse** du prototype, à vérifier avec le responsable des refacturations ; l'outil lit le fichier par la position
de ses colonnes, comme les autres fichiers du métier.

Une feuille (son nom est libre), une ligne de titres où se trouvent Year en A, Category en B et Recipient Regent code
en C, puis une ligne par refacturation.

| Colonne | Titre | Contenu | Contrôle |
|---|---|---|---|
| A | Year | année de l'exercice | refusée si ce n'est pas une année |
| B | Category | Budget, Forecast ou Estimate | refusée sinon |
| C | Recipient Regent code | code Regent de l'entité facturée | refusée si vide ; signalée si absente de la légende du fichier budget |
| D | Recipient | nom de l'entité facturée | |
| E | Beneficiary Regent code | code Regent du bénéficiaire (celui de C s'il est vide) | signalée si absente de la légende |
| F | Country | pays | |
| G | Nature | Software, Hardware... | |
| H | Reference | référence de la refacturation chez la finance | |
| I | Label | libellé | |
| J | Amount (EUR) | montant | refusée si ce n'est pas un nombre |

Comme pour les autres fichiers : une ligne refusée refuse tout le fichier, une ligne signalée est gardée, chaque
chargement est gardé avec son historique et se défait.

Questions pour le responsable des refacturations :

- le fichier a-t-il une ligne par refacturation et par entité facturée, ou un autre découpage (par mois, par contrat) ?
- les refacturations portent-elles une catégorie (Budget, Forecast, Estimate), ou seulement une année ?
- faut-il les rattacher à un service du catalogue ou à un contrat ?
