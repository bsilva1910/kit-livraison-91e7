#!/bin/sh
# web : base de données à jour, puis le serveur web. Tout autre mot est une commande de l'application
# (check, init-db, ...), par exemple : docker run --rm ... ito-production-service-management check
set -eu

# Le serveur web est lancé par bnp_shared.rescue (socle 0.22.0, 20/11/2026), ce script entier dessous : la sortie part
# où elle partait, ses premières et dernières lignes sont gardées ; si le démarrage échoue (un arrêt de ce script
# compris), le conteneur reste debout avec une page de secours (/health répond 503) qui les donne à /health/logs au
# jeton de monitoring : l'écran Logs d'IA Project Hub dit pourquoi l'application n'a pas démarré.
if [ "${1:-web}" = web ] && [ -z "${UNDER_RESCUE:-}" ]; then
  export UNDER_RESCUE=1
  exec python -m bnp_shared.rescue --port 8000 -- "$0" "$@"
fi

# ENVIRONMENT (nom de la banque, bnp-shared 0.4.0) : absent = DEV, comme le socle.
case "$(printf '%s' "${ENVIRONMENT:-DEV}" | tr '[:lower:]' '[:upper:]')" in
  PROD|PRD|PREPROD|PPROD) PRODUCTION=1 ;;
  *) PRODUCTION=0 ;;
esac

# /app/data doit être un volume inscriptible. Une plateforme qui ne monte rien sur /app/data (système de fichiers en
# lecture seule : « unable to open database file », serveur de la banque le 28/09/2026) le laisse fermé :
# hors production, l'application écrit alors dans /tmp/app-data et le dit ; ce qui y est écrit est perdu au
# redémarrage. En production, elle refuse de démarrer (06/10/2026, le responsable du kit : la base ne se perd jamais).
if ! ( : > /app/data/.essai-ecriture && rm -f /app/data/.essai-ecriture ) 2>/dev/null; then
  if [ "$PRODUCTION" = 1 ]; then
    echo "ERREUR : /app/data n'est pas inscriptible (aucun volume monté). En production, la base serait perdue au" \
      "redémarrage : monter un volume persistant inscriptible sur /app/data, puis relancer." >&2
    exit 1
  fi
  mkdir -p /tmp/app-data
  echo "ATTENTION : /app/data n'est pas inscriptible (aucun volume monté). Données écrites dans /tmp/app-data," \
    "perdues au redémarrage : monter un volume persistant inscriptible sur /app/data." >&2
  for var in DATABASE_URL DATA_DIR STORAGE_DIR OUTBOX_DIR; do
    val="$(printenv "$var" || true)"
    if [ -n "$val" ]; then export "$var=$(printf '%s' "$val" | sed 's#/app/data#/tmp/app-data#')"; fi
  done
fi

# La base est PostgreSQL (lot 80, 25/11/2026), DB_POSTGRES_* dans .env-dev. Le fichier SQLite d'avant,
# /app/data/ito_production_service_management.db, n'est que lu : init-db (ou seed-demo, qui commence par lui) le reprend sur une base vide,
# vérifie ce qu'il a écrit, puis le laisse tel quel.
case "${1:-web}" in
  web)
    # En dev (serveur de la banque, 28/09/2026) : utilisable dès le lancement, comme sur le poste (lancer-local.ps1) :
    # personnes de chaque rôle et données de démonstration, seulement sur une base où personne n'est déclaré.
    # Rien de déclaré en production. init-db copie la base avant une migration (data/backups) et reprend les données
    # de la base SQLite d'avant sur une base vide.
    if [ "$PRODUCTION" = 1 ]; then
      ito-production-service-management init-db
    else
      ito-production-service-management seed-demo --if-empty
    fi
    exec uvicorn ito_production_service_management.ui_web.app:create_app --factory --host 0.0.0.0 --port 8000 \
      --proxy-headers --forwarded-allow-ips "${FORWARDED_ALLOW_IPS:-127.0.0.1}"
    ;;
  sh|bash)
    exec "$@"
    ;;
  *)
    exec ito-production-service-management "$@"
    ;;
esac
