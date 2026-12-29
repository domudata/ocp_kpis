# -*- coding: utf-8 -*-
import pandas as pd
import streamlit as st

from core.constants import LOWER_BETTER


def get_previous_card_values(hist_df: pd.DataFrame) -> dict:
    """
    Recupere les valeurs de la periode PRECEDENTE (avant-derniere date
    enregistree) pour les 4 cartes SF1/SF2 Performance/Qualite.

    hist_df schema reel (depuis core/historique.py) :
        colonnes = Date, Poste de travail, <KPI...>, Score Performance
                   OU Score Qualite, _section ("perf"|"qual"), Date_parsed
    """
    prev = {
        "Performance Maroc Chimie": None, "Qualité Maroc Chimie": None,
        "Performance Feed": None, "Qualité Feed": None,
    }
    if hist_df is None or hist_df.empty or "Date_parsed" not in hist_df.columns:
        return prev

    try:
        dates_parsed = sorted(hist_df["Date_parsed"].dropna().unique())
        if len(dates_parsed) < 2:
            return prev  # une seule date -> pas de comparaison possible

        # Méthode 1/0 sur la ligne Total : on reprend les scores des cartes
        # enregistrés pour la date précédente (section « CARTES TOTAL »).
        # Pas de moyenne des postes. Si la date précédente a été
        # enregistrée avant cette règle, pas de comparaison (valeur None).
        prev_date = dates_parsed[-2]
        noms = hist_df.loc[hist_df["Date_parsed"] == prev_date, "Date"].dropna().unique()
        cartes = hist_df.attrs.get("cartes", {}) or {}
        for nom in noms:
            for k, v in (cartes.get(nom) or {}).items():
                if k in prev:
                    prev[k] = v
    except Exception:
        pass

    return prev


def format_card_variation(current, previous):
    if current is None or previous is None:
        return '<div class="cd">→ —</div>'
    diff = current - previous
    if abs(diff) < 0.05:
        return '<div class="cd">→ 0.0 %</div>'
    arrow = "↑" if diff > 0 else "↓"
    color = "#059669" if diff > 0 else "#dc2626"
    return '<div class="cd" style="color:%s">%s %.1f %%</div>' % (color, arrow, abs(diff))


def render_cards(total_ot, avg_p_score, avg_q_score,
                  total_ano, sf1_p, sf1_q, sf2_p, sf2_q,
                  prev_values: dict) -> None:

    var_p1 = format_card_variation(sf1_p, prev_values.get("Performance Maroc Chimie"))
    var_q1 = format_card_variation(sf1_q, prev_values.get("Qualité Maroc Chimie"))
    var_p2 = format_card_variation(sf2_p, prev_values.get("Performance Feed"))
    var_q2 = format_card_variation(sf2_q, prev_values.get("Qualité Feed"))

    sf1_p_str = f"{sf1_p:.1f}%" if sf1_p is not None else "---"
    sf1_q_str = f"{sf1_q:.1f}%" if sf1_q is not None else "---"
    sf2_p_str = f"{sf2_p:.1f}%" if sf2_p is not None else "---"
    sf2_q_str = f"{sf2_q:.1f}%" if sf2_q is not None else "---"

    # 4 cartes sur une seule ligne (Maroc Chimie & Feed)
    st.markdown(
        '<div class="cr">'
        '<div class="cc c5"><div class="cv">%s</div>%s<div class="cl">Performance Maroc Chimie</div></div>'
        '<div class="cc c6"><div class="cv">%s</div>%s<div class="cl">Qualite Maroc Chimie</div></div>'
        '<div class="cc c7"><div class="cv">%s</div>%s<div class="cl">Performance Feed</div></div>'
        '<div class="cc c8"><div class="cv">%s</div>%s<div class="cl">Qualite Feed</div></div>'
        '</div>' % (
            sf1_p_str, var_p1, sf1_q_str, var_q1,
            sf2_p_str, var_p2, sf2_q_str, var_q2,
        ),
        unsafe_allow_html=True,
    )
