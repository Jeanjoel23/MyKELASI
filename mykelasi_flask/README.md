# MyKELASI (Flask)

    python -m venv .venv
    source .venv/bin/activate        # Windows : .venv\Scripts\activate
    pip install -r requirements.txt
    flask --app app creer-ecole "École Démo" directeur
    flask --app app run --debug

Ouvrir http://127.0.0.1:5000, se connecter en `directeur`, puis dans Gestion
créer une classe avant les comptes élèves.

## Connexion à Supabase

1. Créez un projet Supabase et copiez sa chaîne PostgreSQL dans les paramètres
   locaux. Pour Windows, partez du modèle avec `Copy-Item .env.example .env`.
2. Remplacez `SUPABASE_DB_URL` dans `.env` par l’URI PostgreSQL du projet.
   Gardez le mot de passe dans ce fichier local, qui est ignoré par Git.
3. Installez les dépendances avec `pip install -r requirements.txt`, puis lancez
   l’application. Les tables sont créées au démarrage si la base Supabase est vide.
4. Pour copier les comptes et données SQLite déjà présents vers une base Supabase
   vide, exécutez `python migrer_supabase.py` après avoir configuré `.env`.

L’application accepte aussi `DATABASE_URL` pour les plateformes d’hébergement.
Elle ajoute SSL à l’URI Supabase si l’option n’est pas déjà indiquée.

Avant toute mise en ligne, définir `SECRET_KEY`, activer HTTPS et
`SESSION_COOKIE_SECURE`, utiliser gunicorn sans `--debug`, et limiter les essais
de connexion.

## Déploiement sur Railway

Le `Procfile` démarre Gunicorn sur le port fourni par Railway. Reliez le dépôt
GitHub `Jeanjoel23/MyKELASI` à un nouveau service Railway et déployez la branche
`main`. Comme l’application est dans le sous-dossier `mykelasi_flask`, configurez
le **Root Directory** Railway sur `/mykelasi_flask`. À ce stade, les modifications
de ce dossier ne sont pas encore poussées sur GitHub. Railway ne les déploiera
qu’après leur commit et leur push.

Dans les variables Railway, ajoutez `SUPABASE_DB_URL` avec l’URI PostgreSQL,
`SECRET_KEY` avec une valeur aléatoire longue, et `SESSION_COOKIE_SECURE=1`.
Railway fournit automatiquement la variable `PORT`.

Les pièces jointes sont enregistrées dans `instance/fichiers`. Pour les conserver
après un redéploiement, ajoutez un volume Railway monté sur
`/app/instance/fichiers`. Si le dossier racine du service n’est pas `/app`, ajustez
le chemin de montage et définissez `UPLOAD_FOLDER` sur ce même chemin.

Les fichiers envoyés sont dans `instance/fichiers` : sauvegardez ce dossier avec la base.

Connexion : le code de l'école est affiché à sa création (`ECOLE-1` pour une école existante).
Console éditeur : `flask --app app creer-editeur admin`, code `MYKELASI`.

Tarifs d’abonnement : 5 $ par mois ou 50 $ par an et par élève.
La messagerie permet aux élèves et aux enseignants affectés à leur classe
d’échanger en privé ou dans une discussion collective de classe. Les enseignants
et la direction peuvent pointer les présences depuis l’espace Présences.
