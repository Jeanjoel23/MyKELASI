import calendar, os, secrets
from datetime import date, datetime, timedelta
from functools import wraps

import click
from dotenv import load_dotenv
from flask import Flask, abort, flash, jsonify, redirect, render_template, request, send_from_directory, url_for
from flask_login import (LoginManager, UserMixin, current_user, login_required,
                         login_user, logout_user)
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect
from sqlalchemy import inspect, text
from sqlalchemy.orm import joinedload, selectinload
from werkzeug.security import check_password_hash, generate_password_hash

app = Flask(__name__)
load_dotenv()
database_url = (os.environ.get("SUPABASE_DB_URL") or
                os.environ.get("DATABASE_URL") or "sqlite:///mykelasi.db")
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql://", 1)
if (database_url.startswith("postgresql://") and "supabase" in database_url
        and "sslmode=" not in database_url):
    database_url += "&sslmode=require" if "?" in database_url else "?sslmode=require"
if database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg2://", 1)

app.config.update(
    SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32),
    SQLALCHEMY_DATABASE_URI=database_url,
    SQLALCHEMY_ENGINE_OPTIONS={"pool_pre_ping": True},
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=os.environ.get("SESSION_COOKIE_SECURE", "0") == "1",
    MAX_CONTENT_LENGTH=10 * 1024 * 1024,  # 10 Mo par envoi
)
db = SQLAlchemy(app)
CSRFProtect(app)
login = LoginManager(app)
login.login_view = "connexion"
login.login_message = "Connectez-vous pour continuer."


class Ecole(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nom = db.Column(db.String(120), nullable=False)
    code = db.Column(db.String(30))


class Classe(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    ecole_id = db.Column(db.ForeignKey("ecole.id"), nullable=False)
    nom = db.Column(db.String(60), nullable=False)


def table_lien(nom, a, cible_a, b, cible_b):
    return db.Table(nom, db.Column(a, db.ForeignKey(cible_a), primary_key=True),
                    db.Column(b, db.ForeignKey(cible_b), primary_key=True))


affectation = table_lien("affectation", "user_id", "user.id", "classe_id", "classe.id")
lien_parent = table_lien("lien_parent", "parent_id", "user.id", "eleve_id", "user.id")


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    ecole_id = db.Column(db.ForeignKey("ecole.id"), nullable=False)
    classe_id = db.Column(db.ForeignKey("classe.id"))
    nom = db.Column(db.String(120), nullable=False)
    identifiant = db.Column(db.String(60), unique=True, nullable=False)
    mdp = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(12), nullable=False)  # admin, enseignant, eleve, parent
    classe = db.relationship(Classe)
    classes = db.relationship(Classe, secondary=affectation)  # enseignant
    enfants = db.relationship(
        "User", secondary=lien_parent,  # parent
        primaryjoin=lambda: User.id == lien_parent.c.parent_id,
        secondaryjoin=lambda: User.id == lien_parent.c.eleve_id)


class Publication(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    ecole_id = db.Column(db.ForeignKey("ecole.id"), nullable=False)
    classe_id = db.Column(db.ForeignKey("classe.id"))  # vide = toute l'école
    type = db.Column(db.String(10), nullable=False)
    titre = db.Column(db.String(150), nullable=False)
    contenu = db.Column(db.Text, nullable=False)
    echeance = db.Column(db.Date)
    classe = db.relationship(Classe)
    fichier = db.relationship("Fichier", uselist=False, cascade="all, delete-orphan")


class Fichier(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    publication_id = db.Column(db.ForeignKey("publication.id"), nullable=False)
    nom = db.Column(db.String(150), nullable=False)  # nom d'origine
    stockage = db.Column(db.String(50), nullable=False)  # nom sur le disque


EXTENSIONS = {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".xls", ".xlsx",
              ".odt", ".jpg", ".jpeg", ".png"}
DOSSIER = os.environ.get("UPLOAD_FOLDER") or os.path.join(app.instance_path, "fichiers")
os.makedirs(DOSSIER, exist_ok=True)


class Resultat(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    eleve_id = db.Column(db.ForeignKey("user.id"), nullable=False)
    matiere = db.Column(db.String(80), nullable=False)
    note = db.Column(db.Float, nullable=False)
    eleve = db.relationship(User)


TARIFS = {"mensuel": (5, 1), "annuel": (50, 12)}  # prix et durée en mois


class Abonnement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    eleve_id = db.Column(db.ForeignKey("user.id"), nullable=False)
    formule = db.Column(db.String(10), nullable=False)
    montant = db.Column(db.Integer, nullable=False)
    paye_le = db.Column(db.Date, nullable=False)
    fin = db.Column(db.Date, nullable=False)
    reference = db.Column(db.String(80))  # reçu ou transaction mobile money


class DemandePaiement(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    eleve_id = db.Column(db.ForeignKey("user.id"), nullable=False)
    formule = db.Column(db.String(10), nullable=False)
    operateur = db.Column(db.String(20), nullable=False)
    telephone = db.Column(db.String(30), nullable=False)
    reference = db.Column(db.String(80), nullable=False)
    statut = db.Column(db.String(12), nullable=False, default="en attente")
    eleve = db.relationship(User)


class Redevance(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    ecole_id = db.Column(db.ForeignKey("ecole.id"), nullable=False)
    mois = db.Column(db.String(7), nullable=False)
    montant = db.Column(db.Integer, nullable=False)


class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    expediteur_id = db.Column(db.ForeignKey("user.id"), nullable=False, index=True)
    destinataire_id = db.Column(db.ForeignKey("user.id"), nullable=False, index=True)
    contenu = db.Column(db.Text, nullable=False)
    cree_le = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    lu = db.Column(db.Boolean, nullable=False, default=False)
    expediteur = db.relationship(User, foreign_keys=[expediteur_id])
    destinataire = db.relationship(User, foreign_keys=[destinataire_id])


class MessageClasse(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    classe_id = db.Column(db.ForeignKey("classe.id"), nullable=False, index=True)
    expediteur_id = db.Column(db.ForeignKey("user.id"), nullable=False, index=True)
    contenu = db.Column(db.Text, nullable=False)
    cree_le = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    classe = db.relationship(Classe)
    expediteur = db.relationship(User)


class Presence(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    eleve_id = db.Column(db.ForeignKey("user.id"), nullable=False, index=True)
    classe_id = db.Column(db.ForeignKey("classe.id"), nullable=False)
    enseignant_id = db.Column(db.ForeignKey("user.id"), nullable=False)
    jour = db.Column(db.Date, nullable=False, index=True)
    statut = db.Column(db.String(12), nullable=False)
    note = db.Column(db.String(240), nullable=False, default="")
    eleve = db.relationship(User, foreign_keys=[eleve_id])
    enseignant = db.relationship(User, foreign_keys=[enseignant_id])
    classe = db.relationship(Classe)
    __table_args__ = (db.UniqueConstraint("eleve_id", "jour", name="uq_presence_eleve_jour"),)


def activer(eleve, formule, reference):
    prix, mois = TARIFS[formule]
    depart = max(date.today(), fin_abonnement(eleve) or date.today())
    db.session.add(Abonnement(
        eleve_id=eleve.id, formule=formule, montant=prix, paye_le=date.today(),
        fin=ajouter_mois(depart, mois), reference=reference[:80]))


def ajouter_mois(jour, n):
    an, mois = divmod(jour.month - 1 + n, 12)
    an, mois = jour.year + an, mois + 1
    return date(an, mois, min(jour.day, calendar.monthrange(an, mois)[1]))


def fin_abonnement(eleve):
    return db.session.query(db.func.max(Abonnement.fin)).filter(
        Abonnement.eleve_id == eleve.id).scalar()


def fins_abonnements(eleve_ids):
    if not eleve_ids:
        return {}
    lignes = db.session.query(Abonnement.eleve_id, db.func.max(Abonnement.fin)).filter(
        Abonnement.eleve_id.in_(eleve_ids)).group_by(Abonnement.eleve_id).all()
    return dict(lignes)


def abonne(eleve):
    fin = fin_abonnement(eleve)
    return fin is not None and fin > date.today()


def enfants_actifs():
    enfants = current_user.enfants
    fins = fins_abonnements([e.id for e in enfants])
    return [e for e in enfants if fins.get(e.id) and fins[e.id] > date.today()]


@app.context_processor
def donnees_interface():
    """Informations affichées dans les en-têtes et les fiches du cahier."""
    aujourd_hui = date.today()
    annee = aujourd_hui.year if aujourd_hui.month >= 8 else aujourd_hui.year - 1
    vue = {"aujourdhui": aujourd_hui, "annee": f"{annee}–{annee + 1}",
           "ecole": None, "fins": {}, "eleves": 0, "classes": 0,
           "bloque": False, "messages_non_lus": 0}
    if current_user.is_authenticated:
        vue["ecole"] = db.session.get(Ecole, current_user.ecole_id)
        if current_user.role == "admin":
            vue["eleves"] = User.query.filter_by(ecole_id=current_user.ecole_id, role="eleve").count()
            vue["classes"] = Classe.query.filter_by(ecole_id=current_user.ecole_id).count()
        elif current_user.role in ("eleve", "parent"):
            eleves = [current_user] if current_user.role == "eleve" else current_user.enfants
            vue["fins"] = fins_abonnements([e.id for e in eleves])
            vue["bloque"] = not any(fin and fin > aujourd_hui for fin in vue["fins"].values())
        if current_user.role in ("eleve", "enseignant"):
            vue["messages_non_lus"] = Message.query.filter_by(
                destinataire_id=current_user.id, lu=False).count()
        else:
            vue["messages_non_lus"] = 0
    return {"vue": vue}


@app.template_filter("date_courte")
def date_courte(jour):
    if not jour:
        return ""
    mois = ("janv.", "févr.", "mars", "avr.", "mai", "juin",
            "juil.", "août", "sept.", "oct.", "nov.", "déc.")
    return f"{jour.day} {mois[jour.month - 1]}"


def retour_cahier(rubrique):
    if current_user.role == "admin" and rubrique == "annonces":
        return url_for("accueil", rubrique="annonces", _anchor="annonces")
    return url_for("accueil", _anchor=rubrique)


with app.app_context():
    db.create_all()  # ajoute les nouvelles tables sans toucher aux anciennes
    if "code" not in [c["name"] for c in inspect(db.engine).get_columns("ecole")]:
        db.session.execute(text("ALTER TABLE ecole ADD COLUMN code VARCHAR(30)"))
        db.session.execute(text("UPDATE ecole SET code = 'ECOLE-' || id"))
        db.session.commit()


def ids_classes():
    """Classes visibles par l'utilisateur connecté (hors direction)."""
    moi = current_user
    if moi.role == "enseignant":
        return [c.id for c in moi.classes]
    if moi.role == "parent":
        return [e.classe_id for e in enfants_actifs()]
    return [moi.classe_id]


def verifier_classe(cid):
    if current_user.role == "enseignant" and cid not in ids_classes():
        abort(403)


@login.user_loader
def charger(uid):
    return db.session.get(User, int(uid))


def roles(*permis):
    def deco(f):
        @wraps(f)
        @login_required
        def vue(*a, **k):
            if current_user.role not in permis:
                abort(403)
            return f(*a, **k)
        return vue
    return deco


def de_mon_ecole(modele, ident):
    """Empêche une école d'accéder aux données d'une autre."""
    obj = db.session.get(modele, ident) if ident else None
    if obj is None or obj.ecole_id != current_user.ecole_id:
        abort(404)
    return obj


def champ(nom):
    valeur = request.form.get(nom, "").strip()
    if not valeur:
        abort(400)
    return valeur


ESSAIS = {}  # limite : 5 échecs par identifiant en 15 minutes


@app.route("/connexion", methods=["GET", "POST"])
def connexion():
    if request.method == "POST":
        ident, code = champ("identifiant").lower(), champ("code").upper()
        limite = datetime.now() - timedelta(minutes=15)
        echecs = [t for t in ESSAIS.get(ident, []) if t > limite]
        if len(echecs) >= 5:
            flash("Trop de tentatives. Réessayez dans 15 minutes.")
        else:
            u = User.query.filter_by(identifiant=ident).first()
            ecole = db.session.get(Ecole, u.ecole_id) if u else None
            if (u and ecole and ecole.code == code
                    and check_password_hash(u.mdp, request.form.get("mdp", ""))):
                ESSAIS.pop(ident, None)
                login_user(u)
                return redirect(url_for("accueil"))
            ESSAIS[ident] = echecs + [datetime.now()]
            flash("Code, identifiant ou mot de passe incorrect.")
    return render_template("connexion.html")


@app.post("/deconnexion")
@login_required
def deconnexion():
    logout_user()
    return redirect(url_for("connexion"))


@app.get("/")
@login_required
def accueil():
    moi = current_user
    if moi.role == "editeur":
        return redirect(url_for("editeur"))
    if moi.role == "admin" and request.args.get("rubrique") != "annonces":
        return redirect(url_for("gestion"))
    if (moi.role == "eleve" and not abonne(moi)) or (
            moi.role == "parent" and not enfants_actifs()):
        return render_template("expire.html")
    pubs = Publication.query.filter_by(ecole_id=moi.ecole_id)
    notes = Resultat.query.join(User).filter(User.ecole_id == moi.ecole_id)
    eleves = User.query.filter_by(ecole_id=moi.ecole_id, role="eleve")
    classes = Classe.query.filter_by(ecole_id=moi.ecole_id)
    ids = ids_classes()
    if moi.role != "admin":
        pubs = pubs.filter(db.or_(Publication.classe_id.is_(None),
                                  Publication.classe_id.in_(ids)))
        eleves = eleves.filter(User.classe_id.in_(ids))
        classes = classes.filter(Classe.id.in_(ids))
    if moi.role == "enseignant":
        notes = notes.filter(User.classe_id.in_(ids))
    elif moi.role == "eleve":
        notes = notes.filter(User.id == moi.id)
    elif moi.role == "parent":
        notes = notes.filter(User.id.in_([e.id for e in enfants_actifs()]))
    return render_template(
        "accueil.html",
        pubs=pubs.options(joinedload(Publication.classe), joinedload(Publication.fichier))
            .order_by(Publication.id.desc()).all(),
        notes=notes.options(joinedload(Resultat.eleve)).order_by(Resultat.id.desc()).all(),
        classes=classes.all(), eleves=eleves.all(), ids=ids)


@app.post("/publier")
@roles("admin", "enseignant")
def publier():
    type_ = champ("type")
    if type_ not in ("devoir", "cours", "annonce"):
        abort(400)
    cid = request.form.get("classe_id", type=int)
    if cid:
        de_mon_ecole(Classe, cid)
    verifier_classe(cid)
    try:
        jour = request.form.get("echeance")
        jour = date.fromisoformat(jour) if jour else None
    except ValueError:
        abort(400)
    envoi, fichier = request.files.get("fichier"), None
    if type_ in ("devoir", "cours"):
        nom_fichier = envoi.filename if envoi and envoi.filename else ""
        ext = os.path.splitext(nom_fichier)[1].lower()
        if ext not in EXTENSIONS:
            flash("Joignez un fichier PDF, Word, PowerPoint, Excel, ODT ou une image.")
            return redirect(retour_cahier({"devoir": "devoirs", "cours": "cours"}[type_]))
        fichier = Fichier(nom=os.path.basename(nom_fichier)[-150:],
                          stockage=secrets.token_hex(16) + ext)
    titre = champ("titre")
    contenu = champ("contenu") if type_ == "annonce" else request.form.get("contenu", "").strip()
    if fichier and envoi:
        envoi.save(os.path.join(DOSSIER, fichier.stockage))
    db.session.add(Publication(
        fichier=fichier,
        ecole_id=current_user.ecole_id, classe_id=cid, type=type_,
        titre=titre, contenu=contenu, echeance=jour))
    db.session.commit()
    return redirect(retour_cahier({"devoir": "devoirs", "cours": "cours", "annonce": "annonces"}[type_]))


@app.post("/supprimer/<int:pid>")
@roles("admin", "enseignant")
def supprimer(pid):
    pub = de_mon_ecole(Publication, pid)
    rubrique = {"devoir": "devoirs", "cours": "cours", "annonce": "annonces"}[pub.type]
    verifier_classe(pub.classe_id)
    disque = pub.fichier.stockage if pub.fichier else None
    db.session.delete(pub)
    db.session.commit()
    if disque and os.path.exists(os.path.join(DOSSIER, disque)):
        os.remove(os.path.join(DOSSIER, disque))
    return redirect(retour_cahier(rubrique))


@app.get("/fichier/<int:pid>")
@login_required
def telecharger(pid):
    pub, moi = de_mon_ecole(Publication, pid), current_user
    if (moi.role == "eleve" and not abonne(moi)) or (
            moi.role == "parent" and not enfants_actifs()):
        abort(403)
    if moi.role != "admin" and pub.classe_id and pub.classe_id not in ids_classes():
        abort(403)
    if not pub.fichier:
        abort(404)
    return send_from_directory(DOSSIER, pub.fichier.stockage,
                               as_attachment=True, download_name=pub.fichier.nom)


@app.errorhandler(413)
def trop_gros(_):
    return "Fichier trop volumineux (10 Mo maximum). Revenez en arrière.", 413


@app.post("/noter")
@roles("admin", "enseignant")
def noter():
    eleve = de_mon_ecole(User, request.form.get("eleve_id", type=int))
    note = request.form.get("note", type=float)
    if eleve.role != "eleve" or note is None or not 0 <= note <= 20:
        abort(400)
    verifier_classe(eleve.classe_id)
    db.session.add(Resultat(eleve_id=eleve.id, matiere=champ("matiere"), note=note))
    db.session.commit()
    return redirect(url_for("accueil", _anchor="resultats"))


def interlocuteurs():
    moi = current_user
    if moi.role == "enseignant":
        classes = {c.id for c in moi.classes}
        contacts = (User.query.options(joinedload(User.classe))
                    .filter_by(ecole_id=moi.ecole_id, role="eleve")
                    .order_by(User.nom).all())
        return contacts, classes
    classe = moi.classe_id
    contacts = (User.query.join(affectation, affectation.c.user_id == User.id)
                .filter(User.ecole_id == moi.ecole_id, User.role == "enseignant",
                        affectation.c.classe_id == classe)
                .order_by(User.nom).all()) if classe else []
    return contacts, {classe} if classe else set()


@app.route("/messagerie", methods=["GET", "POST"])
@roles("eleve", "enseignant")
def messagerie():
    contacts, classes = interlocuteurs()
    par_id = {u.id: u for u in contacts
              if current_user.role != "enseignant" or u.classe_id in classes}
    if request.method == "POST":
        destinataire = par_id.get(request.form.get("destinataire_id", type=int))
        contenu = request.form.get("contenu", "").strip()
        if destinataire is None:
            abort(403)
        if not contenu or len(contenu) > 4000:
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify(error="Le message doit contenir entre 1 et 4 000 caractères."), 400
            flash("Le message doit contenir entre 1 et 4 000 caractères.")
            return redirect(url_for("messagerie", avec=destinataire.id))
        db.session.add(Message(expediteur_id=current_user.id,
                               destinataire_id=destinataire.id, contenu=contenu))
        db.session.commit()
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify(ok=True)
        return redirect(url_for("messagerie", avec=destinataire.id))

    cible_id = request.args.get("avec", type=int)
    cible = par_id.get(cible_id) if cible_id else (contacts[0] if contacts else None)
    if cible_id and cible is None:
        abort(404)
    messages = []
    if cible:
        apres = request.args.get("after", 0, type=int)
        requete = Message.query.options(joinedload(Message.expediteur)).filter(db.or_(
            db.and_(Message.expediteur_id == current_user.id,
                    Message.destinataire_id == cible.id),
            db.and_(Message.expediteur_id == cible.id,
                    Message.destinataire_id == current_user.id)
        ))
        if apres:
            messages = requete.filter(Message.id > apres).order_by(Message.id).all()
        else:
            messages = requete.order_by(Message.id.desc()).limit(300).all()
            messages.reverse()
        a_lire = [m for m in messages if m.destinataire_id == current_user.id and not m.lu]
        for m in a_lire:
            m.lu = True
        if a_lire:
            db.session.commit()
        if request.args.get("format") == "json":
            return jsonify(messages=[{
                "id": m.id,
                "sender_id": m.expediteur_id,
                "sender_name": m.expediteur.nom,
                "content": m.contenu,
                "created_at": m.cree_le.strftime("%d/%m/%Y à %H:%M"),
                "iso_time": m.cree_le.isoformat(),
            } for m in messages])
    non_lus = dict(db.session.query(Message.expediteur_id, db.func.count(Message.id))
                   .filter(Message.destinataire_id == current_user.id, Message.lu.is_(False))
                   .group_by(Message.expediteur_id).all())
    return render_template("messagerie.html", contacts=contacts, cible=cible,
                           messages=messages, non_lus=non_lus)


@app.route("/messagerie/classe", methods=["GET", "POST"])
@roles("eleve", "enseignant")
def messagerie_classe():
    moi = current_user
    classes = (list(moi.classes) if moi.role == "enseignant" else
               [moi.classe] if moi.classe else [])
    classe_id = request.values.get("classe_id", type=int)
    classe = next((c for c in classes if c.id == classe_id), None) if classe_id else (
        classes[0] if classes else None)
    if classe_id and classe is None:
        abort(403)
    if classe is None:
        return render_template("messagerie_classe.html", classes=classes,
                               classe=None, participants=[], messages=[])

    if request.method == "POST":
        contenu = request.form.get("contenu", "").strip()
        if not contenu or len(contenu) > 4000:
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify(error="Le message doit contenir entre 1 et 4 000 caractères."), 400
            flash("Le message doit contenir entre 1 et 4 000 caractères.")
            return redirect(url_for("messagerie_classe", classe_id=classe.id))
        db.session.add(MessageClasse(classe_id=classe.id, expediteur_id=moi.id,
                                     contenu=contenu))
        db.session.commit()
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify(ok=True)
        return redirect(url_for("messagerie_classe", classe_id=classe.id))

    participants = User.query.filter_by(ecole_id=moi.ecole_id, role="eleve",
                                        classe_id=classe.id).order_by(User.nom).all()
    professeurs = (User.query.join(affectation, affectation.c.user_id == User.id)
                   .filter(User.ecole_id == moi.ecole_id, User.role == "enseignant",
                           affectation.c.classe_id == classe.id)
                   .order_by(User.nom).all())
    participants = professeurs + participants
    apres = request.args.get("after", 0, type=int)
    requete = MessageClasse.query.options(joinedload(MessageClasse.expediteur)).filter_by(
        classe_id=classe.id)
    if apres:
        messages = requete.filter(MessageClasse.id > apres).order_by(MessageClasse.id).all()
    else:
        messages = requete.order_by(MessageClasse.id.desc()).limit(300).all()
        messages.reverse()
    if request.args.get("format") == "json":
        return jsonify(messages=[{
            "id": m.id,
            "sender_id": m.expediteur_id,
            "sender_name": m.expediteur.nom,
            "content": m.contenu,
            "created_at": m.cree_le.strftime("%d/%m/%Y à %H:%M"),
            "iso_time": m.cree_le.isoformat(),
        } for m in messages])
    return render_template("messagerie_classe.html", classes=classes,
                           classe=classe, participants=participants, messages=messages)


STATUTS_PRESENCE = {"present", "absent", "retard", "justifie"}


@app.route("/presence", methods=["GET", "POST"])
@roles("admin", "enseignant", "eleve", "parent")
def presence():
    moi = current_user
    gestion = moi.role in ("admin", "enseignant")
    classes = (Classe.query.filter_by(ecole_id=moi.ecole_id).order_by(Classe.nom).all()
               if moi.role == "admin" else list(moi.classes) if moi.role == "enseignant" else [])
    eleves = []

    if request.method == "POST":
        if not gestion:
            abort(403)
        classe_id = request.form.get("classe_id", type=int)
        classe = next((c for c in classes if c.id == classe_id), None)
        if classe is None:
            abort(403)
        try:
            jour = date.fromisoformat(champ("jour"))
        except ValueError:
            abort(400)
        if jour > date.today():
            abort(400)
        eleves = User.query.filter_by(ecole_id=moi.ecole_id, role="eleve",
                                      classe_id=classe.id).order_by(User.nom).all()
        for e in eleves:
            statut = request.form.get(f"statut_{e.id}", "")
            if statut not in STATUTS_PRESENCE:
                abort(400)
            entree = Presence.query.filter_by(eleve_id=e.id, jour=jour).first()
            if entree is None:
                entree = Presence(eleve_id=e.id, classe_id=classe.id,
                                  enseignant_id=moi.id, jour=jour, statut=statut)
                db.session.add(entree)
            else:
                entree.classe_id = classe.id
                entree.enseignant_id = moi.id
                entree.statut = statut
            entree.note = request.form.get(f"note_{e.id}", "").strip()[:240]
        db.session.commit()
        flash(f"Présences enregistrées pour le {jour.strftime('%d/%m/%Y')}.")
        return redirect(url_for("presence", classe_id=classe.id, jour=jour.isoformat()))

    try:
        jour = date.fromisoformat(request.args.get("jour", date.today().isoformat()))
    except ValueError:
        jour = date.today()
    classe_id = request.args.get("classe_id", type=int)
    classe = next((c for c in classes if c.id == classe_id), None) if classe_id else (classes[0] if classes else None)
    enregistrements = {}
    if gestion:
        if classe:
            eleves = User.query.filter_by(ecole_id=moi.ecole_id, role="eleve",
                                          classe_id=classe.id).order_by(User.nom).all()
            enregistrements = {p.eleve_id: p for p in Presence.query.filter_by(
                classe_id=classe.id, jour=jour).all()}
    else:
        eleves = [moi] if moi.role == "eleve" else sorted(moi.enfants, key=lambda e: e.nom.lower())
        enregistrements = {}
    if gestion and classe:
        enregistrements = {p.eleve_id: p for p in Presence.query.filter_by(
            classe_id=classe.id, jour=jour).all()}
        historique = Presence.query.options(joinedload(Presence.eleve)).filter_by(classe_id=classe.id).order_by(
            Presence.jour.desc(), Presence.id.desc()).limit(40).all()
    else:
        historique = (Presence.query.options(joinedload(Presence.classe))
                      .filter(Presence.eleve_id.in_([e.id for e in eleves]))
                      .order_by(Presence.jour.desc(), Presence.id.desc()).limit(60).all())
    return render_template("presence.html", classes=classes, classe=classe, jour=jour,
                           eleves=eleves, enregistrements=enregistrements,
                           historique=historique, statuts=STATUTS_PRESENCE)


@app.route("/gestion", methods=["GET", "POST"])
@roles("admin")
def gestion():
    ecole = current_user.ecole_id
    if request.method == "POST":
        action = champ("action")
        if action in ("valider", "refuser"):
            demande_id = request.form.get("demande_id", type=int)
            d = db.session.get(DemandePaiement, demande_id) if demande_id else None
            if d is None or d.statut != "en attente":
                abort(404)
            eleve = de_mon_ecole(User, d.eleve_id)
            if action == "valider":
                activer(eleve, d.formule, d.reference)
            d.statut = "validée" if action == "valider" else "refusée"
        elif action == "reinit":
            u = de_mon_ecole(User, request.form.get("user_id", type=int))
            mdp = request.form.get("mdp", "")
            if u.role == "admin" or len(mdp) < 8:
                abort(400)
            u.mdp = generate_password_hash(mdp)
        elif action in ("affecter", "lier"):
            u = de_mon_ecole(User, request.form.get("user_id", type=int))
            if action == "affecter":
                cible = de_mon_ecole(Classe, request.form.get("cible_id", type=int))
                liste, attendu = u.classes, "enseignant"
            else:
                cible = de_mon_ecole(User, request.form.get("cible_id", type=int))
                liste, attendu = u.enfants, "parent"
                if cible.role != "eleve":
                    abort(400)
            if u.role != attendu:
                abort(400)
            if cible not in liste:
                liste.append(cible)
        elif action == "abonner":
            eleve = de_mon_ecole(User, request.form.get("user_id", type=int))
            formule = champ("formule")
            if eleve.role != "eleve" or formule not in TARIFS:
                abort(400)
            activer(eleve, formule, request.form.get("reference", "").strip())
        elif action == "classe":
            db.session.add(Classe(ecole_id=ecole, nom=champ("nom")))
        else:
            role, ident = champ("role"), champ("identifiant").lower()
            mdp = request.form.get("mdp", "")
            cid = request.form.get("classe_id", type=int)
            if role not in ("enseignant", "eleve", "parent"):
                abort(400)
            if cid:
                de_mon_ecole(Classe, cid)
            if User.query.filter_by(identifiant=ident).first():
                flash("Cet identifiant est déjà pris.")
            elif len(mdp) < 8 or (role == "eleve" and not cid):
                flash("Mot de passe de 8 caractères minimum, et une classe pour un élève.")
            else:
                db.session.add(User(
                    ecole_id=ecole, classe_id=cid if role == "eleve" else None,
                    nom=champ("nom"), identifiant=ident, role=role,
                    mdp=generate_password_hash(mdp)))
        db.session.commit()
        rubrique = "paiements" if action in ("valider", "refuser", "abonner") else (
            "classes" if action == "classe" else "comptes")
        return redirect(url_for("gestion", _anchor=rubrique))
    users = (User.query.filter_by(ecole_id=ecole).options(
        joinedload(User.classe), selectinload(User.classes), selectinload(User.enfants))
        .order_by(User.nom).all())
    eleve_ids = [u.id for u in users if u.role == "eleve"]
    return render_template(
        "gestion.html",
        code=db.session.get(Ecole, ecole).code,
        demandes=DemandePaiement.query.options(joinedload(DemandePaiement.eleve)).join(User).filter(
            User.ecole_id == ecole, DemandePaiement.statut == "en attente").all(),
        fins=fins_abonnements(eleve_ids),
        tarifs=TARIFS,
        classes=Classe.query.filter_by(ecole_id=ecole).all(),
        users=users)


@app.route("/profil", methods=["GET", "POST"])
@login_required
def profil():
    if request.method == "POST":
        nouveau = request.form.get("nouveau", "")
        if not check_password_hash(current_user.mdp, request.form.get("actuel", "")):
            flash("Mot de passe actuel incorrect.")
        elif len(nouveau) < 8 or nouveau != request.form.get("confirmation"):
            flash("8 caractères minimum, et les deux saisies doivent être identiques.")
        else:
            current_user.mdp = generate_password_hash(nouveau)
            db.session.commit()
            flash("Mot de passe modifié.")
        return redirect(url_for("profil"))
    return render_template("profil.html")


@app.route("/paiement", methods=["GET", "POST"])
@roles("eleve", "parent")
def paiement():
    eleves = [current_user] if current_user.role == "eleve" else current_user.enfants
    operateurs = ["M-Pesa", "Airtel Money", "Orange Money"]
    if request.method == "POST":
        eid = request.form.get("eleve_id", type=int)
        formule, op = champ("formule"), champ("operateur")
        if eid not in [e.id for e in eleves] or formule not in TARIFS or op not in operateurs:
            abort(400)
        ref = champ("reference")[:80]
        if DemandePaiement.query.filter(DemandePaiement.reference == ref,
                                        DemandePaiement.statut != "refusée").first():
            flash("Cette référence a déjà été envoyée.")
        else:
            db.session.add(DemandePaiement(eleve_id=eid, formule=formule, operateur=op,
                                           telephone=champ("telephone")[:30], reference=ref))
            db.session.commit()
            flash("Demande envoyée à la direction.")
        return redirect(url_for("paiement"))
    return render_template(
        "paiement.html", eleves=eleves, tarifs=TARIFS, operateurs=operateurs,
        demandes=DemandePaiement.query.options(joinedload(DemandePaiement.eleve)).filter(
            DemandePaiement.eleve_id.in_([e.id for e in eleves])).all())


def nouvelle_ecole(nom, code, identifiant, mdp, role="admin"):
    ecole = Ecole(nom=nom, code=code)
    db.session.add(ecole)
    db.session.flush()
    ecole.code = code or f"ECOLE-{ecole.id}"
    db.session.add(User(ecole_id=ecole.id, nom="Direction" if role == "admin" else "Éditeur",
                        role=role, identifiant=identifiant.lower(),
                        mdp=generate_password_hash(mdp)))
    db.session.commit()
    return ecole


@app.route("/editeur", methods=["GET", "POST"])
@roles("editeur")
def editeur():
    mois = date.today().strftime("%Y-%m")

    def actifs(e):
        return db.session.query(Abonnement.eleve_id).join(User, User.id == Abonnement.eleve_id).filter(
            User.ecole_id == e.id, Abonnement.fin > date.today()).distinct().count()

    if request.method == "POST":
        if champ("action") == "creer":
            code, ident, mdp = champ("code").upper(), champ("identifiant").lower(), champ("mdp")
            if (len(mdp) < 8 or Ecole.query.filter_by(code=code).first()
                    or User.query.filter_by(identifiant=ident).first()):
                flash("Code ou identifiant déjà pris, ou mot de passe trop court.")
            else:
                nouvelle_ecole(champ("nom"), code, ident, mdp)
        else:
            ecole_id = request.form.get("ecole_id", type=int)
            e = db.session.get(Ecole, ecole_id) if ecole_id else None
            if e is None:
                abort(404)
            if not Redevance.query.filter_by(ecole_id=e.id, mois=mois).first():
                db.session.add(Redevance(ecole_id=e.id, mois=mois, montant=actifs(e) * TARIFS["mensuel"][0]))
                db.session.commit()
        return redirect(url_for("editeur"))
    ecoles = Ecole.query.filter(Ecole.code != "MYKELASI").all()
    comptes_actifs = dict(db.session.query(User.ecole_id, db.func.count(db.func.distinct(Abonnement.eleve_id)))
                          .join(Abonnement, Abonnement.eleve_id == User.id)
                          .filter(Abonnement.fin > date.today())
                          .group_by(User.ecole_id).all())
    reglees = {r.ecole_id for r in Redevance.query.filter_by(mois=mois).all()}
    lignes = [{"ecole": e, "actifs": comptes_actifs.get(e.id, 0),
               "du": comptes_actifs.get(e.id, 0) * TARIFS["mensuel"][0],
               "regle": e.id in reglees} for e in ecoles]
    return render_template("editeur.html", lignes=lignes)


@app.cli.command("creer-editeur")
@click.argument("identifiant")
@click.password_option()
def creer_editeur(identifiant, password):
    """Crée le compte de l'éditeur MyKELASI (code école : MYKELASI)."""
    nouvelle_ecole("MyKELASI", "MYKELASI", identifiant, password, "editeur")
    click.echo("Compte éditeur créé. Code : MYKELASI")


@app.cli.command("creer-ecole")
@click.argument("nom")
@click.argument("identifiant")
@click.password_option()
def creer_ecole(nom, identifiant, password):
    """Crée une école et son compte directeur."""
    ecole = nouvelle_ecole(nom, None, identifiant, password)
    click.echo(f"École créée. Code : {ecole.code}")


def creer_comptes_demo():
    """École de démonstration : créée seulement si les mots de passe sont fournis."""
    ancienne = Ecole.query.filter_by(code="ECOLE-DEMO").first()
    if ancienne and not Ecole.query.filter_by(code="ECOLE-1").first():
        ancienne.code = "ECOLE-1"
        db.session.commit()
    mdps = {role: os.environ.get(f"DEMO_MDP_{role.upper()}")
            for role in ("enseignant", "eleve", "parent")}
    if not all(mdps.values()) or User.query.filter(
            User.identifiant.in_([f"{role}.demo" for role in mdps])).first():
        return
    ecole = Ecole.query.filter_by(code="ECOLE-1").first()
    if ecole is None:
        ecole = Ecole(nom="École Démo", code="ECOLE-1")
        db.session.add(ecole)
        db.session.flush()
    classe = Classe(ecole_id=ecole.id, nom="Classe Démo")
    db.session.add(classe)
    noms = {"enseignant": "Enseignant Démo", "eleve": "Élève Démo", "parent": "Parent Démo"}
    comptes = {role: User(ecole_id=ecole.id, nom=noms[role], role=role,
                          identifiant=f"{role}.demo", mdp=generate_password_hash(mdp))
               for role, mdp in mdps.items()}
    comptes["eleve"].classe = classe
    comptes["enseignant"].classes.append(classe)
    comptes["parent"].enfants.append(comptes["eleve"])
    db.session.add_all(comptes.values())
    db.session.flush()
    # abonnement offert, sinon l'élève et le parent sont bloqués sur la page de paiement
    db.session.add(Abonnement(eleve_id=comptes["eleve"].id, formule="annuel", montant=0,
                              paye_le=date.today(), fin=ajouter_mois(date.today(), 12),
                              reference="DEMO"))
    db.session.commit()


with app.app_context():
    creer_comptes_demo()
