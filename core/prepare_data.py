# -*- coding: utf-8 -*-
import io
import os
import numpy as np
import pandas as pd
import streamlit as st

from core.constants import MP_KW, MPLAN_KW

# ──────────────────────────────────────────────
# Utilitaires basiques
# ──────────────────────────────────────────────

@st.cache_data(show_spinner=False, ttl=300)
def _lire_date_github():
    """Lit date.txt directement depuis le dépôt GitHub configuré.

    PROTECTION ANTI-GEL (seul ajout de ce fichier) : si le jeton GitHub
    est invalide/expiré, un appel réseau sans protection peut bloquer
    l'application (tourne indéfiniment, sans message d'erreur visible)
    car Streamlit relance ce code à chaque interaction. Trois garde-fous :
      1. cache 300 s : au plus un appel réseau toutes les 5 minutes ;
      2. drapeau de session : après un premier échec, plus aucune
         tentative n'est faite pendant la session en cours ;
      3. try/except large : aucune exception ne remonte à l'interface.
    """
    if st.session_state.get("_github_date_indisponible"):
        return None, "GitHub désactivé pour cette session (échec précédent)"
    try:
        from core.github_publish import download_file, is_configured
        if not is_configured():
            st.session_state["_github_date_indisponible"] = True
            return None, "GitHub non configuré"
        contenu, err = download_file("date.txt")
        if contenu:
            valeur = contenu.decode("utf-8").strip()
            if valeur:
                return valeur, "GitHub"
        st.session_state["_github_date_indisponible"] = True
        return None, err or "date.txt absent du dépôt"
    except Exception as e:
        st.session_state["_github_date_indisponible"] = True
        return None, f"lecture GitHub impossible : {e}"


def get_date_from_file() -> str:
    """Date de l'extraction courante. Tente d'abord GitHub (protégé par
    _lire_date_github ci-dessus), puis le disque local, puis la date du
    jour — comportement de secours identique à l'original."""
    date_gh, _source = _lire_date_github()
    if date_gh:
        return date_gh
    if os.path.exists("date.txt"):
        try:
            with open("date.txt", "r", encoding="utf-8") as f:
                valeur = f.read().strip()
                if valeur:
                    return valeur
        except Exception:
            pass
    return pd.Timestamp.today().strftime("%d/%m/%Y")


def contient_mot(t, lm) -> bool:
    t = str(t)
    return any(m in t for l in lm for m in l.split())


def cat_age(a) -> str:
    if pd.isna(a):
        return "Inconnu"
    if a <= 1:
        return "<1 mois"
    elif a >= 3:
        return ">3 mois"
    return "1 mois < <3 mois"


def excr(df: pd.DataFrame) -> pd.DataFrame:
    if "Poste travail princ." in df.columns:
        return df[
            ~df["Poste travail princ."].astype(str).str.contains(
                "cresseur", case=False, na=False
            )
        ].copy()
    return df


# ──────────────────────────────────────────────
# Lecture Excel robuste
# ──────────────────────────────────────────────

def read_excel_safe(bytes_data: bytes) -> pd.DataFrame:
    """Lit un fichier Excel en détectant automatiquement le vrai format."""
    bio = io.BytesIO(bytes_data)
    header = bytes_data[:8]

    if header[:4] in (b'PK\x03\x04', b'PK\x05\x06'):
        for engine in ['openpyxl', 'calamine']:
            try:
                return pd.read_excel(bio, engine=engine)
            except Exception:
                bio.seek(0)
                continue

    if header == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
        for engine in ['xlrd', 'calamine']:
            try:
                return pd.read_excel(bio, engine=engine)
            except Exception:
                bio.seek(0)
                continue

    for engine in ['openpyxl', 'xlrd', 'calamine']:
        try:
            bio.seek(0)
            return pd.read_excel(bio, engine=engine)
        except Exception:
            continue

    raise ValueError(
        "Format de fichier non reconnu. Le fichier n'est ni un .xlsx ni un .xls valide.\n"
        "Vérifiez que le fichier n'est pas corrompu ou protégé par mot de passe."
    )


# ──────────────────────────────────────────────
# Préparation des données
# ──────────────────────────────────────────────

# Colonnes jamais utilisées par l'application : supprimées dès la lecture
# pour limiter la mémoire (limite d'environ 1 Go sur Streamlit Cloud).
COLONNES_INUTILES_OT = ["Centre de coûts", "Centre de profit", "Élément d'OTP", "Révision", "Poste d'entretien"]
COLONNES_INUTILES_AVIS = ["Créé à", "Date de l'avis", "Heure de l'avis", "Modifié par", "Date de modification",
                          "Heure modification", "Heure début souhaitée", "Heure de clôture", "Centre de coûts"]


# cache_resource : les tableaux sont gardés UNE seule fois en mémoire et
# partagés, sans copie à chaque affichage (cache_data recopiait ~500 Mo).
# ── Fichiers de données : 2 fichiers OT + 2 fichiers AVIS (SF01 / SF02) ──
# Les anciens fichiers uniques ot.xlsx / avis.xlsx restent lus tant que la
# paire SF01 + SF02 n'est pas complète (compatibilité avec l'existant).
FICHIERS_OT = ("ot_sf01.xlsx", "ot_sf02.xlsx")
FICHIERS_AVIS = ("avis_sf01.xlsx", "avis_sf02.xlsx")
FICHIER_OT_UNIQUE = "ot.xlsx"
FICHIER_AVIS_UNIQUE = "avis.xlsx"


def _trouver(nom_attendu):
    """Chemin réel du fichier attendu (ex. ot_sf01.xlsx). Accepte aussi les
    variantes de nom : espace ou tiret au lieu de « _ », sf1 au lieu de
    sf01, majuscules (ex. « ot sf1.xlsx », « AVIS SF02.xlsx »)."""
    if os.path.exists(nom_attendu):
        return nom_attendu
    import re
    m = re.match(r"(ot|avis)_sf0?([12])\.xlsx$", nom_attendu)
    if not m:
        return None
    motif = re.compile(r"^%s[ _-]*sf0?%s\.xlsx$" % (m.group(1), m.group(2)), re.IGNORECASE)
    for f in sorted(os.listdir(".")):
        if motif.match(f.strip()) and os.path.isfile(f):
            return f
    return None


def _lire_groupe(fichiers, fichier_unique):
    """Contenu des fichiers SF01 + SF02 s'ils existent tous les deux,
    sinon de l'ancien fichier unique. Retourne un tuple de bytes, ou None."""
    trouves = [_trouver(f) for f in fichiers]
    if all(trouves):
        chemins = trouves
    elif os.path.exists(fichier_unique):
        chemins = (fichier_unique,)
    else:
        return None
    contenus = []
    for chemin in chemins:
        with open(chemin, "rb") as f:
            contenus.append(f.read())
    return tuple(contenus)


def lire_fichiers_donnees():
    """(ot_bytes, av_bytes) pour prepare_data : chacun est un tuple de
    bytes (SF01, SF02) ou (fichier unique,), ou None si absent."""
    return (_lire_groupe(FICHIERS_OT, FICHIER_OT_UNIQUE),
            _lire_groupe(FICHIERS_AVIS, FICHIER_AVIS_UNIQUE))


def sources_donnees():
    """Noms des fichiers réellement utilisés (pour affichage)."""
    def _src(fichiers, unique):
        trouves = [_trouver(f) for f in fichiers]
        if all(trouves):
            return trouves
        return [unique] if os.path.exists(unique) else []
    return _src(FICHIERS_OT, FICHIER_OT_UNIQUE) + _src(FICHIERS_AVIS, FICHIER_AVIS_UNIQUE)


def read_excel_multi(donnees) -> pd.DataFrame:
    """Lit un fichier (bytes) ou plusieurs (tuple/list de bytes) et les
    empile. Les lignes strictement identiques présentes dans deux
    fichiers ne sont gardées qu'une fois."""
    if isinstance(donnees, (bytes, bytearray)):
        return read_excel_safe(bytes(donnees))
    morceaux = [read_excel_safe(b) for b in donnees if b]
    if not morceaux:
        raise ValueError("Aucun fichier de données fourni.")
    if len(morceaux) == 1:
        return morceaux[0]
    for m in morceaux:
        m.columns = [str(c).strip() for c in m.columns]
    df = pd.concat(morceaux, ignore_index=True, sort=False)
    return df.drop_duplicates().reset_index(drop=True)


@st.cache_resource(show_spinner=False, max_entries=1)
def prepare_data(ot_bytes, av_bytes, date_str: str):
    """ot_bytes / av_bytes : bytes d'un fichier, ou tuple de bytes
    (ex. OT SF01 + OT SF02), empilés avant tout traitement."""
    raw_ot = read_excel_multi(ot_bytes)
    raw_av = read_excel_multi(av_bytes)
    raw_ot = excr(raw_ot)
    raw_av = excr(raw_av)
    raw_ot = raw_ot.drop(columns=[c for c in COLONNES_INUTILES_OT if c in raw_ot.columns])
    raw_av = raw_av.drop(columns=[c for c in COLONNES_INUTILES_AVIS if c in raw_av.columns])

    for c in ["Créé le", "Date de début planifiée", "Date de clôture", "Début réel", "Fin réelle"]:
        if c in raw_ot.columns:
            raw_ot[c] = pd.to_datetime(raw_ot[c], errors="coerce")
    for c in ["Créé le", "Début souhaité", "Date de la clôture"]:
        if c in raw_av.columns:
            raw_av[c] = pd.to_datetime(raw_av[c], errors="coerce")

    # CORRIGÉ (bug identifié) : now_ts utilisait pd.Timestamp.today() et
    # ignorait TOTALEMENT date_str, quel que soit son contenu. Corrigé
    # pour utiliser réellement date_str, avec un format jj/mm/aaaa
    # EXPLICITE (dayfirst) — sans cela, pandas peut interpréter une date
    # ambiguë comme "05/09/2026" en mois/jour (5 septembre lu comme
    # "9 mai"), faussant tous les calculs d'âge en aval.
    try:
        now_ts = pd.to_datetime(date_str, format="%d/%m/%Y")
    except Exception:
        try:
            now_ts = pd.to_datetime(date_str, dayfirst=True)
        except Exception:
            now_ts = pd.Timestamp.today()
    # NOTE : pas de copie "df_toutes_dates" ici — inutile. La valeur "df"
    # retournée par cette fonction EST déjà la version complète, sans
    # aucun filtre de date (le filtre de période est appliqué plus tard,
    # dans app.py, uniquement sur la copie destinée aux autres KPI).
    # app.py réutilise directement ce "df" (sous le nom df_full) comme
    # df_toutes_dates lors de l'appel à calc_kpis().
    df = raw_ot
    del raw_ot

    df["Backlog preparation"] = np.where(
        df["Statut utilisateur"].apply(lambda x: contient_mot(x, MP_KW)),
        "CARACTERISE", "NON CARACTERISE"
    )
    df["Backlog planification"] = np.where(
        df["Statut utilisateur"].apply(lambda x: contient_mot(x, MPLAN_KW)),
        "CARACTERISE", "NON CARACTERISE"
    )
    df["Type Carac Prep"] = df["Statut utilisateur"].apply(
        lambda x: next((kw.split()[0] for kw in MP_KW if kw in str(x)), "NON CARACTERISE")
    )
    df["Type Carac Plan"] = df["Statut utilisateur"].apply(
        lambda x: next((kw.split()[0] for kw in MPLAN_KW if kw in str(x)), "NON CARACTERISE")
    )

    for dc, am, ac in [
        ('Créé le', "amp", "ap"),
        ('Date de début planifiée', "amlp", "alp"),
        ('Date de début planifiée', "amex", "aex"),
    ]:
        if dc in df.columns:
            df[am] = (
                (now_ts.year - df[dc].dt.year) * 12
                + (now_ts.month - df[dc].dt.month)
            ).round(2)
            df[ac] = df[am].apply(cat_age)
        else:
            df[am] = np.nan
            df[ac] = "Inconnu"

    df["OT CONFIME"] = np.where(
        df["Statut système"].str.contains("CLOT|TCLO", na=False)
        & df["Statut système"].str.contains("CONF", na=False),
        "OUI", "NON"
    )

    df["Contient SOPL"] = (
        df["Statut utilisateur"].str.contains("SOPL", na=False).map({True: 1, False: 0})
    )
    df["OT LANC ESTIME"] = np.where(df["Total coûts budgétés"].fillna(0) == 0, "NON", "OUI")
    df["OT_COR_EGAL"] = np.where(
        (df["Total coûts budgétés"].fillna(0) - df["Total coûts réels"].fillna(0)) == 0,
        "OUI", "NON"
    )
    df["_tw_num"] = pd.to_numeric(
        df.get("Type de travail", pd.Series(dtype=float)), errors="coerce"
    )

    if "Statut système" in df.columns:
        df["Statut OT"] = (
            df["Statut système"].fillna("").astype(str).str.strip().str.split().str[0]
        )

    avf = raw_av[
        (raw_av["Ordre"].isna() | (raw_av["Ordre"].astype(str).str.strip() == ""))
        & raw_av["Type d'avis"].isin(["ZU", "Z4", "ZR", "ZP"])
    ].copy()

    # ── avf_approve : population pour AVIS APPROUVE / Taux d'approbation
    # des Avis — spec §20. Logique distincte de avf :
    #   • Statut système ne contient PAS "ACLO" (insensible à la casse)
    #   • Type d'avis n'est PAS ZU, Z4, ZR, ZP (exclusion — inverse de avf)
    # avf est conservé intact pour ne pas casser les autres usages.
    _types_exclus = {"ZU", "Z4", "ZR", "ZP"}
    avf_approve = raw_av[
        ~raw_av["Statut système"].fillna("").astype(str).str.contains("ACLO", case=False, na=False)
        & ~raw_av["Type d'avis"].fillna("").astype(str).str.strip().str.upper().isin(_types_exclus)
    ].copy()

    apm = sorted(
        df[
            df["Poste travail princ."].astype(str).str.startswith(("SF1", "SF2"), na=False)
        ]["Poste travail princ."].dropna().unique().tolist()
    )

    # AJOUTÉ : avis complet (non restreint aux types ZU/Z4/ZR/ZP), destiné
    # aux usages autres que le Taux d'approbation des Avis — notamment le
    # suivi HSE, qui a besoin des types ZI (Inspection) et ZH (HSE),
    # structurellement absents de "avf" ci-dessus.
    avis_complet = raw_av

    return df, avf, apm, now_ts, avis_complet, avf_approve
