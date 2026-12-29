# MyKELASI (Flask)

    python -m venv .venv
    source .venv/bin/activate        # Windows : .venv\Scripts\activate
    pip install -r requirements.txt
    flask --app app creer-ecole "École Démo" directeur
    flask --app app run --debug

Ouvrir http://127.0.0.1:5000, se connecter en `directeur`, puis dans Gestion
créer une classe avant les comptes élèves.

Avant toute mise en ligne : définir `SECRET_KEY`, utiliser PostgreSQL
(`DATABASE_URL`, avec le pilote psycopg), HTTPS, `SESSION_COOKIE_SECURE`,
un serveur WSGI (gunicorn), sans `--debug`, et limiter les essais de connexion.

Les fichiers envoyés sont dans `instance/fichiers` : sauvegardez ce dossier avec la base.

Connexion : le code de l'école est affiché à sa création (`ECOLE-1` pour une école existante).
Console éditeur : `flask --app app creer-editeur admin`, code `MYKELASI`.
