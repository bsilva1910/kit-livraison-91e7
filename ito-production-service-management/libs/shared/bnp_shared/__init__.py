"""Socle commun des applications du kit BNP : réglages dev / prod, connexion (View as, SSO), droits, journal scellé,
journal technique, base de données, connecteurs (SQL Server, PostgreSQL, S3, SharePoint, fichiers
réseau), horloge, masquage des secrets, diagnostic du serveur, tâches à faire dites au Portail Manager.

Rien de métier ici : une application y prend des mécanismes et garde ses rôles, ses sources et ses écrans. Le paquet
voyage recopié dans chaque application (libs/shared/bnp_shared, python -m bnp_shared.sync) ; la copie ne se modifie
jamais à la main.
"""

__version__ = "0.40.0"
