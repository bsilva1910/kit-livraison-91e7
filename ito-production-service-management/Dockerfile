# Image de ITO Production Service Management pour le serveur : Python 3.14, paquets installés par uv sync depuis pyproject.toml et uv.lock
# (jamais uv pip install).
#
#   docker build --secret id=ARTIFACTORY_USER,... --secret id=ARTIFACTORY_PWD,... -t <image> .   puis docker compose up -d
#
# Artifactory de la banque : AUCUNE adresse hors de la banque (the kit owner, 29/09/2026). Les dépôts PyPI et les deux images
# (Python et uv, telles que l'intégrateur les a posées le 29/09/2026) sont écrits ci-dessous PAR LE ZIP DE LIVRAISON
# (tools/local/zip-livraison.ps1, depuis deploiement-bnp.psd1 du poste du responsable du kit) ; le dépôt les laisse vides et ne se
# construit pas tel quel (« base name should not be blank »).
#
# L'identifiant et le jeton ne sont écrits ni dans l'image, ni dans son historique (secrets de construction).
#
#   docker run -d -p 8000:8000 -v ito-production-service-management-data:/app/data ito-production-service-management
#   docker run --rm -v ito-production-service-management-data:/app/data ito-production-service-management <commande>   (check, init-db...)

ARG PYTHON_VERSION=3.14
ARG PYTHON_IMAGE=
ARG UV_IMAGE=

FROM ${UV_IMAGE} AS uv

# ---- construction : uv.lock recalculé ici depuis l'Artifactory (le zip ne le porte pas : ses adresses sont
# celles du poste), puis installé dans /app/.venv avec l'application
FROM ${PYTHON_IMAGE} AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_NO_CACHE=1 \
    UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY . .
# migrations/ vidé de ce que cette version ne livre pas (comme TPRM Platform et Données : d'anciens fichiers restés dans
# le dossier décompressé arrêtaient le démarrage) : seuls les fichiers de migrations/LIVREES.txt restent dans l'image ;
# chaque fichier écarté est nommé dans le journal de construction (lot 80, 25/11/2026 : plus d'Alembic).
RUN set -e; cd migrations; \
    test -f LIVREES.txt || { echo "migrations/LIVREES.txt manque : construire depuis le zip de livraison complet." >&2; exit 1; }; \
    tr -d '\r' < LIVREES.txt | grep -v '^#' | grep -v '^ *$' > /tmp/livrees; \
    while read -r f; do test -f "$f" || { echo "Migration $f manque : construire depuis le zip de livraison complet." >&2; exit 1; }; done < /tmp/livrees; \
    for f in *.sql; do \
      if ! grep -qxF "$f" /tmp/livrees; then echo "Migration écartée (absente de cette version) : $f" >&2; rm -f -- "$f"; fi; \
    done; \
    rm -rf versions /tmp/livrees
# Paquets Python : UNIQUEMENT les dépôts PyPI de l'Artifactory (sur le serveur, internet ne répond pas ; le responsable du kit le
# 28/09/2026 : pas de repli vers pypi.org). UV_INDEX = leurs adresses sans identifiant, séparées par une espace (le
# dépôt local de l'équipe, puis le PyPI distant), écrites ici par le zip de livraison ; l'identifiant et le jeton des
# secrets y sont insérés le temps de la construction. uv lock écrit le verrou à ces adresses, uv sync le reprend
# (sans --frozen : le zip ne porte pas uv.lock, 25/11/2026, l'intégrateur de la banque).
# Sans UV_INDEX (Dockerfile du dépôt, pas celui du zip) ou sans les secrets : la construction s'arrête.
# UV_INSECURE_HOST : l'hôte de l'Artifactory, dont les certificats ne sont pas reconnus dans l'image.
# chmod : le code doit rester lisible par l'utilisateur sans droits de l'image, quels que soient les droits
# qu'ont laissés le zip et sa décompression (essai du 25/09/2026 : dossiers arrivés en drwx--x--x).
# sso_cib (SSO), librairie du CTO Office : le dépôt désigne une doublure pour le poste de développement
# (libs/sso-cib-standin) ; elle est retirée ici, et uv prend le vrai paquet sur l'Artifactory.
ARG UV_INSECURE_HOST=""
ARG UV_INDEX=""
RUN --mount=type=secret,id=ARTIFACTORY_USER --mount=type=secret,id=ARTIFACTORY_PWD \
    set -e; \
    if [ -z "$UV_INDEX" ]; then \
      echo "Dépôts de l'Artifactory absents (ARG UV_INDEX vide) : construire depuis le Dockerfile du zip de livraison, qui les porte." >&2; \
      exit 1; \
    fi; \
    user="$(cat /run/secrets/ARTIFACTORY_USER 2>/dev/null || true)"; \
    password="$(cat /run/secrets/ARTIFACTORY_PWD 2>/dev/null || true)"; \
    if [ -z "$user" ] || [ -z "$password" ]; then \
      echo "Secrets ARTIFACTORY_USER et ARTIFACTORY_PWD manquants : docker build --secret id=ARTIFACTORY_USER,env=ARTIFACTORY_USER --secret id=ARTIFACTORY_PWD,env=ARTIFACTORY_PWD ..." >&2; \
      exit 1; \
    fi; \
    index=""; \
    for url in $UV_INDEX; do index="$index ${url%%://*}://$user:$password@${url#*://}"; done; \
    export UV_INDEX="${index# }"; \
    if [ -z "$UV_INSECURE_HOST" ]; then unset UV_INSECURE_HOST; fi; \
    rm -f uv.toml; \
    sed -i '/-standin"/d' pyproject.toml; \
    rm -rf libs/*-standin; \
    uv lock; \
    uv sync --no-dev --extra web --extra sso; \
    chmod -R a+rX /app

# ---- exécution : ni uv, ni sources inutiles, utilisateur sans droits
FROM ${PYTHON_IMAGE}
# Serveur de dev de la banque : l'image démarre avec View as (pas d'authentification unique configurée pour l'instant)
# et la base PostgreSQL de la banque, DB_POSTGRES_* (ou DATABASE_URL) dans .env-dev (lot 80, 25/11/2026 : plus de
# SQLite), ITO Production Service Management dans son schéma ito_production_service_management. La base SQLite d'avant, /app/data/ito_production_service_management.db, est reprise
# par init-db au premier démarrage sur une base vide, puis laissée telle quelle. La production donnera ENVIRONMENT=PROD,
# AUTH_MODE=sso, ses trois réglages OIDC_* et SECRET_KEY dans son .env.
# L'heure de Paris (consigne du 29/10/2026 : un zip déposé à 17h56 affiché 16h56 sur IA Project Hub : le conteneur était en
# UTC) : la règle écrite en clair, heure d'été du dernier dimanche de mars au dernier dimanche d'octobre, sans les
# fichiers de fuseaux que l'image de l'Artifactory peut ne pas avoir. Rien à reporter sur le serveur.
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH=/app/.venv/bin:$PATH \
    ENVIRONMENT=DEV AUTH_MODE=choose DATABASE_SCHEMA=ito_production_service_management DATA_DIR=/app/data \
    TZ=CET-1CEST,M3.5.0,M10.5.0/3
# Données et fichiers temporaires ouverts à tout utilisateur : une plateforme qui impose son propre identifiant et un
# système de fichiers en lecture seule (essai du 25/09/2026 au soir : la base et les journaux ne s'ouvraient plus)
# garde ainsi /app/data et /tmp, les deux seuls endroits où l'application écrit.
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin app && mkdir -p /app/data && chown app /app/data \
    && chmod 1777 /app/data /tmp
WORKDIR /app
COPY --from=build /app /app
COPY deploy/docker/entrypoint.sh /usr/local/bin/app-entrypoint
# Un zip fait sous Windows perd le droit d'exécution (et parfois les fins de ligne) : remis ici, quoi qu'ait fait le zip.
RUN sed -i 's/\r$//' /usr/local/bin/app-entrypoint && chmod 0755 /usr/local/bin/app-entrypoint \
    && date -Iseconds > /app/built-at
# built-at : l'heure de construction de l'image, sur la fiche /health/info (bnp-shared 0.30.0, 01/12/2026) : une image
# pas reconstruite se voit au Monitoring et sur l'écran Logs.
USER app
VOLUME /app/data /tmp
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=90s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=4).status == 200 else 1)"]
ENTRYPOINT ["/usr/local/bin/app-entrypoint"]
CMD ["web"]
