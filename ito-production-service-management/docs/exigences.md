# Exigences de ITO Production Service Management

Ce que l'implémentation doit savoir faire : le prototype ITO Production Service Management Proto repris avec ce que
l'équipe métier a demandé en atelier le 10/12/2026 (les contrats et le budget d'abord, avec les vraies données et leur
historique), sur le socle de HC Monitoring. Une exigence par action d'un utilisateur, « En tant que ..., je veux ...,
pour ... », rangée par persona puis par fonction. La liste mesure l'avancement de l'implémentation : IA Project Hub
affiche combien d'exigences sont faites sur le total.

Prototype relu : ito-production-service-management-proto@d49b423 le 10/12/2026

Le lot 1 (socle, 10/12/2026) reprend de HC Monitoring la connexion, les personnes, l'audit, le journal technique, Data
Platform et la copie des données (EX-001 à EX-056). Les exigences du métier (EX-057 et suivantes) viennent de l'atelier
du 10/12/2026 et de la spécification v0.2 du prototype ; elles attendent les formats des fichiers du métier.

## Comment la liste bouge

- **Ajouter à la main** : une exigence que le prototype ne montre pas. Elle prend le numéro suivant, se range sous son
  persona et sa fonction, et sa colonne Origine porte `ajoutée le JJ/MM/AAAA par <qui>`.
- **Ajouter depuis le prototype** : une action du prototype prend le numéro suivant, avec l'Origine
  `prototype` ; une mise à jour du prototype, `prototype, mise à jour du JJ/MM/AAAA`, puis la ligne « Prototype relu »
  avance.
- **Annuler** : l'exigence reste dans la liste, barrée, et sort du total ; la colonne Suivi porte
  `annulée le JJ/MM/AAAA par <qui> : <raison>`. Un numéro n'est jamais réutilisé ni retiré.

## Comment elle se coche

1. **automatiquement**, dès qu'un test de l'implémentation déclare la prouver (`@pytest.mark.exigence("EX-012")`).
   Une livraison ne part que si tous les tests passent : une exigence couverte l'est par un test qui passe ;
2. **à la main**, quand une personne l'a essayée sur le poste et la valide : la colonne Suivi porte alors
   `validée le JJ/MM/AAAA par <qui>`. Une exigence validée qui perd son test ressort en régression.

## Tous les utilisateurs

### Accès

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-001 | utilisateur de la banque | entrer par le SSO de la banque (OpenID Connect, librairie sso_cib du CTO Office) sans rien taper, et revenir sur la page que j'avais demandée | ne pas avoir de mot de passe de plus ni perdre ma page | toutes | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-002 | personne qui ouvre l'application sur un poste (AUTH_MODE=choose) | entrer directement, sans page de connexion ni de déconnexion, sous la première personne BPE, puis choisir sous quelle personne travailler dans la liste View as du menu du compte | montrer ce que voit chaque rôle sans mot de passe | menu du compte | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-003 | personne qui essaie l'application | que View as n'existe qu'en AUTH_MODE=choose, jamais avec le SSO quel que soit l'environnement, sauf pour l'administrateur technique que le SSO a reconnu, qui peut toujours revenir à lui-même | voir avec le SSO exactement ce que la production me montrera | menu du compte | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-004 | personne de la banque à qui ITO Production Service Management ne donne pas d'accès | arriver par le SSO sur une page No access to ITO Production Service Management qui dit ce que le SSO a donné (UID, prénom, nom, email) et me propose Contact the team, le mail déjà rempli de ces informations et du nom d'utilisateur SSO, aussi quand on m'a retiré l'accès depuis ; une ancienne session que le SSO n'a pas donnée me renvoie vers le SSO | savoir à qui demander l'accès | No access to ITO Production Service Management | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-005 | personne déclarée avant que son UID soit connu | être reconnue à ma connexion par le SSO d'abord par mon UID de la banque, puis par l'identifiant du SSO, mon email ou les mots de mon nom (une seule personne devant correspondre), et prendre alors l'UID comme identifiant, l'email du SSO étant écrit s'il manquait, chaque changement journalisé | entrer sans que l'on corrige mon identifiant à la main | connexion, People, Audit | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-006 | utilisateur de la banque | qu'un retour du SSO qui échoue relance tout seul la connexion, une fois, la page qui dit pourquoi ne venant qu'au second échec de suite | entrer sans avoir à taper /sso/login | connexion | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-007 | utilisateur de la banque | lire dans le menu du compte ce que le SSO a donné : nom d'utilisateur, UID, prénom et nom, email | vérifier sous quelle identité je suis entré | menu du compte | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-008 | utilisateur | voir le bandeau Fictive data tant que la base ne tient que les données fictives, hors production ; il disparaît dès qu'une vraie personne est déclarée | ne jamais prendre une donnée de démonstration pour une vraie | en-tête | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-009 | utilisateur | arriver sur l'écran de mon rôle et ne voir dans le menu que les écrans de mes rôles (BPE : Contracts, Budget, Settings ; Service Owner, Beneficiary, CTO Office : Contracts, Budget ; administrateur technique : Data loading, People, Audit, Logs), une adresse tapée à la main hors de mes droits étant refusée | commencer par ce qui me concerne | menu | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-010 | utilisateur | voir le logo de la banque en tête de chaque écran, la date des données et la version livrée en bas, et écrire à l'équipe par Contact the team | reconnaître l'outil, savoir ce qui est installé, joindre l'équipe | en-tête, pied de page | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-011 | utilisateur | voir une roue et « Loading... » au milieu de l'écran dès qu'une page tarde à venir, jusqu'à ce qu'elle soit lue, sans roue pour un fichier téléchargé | savoir que l'application travaille plutôt que cliquer de nouveau | Tous | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-012 | utilisateur | du 4 au 24 décembre, taper neige ou snow sur n'importe quel écran (une fenêtre ouverte ou le plein écran compris), quel que soit mon thème, et voir tomber la neige dix secondes, sans rien déclencher dans un champ où j'écris ni sur un poste réglé pour réduire les animations | profiter de la porte 4 du calendrier de l'avent de l'IA Factory | toutes | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-013 | utilisateur | à partir des jours fixés par IA Project Hub (14, 16 et 17 décembre 2026), retrouver sur chaque écran de ITO Production Service Management ce que le hub garde pour moi, connecté : signaler un problème ou poser une question au PO, mon thème choisi une fois, les nouveautés de la version lues une seule fois, ma tête dans le badge ; hub absent ou sans jeton de monitoring : rien ne s'affiche ; le nombre de personnes par jour se compte, jamais qui | demander de l'aide et retrouver mes choix sans quitter l'application | toutes | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |

## BPE et administrateur technique

### Personnes

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-014 | BPE ou administrateur technique | la liste des personnes sur l'écran commun du kit (bnp_ui/droits.html) : une ligne par personne et rôle, son UID, l'état Active ou Ended, qui l'a donné, que je cherche, filtre par rôle ou état et trie ; Tech Admin dit sous la liste, venu de TECH_ADMINS | savoir qui a accès à quoi | People | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-015 | BPE ou administrateur technique | donner un rôle à une personne (BPE, Service Owner, Beneficiary, CTO Office), ouvrir une personne par un formulaire (jamais d'UID dans l'adresse), un refus revenant avec sa raison ; Tech Admin n'est jamais proposé | donner à chacun les bons droits avec les mêmes règles que IA Project Hub | People | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-016 | BPE ou administrateur technique | retirer un rôle : la ligne est terminée et gardée, une personne sans plus aucun rôle ne peut plus entrer et sort de la liste View as | couper l'accès d'un départ | People | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-017 | BPE ou administrateur technique | que l'UID d'un administrateur technique nommé dans TECH_ADMINS ne change que dans les réglages ; l'UID d'une personne déclarée avant le SSO est remplacé à sa connexion (EX-005), tout ce qu'elle tient la suivant, le changement journalisé (le changement d'UID à la main de People est retiré le 10/12/2026 avec l'écran commun) | remplacer un identifiant provisoire par celui du SSO | connexion, People | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-018 | administrateur technique ou PO du projet dans IA Project Hub | lire depuis le hub les rôles de ITO Production Service Management (BPE, rôle admin ; Service Owner, Beneficiary, CTO Office), qui les tient, puis en donner et en retirer par des écritures signées pour l'environnement de l'application (un PO ne touche pas au BPE, un tech admin du hub doit être dans TECH_ADMINS, Tech Admin jamais donné ; aucun rôle n'a encore de périmètre) | gérer les droits de toutes les applications depuis un seul écran | /health/droits (IA Project Hub) | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-019 | administrateur technique, PO du hub, BPE | qu'un rôle déjà tenu, redonné, ne fasse pas de seconde ligne, et qu'un périmètre donné à un rôle qui n'en a pas soit refusé avec sa raison | ne jamais doubler un accès ni en donner un plus large que prévu | People, IA Project Hub | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-020 | administrateur technique, PO du hub, BPE | qu'un rôle retiré soit terminé et non effacé, l'historique gardant qui l'a donné ou retiré, et que redonné il rouvre la même ligne | savoir qui avait accès à quoi et quand | People, IA Project Hub | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-021 | BPE | que personne ne soit à la fois BPE et administrateur technique (un UID de TECH_ADMINS qui tient aussi BPE s'ouvre en administrateur technique seulement, ito-production-service-management check le signale) | séparer celui qui décide de celui qui fait tourner l'installation | People | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-022 | BPE ou administrateur technique | voir chaque nom écrit de la même façon sur tous les écrans, quelle que soit la saisie : le prénom avec sa première lettre en majuscule, le nom tout en majuscules | lire des noms homogènes | People | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |

### Journal d'audit

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-023 | BPE ou administrateur technique | lire l'audit en phrases (qui a fait quoi, sur qui ou quoi, avant, après, pourquoi), filtré par thème, personne ou mot, les arrivées et les passages View as n'apparaissant que si je les demande | répondre à une question sans traduire le journal | Audit | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-024 | BPE ou administrateur technique | voir que le journal est intact, ou à quelle ligne il a été modifié, supprimé ou complété après coup (vérifié chaque heure, ou tout de suite par Check now) | prouver à un auditeur que personne n'a retouché le journal | Audit | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-025 | BPE ou administrateur technique | trouver au journal chaque arrivée dans l'application et chaque passage à une autre personne par View as, avec, sous le SSO, qui s'était connu | savoir qui a regardé quoi sous quel nom | Audit | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |

## Administrateur technique

### Installation

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-026 | administrateur technique | être déclaré à chaque démarrage depuis TECH_ADMINS (identifiants du SSO), mon rôle rendu s'il m'a été retiré, de sorte qu'une base vide s'ouvre à moi | ne jamais rester à la porte d'une installation neuve | People | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-027 | administrateur technique | être administrateur technique par le seul réglage `TECH_ADMINS` (mes UID de la banque), avec le SSO comme avec View as, sans rien en base, ni personne ni rôle ; People ne donne jamais ce rôle, et un rôle resté en base est ignoré puis retiré | ouvrir l'application sur une base vide ou neuve, et qu'un écran ne puisse ni donner ni retirer ce droit | People, connexion, ligne de commande | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-028 | administrateur technique | lire le journal technique (un fichier de la rotation, ses dernières lignes, les plus récentes d'abord), filtré par niveau et par fonctionnalité (SSO, Web, People, Backups...), la trace d'une erreur repliée sous son message, et le télécharger, le téléchargement journalisé | comprendre un incident sans accès au serveur | Logs | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-029 | administrateur technique | filtrer le journal technique par niveau (erreurs, avertissements, informations, avec leur nombre) et y chercher un nom, un UID ou une référence, la trace repliée sous sa ligne ; une personne venue sans droits y est notée en information, avec son nom et son UID | vérifier d'un coup d'œil les erreurs et retrouver une personne qui n'arrive pas à se connecter | Logs | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-030 | administrateur technique | exporter toutes les données de l'installation, puis essayer une copie (rien n'est écrit) et la charger à la place de tout, jamais en production, une copie de la base étant prise avant et les administrateurs techniques de TECH_ADMINS gardant leur accès | charger le poste ou le serveur de développement depuis la production | Data loading, Data copy | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-031 | administrateur technique | une copie de la base chaque jour, avant une migration, une restauration ou une copie chargée, gardée trente jours (dix au moins), et la remettre par ito-production-service-management restore | ne jamais perdre la base | ligne de commande | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-032 | administrateur technique | un diagnostic par ito-production-service-management check : environnement, connexion et adresse du SSO, base, personnes, Data Platform, sauvegardes, variables du .env | savoir ce qui manque sans ouvrir le code | ligne de commande | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-033 | administrateur technique | que ito-production-service-management check dise si le SSO de la banque répond et quelle adresse il lit, sans jamais afficher son secret, et donne l'adresse de retour à faire enregistrer | brancher le SSO sans aller-retour avec son équipe | ligne de commande | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-034 | administrateur technique | repartir d'une base neuve par ito-production-service-management reset --yes, hors production seulement, les copies de sauvegarde restant (sur PostgreSQL, toutes les tables vidées après une copie, mise à jour du 25/11/2026) | remettre d'aplomb un poste ou le serveur de développement | ligne de commande | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-035 | administrateur technique | que les fichiers essayés et jamais chargés soient effacés au bout d'un jour | ne pas laisser de données traîner sur le serveur | Data loading | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-036 | administrateur technique | créer la base puis la remplir des personnes fictives (ito-production-service-management seed-demo), sans jamais vider une base où une vraie personne est déclarée, et jamais en production | montrer l'application sans aucune donnée réelle | ligne de commande | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-037 | administrateur technique | déclarer une première personne et son rôle en ligne de commande (ito-production-service-management first-admin) | ouvrir une base où personne n'est encore déclaré | ligne de commande | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-038 | administrateur technique | produire une clé secrète propre à l'installation (ito-production-service-management new-secret) | signer les sessions sans valeur par défaut | ligne de commande | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-039 | administrateur technique | régler l'application par un fichier .env dont chaque valeur peut être remplacée par une variable du serveur, et y fixer la date du jour hors production | installer sans toucher au code et montrer une démonstration toujours au même moment | .env | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-040 | administrateur technique | que la production refuse tout réglage qui laisserait entrer n'importe qui (View as, clé secrète absente) | ne jamais ouvrir la production par erreur | démarrage | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-041 | administrateur technique | que les erreurs inattendues soient écrites au journal technique, sans aucun mot de passe, la page disant seulement la référence à me donner | retrouver une erreur sans montrer de secret | toutes | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-042 | administrateur technique | que l'application dise à /health/info, sans jeton ni compte, qu'elle est en marche, sa version, son ENVIRONMENT, si l'on y entre par le SSO et les versions de ses librairies, et donne ses détails (les contrôles de ito-production-service-management check) à /health/details à qui présente le jeton de monitoring du serveur, ou à moi connecté, sans jamais renvoyer vers le SSO | savoir d'un appel quelle application tourne, dans quelle version et comment, depuis un outil comme la vue d'ensemble d'IA Project Hub | API de santé | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-043 | administrateur technique | que la sortie du démarrage et la fin du journal technique se lisent à /health/logs avec le jeton de monitoring, et qu'une application qui ne démarre pas garde son conteneur debout pour les donner (page de secours, /health en 503) | savoir depuis IA Project Hub pourquoi l'application ne démarre pas, sans console sur le serveur | /health/logs | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-044 | administrateur technique | que ITO Production Service Management dise, à POST /health/acces et au seul jeton de monitoring, si une personne (UID de la banque, sinon identifiant du SSO, donnés dans le corps) y a un rôle et lesquels, sans rien écrire ni rien dire d'autre d'elle, et que la route n'existe pas sans jeton réglé | que le CTO Office Portal d'IA Project Hub dise à chacun s'il a accès à ITO Production Service Management | /health/acces | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-045 | administrateur technique | que le sondage du mois d'IA Project Hub soit proposé aux personnes connectées à ITO Production Service Management, dans une fenêtre, une fois par jour tant qu'elles n'ont pas répondu (« Répondre plus tard » : le lendemain ; fermée : plus ce mois-ci), et qu'elles y répondent sans quitter l'application ; fermé, déjà répondu, hub absent ou sans jeton de monitoring : rien ne s'affiche | recueillir chaque mois l'avis là où les gens travaillent | toutes | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-046 | administrateur technique | que l'application dise à /tasks/export, au seul appel qui présente le jeton de monitoring du serveur, ce que chaque personne a encore à y faire (rien tant que les contrats et le budget n'ont pas de chose à faire comptée), une tâche par chose à faire avec son nombre, sans chiffre ni nom de personne | que le Portail Manager montre à chaque manager ce qui l'attend dans ITO Production Service Management à côté de ses autres applications, sans rien ressaisir | /tasks/export | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-047 | administrateur technique | qu'une version plus ancienne de l'application démarre sur une base qu'une version plus récente a migrée, sans rien migrer ni supprimer ni copier, en le disant au journal technique et à ito-production-service-management check ; et qu'une migration ne fasse qu'ajouter | revenir à la version précédente sans perdre de données ni arrêter l'application | toutes | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-048 | administrateur technique | une base sans aucune personne fictive, l'administrateur technique TECHADMIN seul (ito-production-service-management seed-demo --empty, la base neuve de lancer-local.ps1), et repartir de cette base vide après une copie, même quand d'autres personnes ont été déclarées (ito-production-service-management reset --yes --empty) | charger les fichiers du métier sur le poste sans personnes fictives à retirer | ligne de commande | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-049 | administrateur technique | vider la base depuis Data copy (les personnes et toutes les données de ITO Production Service Management), après un avertissement qui dit ce qui part, le mot EMPTY tapé puis une confirmation, la base copiée avant, moi seul gardé avec les administrateurs techniques des réglages et le journal d'audit gardé ; en production aussi, le temps de la première livraison, puis retiré une fois la production initialisée | repartir d'une base vide sur le serveur de la banque, où aucun lanceur ne vide la base | Data copy | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-050 | administrateur technique | voir les dates et heures de l'application à l'heure de Paris sur le serveur de la banque, heure d'été comprise, sans rien à régler chez l'intégrateur | ne pas lire une heure de décalage sur ce qui est daté | Toutes les pages | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-051 | responsable du kit | lire dans l'onglet Réseau du navigateur, pour chaque page, le temps du serveur, le temps passé dans la base et le nombre de requêtes envoyées (en-tête `Server-Timing`), comptés pour cette page seule | savoir sur un poste de la banque si une page lente l'est par le serveur, par la base ou par le navigateur, sans outil à installer | toutes les pages | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |

### Data Platform

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-052 | BPE, administrateur technique | qu'un fichier du métier (contrats, services, budget) chargé soit d'abord gardé dans Data Platform, dans la source de son type (psm_contracts, psm_services, psm_budget), puis lu par ITO Production Service Management depuis ce que Data rend | que les données de la banque soient tenues par Data Platform comme toute autre source | Data loading | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-053 | BPE, administrateur technique | qu'un chargement soit refusé, sans rien laisser ni dans Data ni dans ITO Production Service Management, quand Data ne répond pas, quand il ne rend pas le fichier tel qu'il a été envoyé, ou quand le chargement échoue dans ITO Production Service Management ; la raison est dite | ne jamais avoir un fichier à moitié chargé, ni des chiffres de Data différents de ceux des écrans | Data loading | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-054 | BPE, administrateur technique | qu'annuler un fichier chargé le retire aussi de Data, tout de suite, ou à chaque tour de ménage tant que Data ne répond pas | que Data ne garde pas un fichier que ITO Production Service Management a défait | Data loading | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-055 | administrateur technique | voir sur une page Data Platform (Data loading) si Data répond et accepte le jeton de ITO Production Service Management, si les sources des contrats, des services et du budget sont connues avec leurs chargements en place, si leurs objets tiennent toutes leurs lignes, et pour chaque fichier chargé ici s'il est tenu par Data et ses lignes dans l'objet ; relancer tout de suite le retrait d'un fichier défait encore dans Data | savoir sans ligne de commande que le lien avec Data fonctionne et que les données sont mappées et synchronisées | Data loading, Data Platform | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |
| EX-056 | BPE, administrateur technique | qu'aucun fichier ne se charge sans Data Platform, sur un poste de développement aussi : sans `DATA_URL`, le chargement est refusé avec sa raison et rien n'est écrit | que toutes les données chargées soient toujours gardées dans Data | Data loading | ajoutée le 10/12/2026 par le responsable du kit (socle repris de HC Monitoring) |  |

## Métier (atelier du 10/12/2026)

Le chargement des trois fichiers (lot 2) suit les formats `docs/format-*.md` ; les grilles (lot 3) les montrent ; les saisies (lot 4) se posent par-dessus.

### Chargement des fichiers (lot 2)

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-071 | BPE, administrateur technique | essayer un fichier du métier (catalogue des services, registre des contrats, fichier budget) avant de le charger : ce qu'il contient, les lignes refusées et les lignes à regarder, rangées par raison avec leurs numéros de ligne, sans rien écrire | voir ce que le chargement fera avant qu'il le fasse | Business files | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-072 | BPE, administrateur technique | charger le catalogue des services depuis la feuille de l'activité : une fiche par code en tête du Catalogue Name (SCnnn ou SCnnn-X, rattachée à son service), avec ses régions, sa clé de répartition (l'unité du volume du budget), ses KPI et ses longs textes gardés tels quels | rattacher les contrats et le budget au catalogue | Business files | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-073 | BPE, administrateur technique | qu'un fichier où une ligne est refusée ne soit pas chargé du tout, et qu'un fichier chargé garde avec lui les raisons de ses lignes à regarder | ne jamais charger un fichier à moitié, et retrouver plus tard ce qu'il fallait vérifier | Business files | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-074 | BPE, administrateur technique | que chaque chargement soit gardé avec ses lignes, les écrans lisant le dernier non défait, et défaire le dernier chargement d'un type après une copie de la base, retiré aussi de Data Platform | garder tout l'historique et revenir en arrière sans rien perdre | Business files | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-075 | administrateur technique | essayer, charger et défaire un fichier du métier en ligne de commande (`load-file`, `undo-load`), avec la même copie de la base et le même journal qu'à l'écran | charger les fichiers sur le serveur sans navigateur | ligne de commande | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-076 | gestionnaire du budget | que les montants du fichier soient contrôlés (montant initial = volumes x prix unitaire, montant facturé = montant initial x (1 - remise), à l'euro près) et jamais corrigés, que le prix standard d'un service soit le plus fréquent de ses lignes Budget de l'année, une remise ou un autre prix étant marqué dérogation « Taken over from the history », et que les lignes d'effectif soient à part, jamais facturées | reprendre l'historique tel qu'il est et voir où il s'écarte de la règle | Business files, Budget | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-077 | BPE | que le statut d'un contrat repris soit celui de la règle du registre (signé par le prestataire : Active ; envoyé : Sent to Client ; sinon To be Sent), Cancelled et Retired écrits à la main étant gardés et tout autre écart signalé, et que ses services soient datés du début des services, avec ses relances et ses revues annuelles | partir d'un registre cohérent sans perdre ce que le fichier disait | Business files, Contracts | ajoutée le 10/12/2026 par le responsable du kit | |

### Grilles Contracts et Budget (lot 3)

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-078 | lecteur des contrats | voir les contrats du registre en place, la dernière version de chacun (avec son nombre de versions, son lien vers le document, ses services et ses services critiques), groupés en cascade par statut, région, entité bénéficiaire ou prestataire, métier, pays, type de document ou année de signature, et filtrés par statut et région | lire le registre comme l'équipe le lit, sans tableau croisé | Contracts | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-079 | lecteur des contrats | voir les services souscrits par les contrats, un par ligne, avec leur criticité, leur date de début et leur domaine du catalogue, groupés par service, domaine, bénéficiaire ou criticité | savoir quelle entité a souscrit quel service | Contracts | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-080 | gestionnaire du budget | voir les lignes à facturer d'un exercice (année et catégorie : Budget, Forecast, Estimate, les lignes d'effectif à part), groupées comme les tableaux croisés du fichier (Communication, Confirmation by service, dérogations...), avec volume, montant initial, remise et montant facturé de chaque groupe, un volume n'étant additionné que dans une même unité | confirmer les volumes avec les services et communiquer le budget aux entités | Budget | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-081 | gestionnaire du budget | comparer deux exercices côte à côte (Budget et Forecast d'une année, ou deux années), groupe par groupe, avec l'écart en euros et en pourcentage | expliquer ce qui change d'un exercice à l'autre | Budget | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-082 | lecteur des contrats ou du budget | choisir une vue en un clic, puis ajouter, retirer et réordonner (en les tirant) les niveaux de regroupement, déplier et replier chaque groupe, l'état replié restant dans l'onglet | regrouper les lignes comme ma question le demande | Contracts, Budget | ajoutée le 10/12/2026 par le responsable du kit | |

### Saisies (lot 4)

Décision du responsable du kit (10/12/2026) : ce qui est saisi dans l'outil reste à part des chargements, par-dessus
chacun d'eux, nommé par sa clé métier ; quand le fichier chargé dit autre chose que celui sur lequel la saisie a été
faite, elle est signalée. Les exigences du prototype EX-058 à EX-060, EX-065, EX-066 et EX-070 s'y appliquent.

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-083 | gestionnaire du budget | corriger le volume et le prix unitaire d'une ligne en disant qui l'a demandé, l'action faite et, si je veux, le lien du mail, la correction restant par-dessus chaque nouveau chargement du fichier, signalée quand le fichier dit désormais autre chose, que je garde ou dont je reviens au fichier, tout restant dans l'historique de la ligne | tenir le budget dans l'outil pendant que le fichier continue d'être chargé | Budget | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-084 | gestionnaire du budget | déclarer un Budget ou un Forecast à l'outil financier de la banque, à une date, après confirmation, puis corriger une de ses lignes dans l'Estimate de l'année (la ligne y étant ajoutée si l'Estimate ne la porte pas) | ne jamais changer un chiffre déclaré et garder la correction | Budget | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-085 | gestionnaire du budget | poser sur une ligne une dérogation à prix fixe ou à un autre prix unitaire, avec sa raison et qui l'a validée, proposer le retour au prix standard, et accepter ou refuser ce retour, chaque étape étant gardée | justifier chaque dérogation et pouvoir les réduire | Budget | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-086 | BPE | créer un contrat en brouillon avec sa seule référence SC, les entités bénéficiaire et prestataire choisies dans la légende des codes Regent, sans pouvoir recréer un contrat du registre chargé | commencer un contrat sans attendre d'avoir toutes ses informations | Contracts | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-087 | BPE | compléter un contrat de l'outil, chaque champ changé gardant sa valeur d'avant, qui l'a demandé et l'action faite, et le valider une fois remplis la référence SC, le type de demande et les codes Regent du bénéficiaire et du prestataire | savoir où en est chaque contrat et pourquoi il a changé | Contracts | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-088 | BPE | ajouter à un contrat de l'outil un service du catalogue à partir d'un jour, le terminer à un autre, et lire le contrat tel qu'il était un jour donné | savoir ce qui était souscrit à chaque moment | Contracts | ajoutée le 10/12/2026 par le responsable du kit | |

### Cycle du budget (lot 5)

Décision du responsable du kit (10/12/2026) : les exigences EX-109 à EX-111 de l'atelier, sur les saisies du lot 4.

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-089 | gestionnaire du budget | appliquer une formule à toutes les lignes d'un groupe de la grille (un service, un bénéficiaire, un domaine...) : volume multiplié ou fixé, prix unitaire multiplié ou remisé, en voyant avant les lignes changées et le montant du groupe avant et après, puis en disant qui l'a demandé et l'action faite, chaque ligne gardant sa correction (par-dessus les chargements, dans son historique) ; sur un exercice déclaré, la formule va dans l'Estimate | suivre aussi vite qu'en Excel les nombreux changements de volumes et de prix | Budget | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-090 | gestionnaire du budget | préparer d'un bouton le Budget de l'année suivante depuis l'Estimate de l'année, avec une inflation des prix unitaires et une croissance des volumes par domaine facultatives, les dérogations étant reprises, puis, quand le fichier de ce Budget est chargé, voir signalées les seules lignes où il dit autre chose | ne plus copier le fichier ligne à ligne et confirmer ensuite les volumes | Budget | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-091 | gestionnaire du budget | photographier l'Estimate tel qu'il est aujourd'hui, avec un nom, puis le relire et le comparer à tout autre exercice, sans pouvoir le changer | garder pour l'audit ce qui était prévu à cette date | Budget | ajoutée le 10/12/2026 par le responsable du kit | |

### Refacturations et facture (lot 6)

Décision du responsable du kit (10/12/2026) : les exigences EX-113 et EX-114 de l'atelier. Le format du fichier des
refacturations est une hypothèse (`docs/format-refacturations.md`), à vérifier avec le responsable des refacturations.

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-092 | gestionnaire du budget | charger le fichier des refacturations de logiciel et de matériel reçues de la finance comme les autres fichiers du métier (essai, puis toutes les lignes ou aucune), sans pouvoir les modifier ensuite | les ajouter à la facture sans risque de les changer | Business files | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-093 | utilisateur | lire la facture d'une entité facturée pour un exercice : le budget de ses services (par pays quand la facturation est centralisée), puis ses refacturations reçues et le total, et la télécharger en Excel | produire la facture sans assembler plusieurs fichiers | Budget, Invoice | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-094 | BPE ou CTO Office | lire, pour chaque entité facturée d'un exercice, le montant initial de ses services, leur remise, le montant facturé, les refacturations et le total, et le télécharger en Excel | donner au responsable finance le rapport de tous les coûts | Budget, Costs | ajoutée le 10/12/2026 par le responsable du kit | |

### Contrôles, tableau croisé et rapports (lot 7)

Décision du responsable du kit (10/12/2026) : les exigences EX-115 à EX-117 de l'atelier. La liste des contrôles est
à compléter avec l'équipe : un cas manqué ajoute une règle dans `services/checks.py`.

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-095 | utilisateur | croiser les lignes d'un exercice en choisissant les lignes, les colonnes et la mesure parmi les niveaux de la grille, le télécharger en Excel et le garder sous un nom, pour moi seul | répondre à une question sur le budget sans retravailler le fichier | Budget, Pivot | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-096 | utilisateur | lire les rapports types, les mêmes pour tous (par entité et service, par service et pays, par domaine, volumes, d'une année sur l'autre), et les télécharger en Excel | les reprendre tels quels dans une présentation | Budget, Reports | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-097 | BPE | lire les alertes des contrôles automatiques d'un exercice (montant très au-dessus de l'année précédente, ligne sans volume, prix hors standard sans dérogation validée, entité absente de la légende, ligne en double) et marquer chacune vue avec une note | ne plus relire le fichier à la main avant de l'envoyer | Budget, Checks | ajoutée le 10/12/2026 par le responsable du kit | |

### Périmètre des rôles et documents (lot 8)

Décision du responsable du kit (10/12/2026) : les exigences EX-122 à EX-124 de l'atelier. Le périmètre se donne sur
People ; sans périmètre, un bénéficiaire ou un Service Owner ne lit rien.

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-098 | BPE | donner à un bénéficiaire ses codes Regent (pris dans la légende du fichier budget) et à un Service Owner ses services (pris dans le catalogue), pour que chacun ne lise que les contrats, les lignes de budget et les factures de son périmètre, et qu'un bénéficiaire ne lise jamais le montant initial, la remise ou le coût unitaire | ouvrir l'outil aux bénéficiaires sans leur montrer ce qui ne les regarde pas | People, Contracts, Budget | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-099 | BPE | ajouter à un contrat ses revues de service (date, lien du support, lien du compte rendu), lues par le bénéficiaire du contrat | donner au bénéficiaire les preuves de ses revues sans les envoyer par courriel | Documents | ajoutée le 10/12/2026 par le responsable du kit | |
| EX-100 | BPE | publier les liens des documents communs à tous les bénéficiaires (tests de PCA et de reprise, due diligences, contrôles permanents) | que chaque bénéficiaire trouve ses preuves sans les demander | Documents | ajoutée le 10/12/2026 par le responsable du kit | |

### Catalogue tenu dans l'outil (lot 9)

Décision du responsable du kit (11/12/2026) : les exigences EX-120 (export) et la tenue du catalogue de la section 7 du
compte rendu de l'atelier. Hypothèses : l'export pour le portail reprend les colonnes du fichier des services ; les
textes longs (contenu, engagements, support) restent ceux du fichier.

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-101 | BPE | ajouter un service au catalogue, en changer un champ ou le retirer dans l'outil, chaque changement gardant sa valeur d'avant, qui l'a demandé, l'action faite et le lien du mail, puis, quand un fichier des services chargé ensuite dit autre chose d'un champ changé, garder le changement ou revenir au fichier | tenir le catalogue dans l'outil après le chargement en masse, aussi facilement que dans le fichier | Catalogue | ajoutée le 11/12/2026 par le responsable du kit | |
| EX-102 | BPE | exporter en Excel les services actifs et publiés du catalogue, dans les colonnes et l'ordre du fichier des services | alimenter le portail du catalogue sans retraitement | Catalogue | ajoutée le 11/12/2026 par le responsable du kit | |

### Référentiel des entités (lot 10)

Décision du responsable du kit (11/12/2026) : l'exigence EX-119 de l'atelier. En attendant le référentiel officiel de
la banque, le référentiel se charge comme un fichier du métier (format supposé : `docs/format-referentiel-entites.md`).

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-103 | gestionnaire du budget | charger le référentiel des entités (code Regent, nom de l'entité juridique tel qu'au référentiel officiel de la banque), puis choisir toute entité dans ce référentiel, jamais en texte libre, et lire partout les noms qu'il donne | que tout le monde parle des mêmes entités avec les mêmes noms | Business files, Contracts, Budget | ajoutée le 11/12/2026 par le responsable du kit | |

### Champs ajoutés par le BPE (lot 11)

Décision du responsable du kit (11/12/2026) : l'exigence EX-103 de l'atelier (champs ajoutés sans développement).
Hypothèse : au plus 20 champs en service par objet ; la liste des champs attendue par mail après l'atelier.

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-104 | BPE | ajouter à un contrat ou à une ligne de budget un champ (texte, nombre, date ou liste de choix), le renommer ou le retirer sans développement, ses valeurs restant | suivre ce que l'équipe suit aujourd'hui dans une colonne ajoutée au fichier | Settings > Fields | ajoutée le 11/12/2026 par le responsable du kit | |
| EX-105 | BPE | renseigner les champs ajoutés dans la fenêtre d'un contrat ou d'une ligne de budget, chaque valeur contrôlée selon son type, et regrouper les grilles par ces champs | lire et totaliser selon ce que l'équipe ajoute | Contracts, Budget | ajoutée le 11/12/2026 par le responsable du kit | |

### Recertification du catalogue (lot 12)

Décision du responsable du kit (11/12/2026) : l'exigence EX-121 de l'atelier. Hypothèse : une campagne par an, avant le
budget ; une seule ouverte à la fois.

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-106 | BPE | ouvrir une recertification sur les services actifs du jour, avec une date de réponse, suivre qui a confirmé, demandé une correction ou pas encore répondu, puis la clore | savoir que le catalogue est à jour, service par service, sans relancer par mail | Catalogue > Recertification | ajoutée le 11/12/2026 par le responsable du kit | |
| EX-107 | Service Owner | confirmer chacun de mes services ou dire ce qui est à corriger, dans l'outil | recertifier mes services sans tableau échangé par mail | Catalogue > Recertification | ajoutée le 11/12/2026 par le responsable du kit | |

### Contrats

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-057 | BPE | charger le registre des contrats et leurs services depuis le fichier actuel, avec tout son historique (essai, puis toutes les lignes ou aucune, en passant par Data Platform), et le recharger pendant la période où le fichier et l'outil sont tenus en parallèle | basculer sans ressaisie et comparer l'outil au fichier avant de l'abandonner | Data loading, Contracts | prototype, mise à jour du 10/12/2026 | |
| EX-058 | BPE | créer un contrat avec, obligatoires, le code Regent du bénéficiaire et celui du prestataire, le type de demande (New contract ou Repapering / update) et la référence SC, sans titre | ouvrir un contrat avec ce que l'équipe tient vraiment | Contracts | prototype, mise à jour du 10/12/2026 | |
| EX-059 | BPE | garder un contrat en brouillon tant qu'il est incomplet et le passer en validé quand ses champs obligatoires sont remplis | commencer un contrat sans attendre d'avoir toutes les informations | Contracts | prototype, mise à jour du 10/12/2026 | |
| EX-060 | BPE | les services souscrits d'un contrat en lignes datées (début, fin), et lire le contrat tel qu'il était à une date | savoir ce qui était souscrit à chaque moment | Contracts | prototype, mise à jour du 10/12/2026 | |
| EX-061 | utilisateur | lire les contrats dans une grille qui se regroupe par des regroupements prédéfinis (entité, service, domaine, région) ou par les colonnes que je choisis, avec ses totaux | répondre à une question sans exporter vers Excel | Contracts | prototype, mise à jour du 10/12/2026 | |
| EX-062 | bénéficiaire | voir mes contrats, mes services et ce qui est facturé à mon entité (ou à mon pôle), jamais les coûts internes de la production | vérifier ce que nous avons et ce que nous payons | Contracts, Budget | prototype, mise à jour du 10/12/2026 | |

### Budget

| N° | En tant que | je veux | pour | Écran | Origine | Suivi |
|---|---|---|---|---|---|---|
| EX-063 | gestionnaire du budget | charger le masterfile des services et le fichier du budget avec tout leur historique (Budget, Forecast, Estimate de chaque année), en passant par Data Platform | partir des chiffres en cours et se retrouver dans l'outil | Data loading, Budget | prototype, mise à jour du 10/12/2026 | |
| EX-064 | gestionnaire du budget | une rubrique Budget à part des contrats : une ligne par service, entité bénéficiaire, entité facturée, année et catégorie (Budget, Forecast, Estimate), avec volume, prix unitaire, montant, domaine, centres de coût du prestataire et du destinataire, codes Regent | tenir le budget des services là où sont les contrats | Budget | prototype, mise à jour du 10/12/2026 | |
| EX-065 | gestionnaire du budget | que le prix standard du service s'applique par défaut, et poser une dérogation à prix fixe ou à un autre prix unitaire, avec sa raison et qui l'a validée, son historique gardé | facturer juste et pouvoir le justifier | Budget | prototype, mise à jour du 10/12/2026 | |
| EX-066 | gestionnaire du budget | que le Budget et le Forecast d'une année ne se modifient plus une fois déclarés à l'outil financier de la banque, les corrections allant dans l'Estimate | ne jamais changer un chiffre déjà déclaré | Budget | prototype, mise à jour du 10/12/2026 | |
| EX-067 | gestionnaire du budget | distinguer l'entité qui reçoit le service et celle qui est facturée | répondre aux deux questions sans retraiter le fichier | Budget | prototype, mise à jour du 10/12/2026 | |
| EX-068 | gestionnaire du budget | lire le budget dans une grille qui se regroupe par des regroupements prédéfinis (année, catégorie, entité facturée, service) ou par les colonnes que je choisis, avec ses totaux, et garder cette vue | répondre à une question comme « combien facture-t-on en 2026 à telle entité ? » sans export | Budget | prototype, mise à jour du 10/12/2026 | |
| EX-069 | gestionnaire du budget | charger telles quelles les refacturations reçues de la finance, sans pouvoir les modifier, et la facture d'une entité qui les réunit au budget des services | produire la facture sans assembler plusieurs fichiers | Budget | prototype, mise à jour du 10/12/2026 | |
| EX-070 | utilisateur qui modifie un contrat ou le budget | que chaque changement garde sa valeur d'avant, qui l'a fait et quand, et que j'y ajoute qui l'a demandé, l'action faite et, si je veux, le lien du mail de la demande | retrouver pourquoi une ligne a changé | Contracts, Budget, Audit | prototype, mise à jour du 10/12/2026 | |
