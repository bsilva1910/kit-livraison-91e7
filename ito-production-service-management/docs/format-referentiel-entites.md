# Format du référentiel des entités (hypothèse, lot 10)

L'atelier du 10/12/2026 a demandé que les entités soient choisies dans le référentiel officiel de la banque (code Regent
et nom de l'entité juridique tel qu'il y est écrit), jamais saisies en texte libre (EX-119). En attendant d'atteindre ce
référentiel par Data Platform, il se charge comme un fichier du métier, cinquième fichier de l'écran Business files.
Le format ci-dessous est une **hypothèse** du prototype, à vérifier avec l'équipe ; l'outil lit le fichier par la
position de ses colonnes, comme les autres fichiers du métier.

Une feuille (son nom est libre), une ligne de titres où se trouvent Regent code en A et Legal entity name en B, puis une
ligne par entité.

| Colonne | Titre | Contenu | Contrôle |
|---|---|---|---|
| A | Regent code | code Regent de l'entité | refusée si vide ou déjà vu plus haut |
| B | Legal entity name | nom de l'entité juridique, tel qu'au référentiel officiel | refusée si vide |
| C | Country | pays | |
| D | Business line | métier | |
| E | Status | Active ou Closed | signalée sinon, lue comme Active |

Ce que le référentiel change une fois chargé :

- il est la seule source des codes Regent et des noms : les grilles Contracts et Budget, la facture et les périmètres
  des rôles donnent le nom qu'il porte ; avant lui, la légende du fichier budget en tient lieu ;
- une entité close reste connue (les lignes et les contrats la nomment encore) mais n'est plus proposée au choix ;
- les fichiers chargés ensuite (budget, registre, refacturations) et les contrôles signalent un code absent du
  référentiel.

Questions pour l'équipe :

- le référentiel officiel donne-t-il d'autres colonnes utiles (entité mère, code pays ISO, date de clôture) ?
- un code Regent peut-il changer de nom dans le temps, et faut-il garder l'ancien nom sur les exercices passés ?
