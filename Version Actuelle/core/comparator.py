"""
Moteur de comparaison déterministe — JAMAIS de LLM ici.
Calcule la concordance entre les données Excel et les sources web.

Règle CONFORME :
  - Au moins MIN_SOURCES_CONFORME sources confirment la valeur Excel
  - Pappers et Infogreffe ont priorité dans le décompte
  - Un champ vide (None) ne compte pas comme confirmation

Verdict par champ :
✅ CORRECTE    — au moins 2 sources confirment
  ⚠️ À CORRIGER  — 0 ou 1 source confirme (écart détecté)
  ❓ NON TROUVÉ  — aucune source n'a retourné de données
"""

from typing import Any
from rapidfuzz import fuzz

try:
    from config import SIMILARITY_THRESHOLD, MIN_SOURCES_CONFORME
except ImportError:
    SIMILARITY_THRESHOLD = 85
    MIN_SOURCES_CONFORME = 2

from core.normalizer import (
    normalize_text, normalize_siren, normalize_siret,
    normalize_adresse, normalize_statut, normalize_forme_juridique,
    normalize_date
)

# Sources prioritaires pour le décompte
PRIORITY_SOURCES = {"Infogreffe", "Pappers"}


def compare_text_similarity(a: str | None, b: str | None, threshold: int = SIMILARITY_THRESHOLD) -> bool:
    """Compare deux textes avec similarité (rapidfuzz). Retourne True si similaires."""
    if a is None or b is None:
        return False
    return fuzz.token_sort_ratio(a, b) >= threshold


def compare_exact(a: str | None, b: str | None) -> bool:
    """Compare deux valeurs exactement (après normalisation)."""
    return a is not None and b is not None and a == b


def compare_field(excel_val: str | None, source_val: str | None, field_type: str) -> bool:
    """
    Compare une valeur Excel avec une valeur source selon le type de champ.
    field_type: 'siren' | 'siret' | 'text' | 'adresse' | 'statut' | 'forme'
    """
    if excel_val is None or source_val is None:
        return False

    if field_type == "siren":
        return compare_exact(normalize_siren(excel_val), normalize_siren(source_val))

    if field_type == "siret":
        return compare_exact(normalize_siret(excel_val), normalize_siret(source_val))

    if field_type == "statut":
        return compare_exact(normalize_statut(excel_val), normalize_statut(source_val))

    if field_type == "forme":
        return compare_exact(
            normalize_forme_juridique(excel_val),
            normalize_forme_juridique(source_val)
        )

    if field_type == "adresse":
        norm_excel = normalize_adresse(excel_val)
        norm_source = normalize_adresse(source_val)
        return compare_text_similarity(norm_excel, norm_source, threshold=75)

    if field_type == "code_ape":
        # Normalize: strip dots, spaces, case → "62.01Z" == "6201Z"
        import re as _re
        a = _re.sub(r"[\s.\-]", "", str(excel_val).upper())
        b = _re.sub(r"[\s.\-]", "", str(source_val).upper())
        return a == b

    if field_type == "date":
        norm_a = normalize_date(excel_val)
        norm_b = normalize_date(source_val)
        if norm_a and norm_b:
            return norm_a == norm_b
        return False

    # Default: texte général (raison sociale etc.)
    norm_excel = normalize_text(excel_val)
    norm_source = normalize_text(source_val)
    return compare_text_similarity(norm_excel, norm_source, threshold=SIMILARITY_THRESHOLD)


def get_verdict(confirmations: int, total_with_data: int, nb_ecarts: int = 0) -> str:
    """Retourne le verdict global selon le nombre de confirmations et les écarts."""
    if total_with_data == 0:
        return "NON TROUVÉ"
    if confirmations >= MIN_SOURCES_CONFORME:
        return "CORRECTE"
    if nb_ecarts > 0:
        return "À CORRIGER"
    if confirmations > 0 and nb_ecarts == 0:
        return "CORRECTE"
    return "NON TROUVÉ"


def compare_company(excel_row: dict, source_results: list[dict]) -> dict:
    """
    Compare une ligne Excel avec les résultats de toutes les sources.

    Args:
        excel_row: {
            'raison_sociale': str, 'siren': str, 'siret': str,
            'adresse': str, 'statut': str, 'forme_juridique': str
        }
        source_results: liste de dicts normalisés (un par source)

    Returns:
        {
            'fields': {champ: {verdict, confirmations, ecarts, valeur_excel, valeurs_sources}},
            'verdict_global': str,
            'commentaire': str,
            'sources_confirmantes': list[str],
            'sources_en_ecart': list[str],
        }
    """

    FIELDS = [
        ("raison_sociale",  "text"),
        ("siren",           "siren"),
        ("siret_siege",     "siret"),
        ("forme_juridique", "forme"),
        ("adresse_siege",   "adresse"),
        ("statut",          "statut"),
        ("date_creation",   "date"),
        ("code_ape",        "code_ape"),
    ]

    EXCEL_KEYS = {
        "raison_sociale":  "raison_sociale",
        "siren":           "siren",
        "siret_siege":     "siret",
        "forme_juridique": "forme_juridique",
        "adresse_siege":   "adresse",
        "statut":          "statut",
        "date_creation":   "date_creation",
        "code_ape":        "code_ape",
    }

    # Filtrer les sources avec données
    sources_with_data = [r for r in source_results if r.get("raison_sociale") or r.get("siren")]

    fields_result = {}
    all_commentaires = []
    global_confirmations = 0
    global_with_data = 0

    for field_key, field_type in FIELDS:
        excel_key = EXCEL_KEYS[field_key]
        excel_val = excel_row.get(excel_key)

        confirmations = 0
        priority_confirmations = 0
        ecarts = []
        valeurs_sources = {}

        sources_for_field = [r for r in source_results if r.get(field_key) is not None]

        for r in source_results:
            source_name = r.get("source", "?")
            source_val = r.get(field_key)
            valeurs_sources[source_name] = source_val

            if source_val is None:
                continue

            if excel_val and source_val:
                if compare_field(excel_val, source_val, field_type):
                    confirmations += 1
                    if source_name in PRIORITY_SOURCES:
                        priority_confirmations += 1
                else:
                    from core.llm_helper import is_semantically_identical
                    # Validation sémantique LLM en cas d'échec Fuzz sur texte
                    if field_type in ("text", "adresse", "forme") and is_semantically_identical(excel_val, source_val, field_type):
                        confirmations += 1
                        if source_name in PRIORITY_SOURCES:
                            priority_confirmations += 1
                    else:
                        display_val = normalize_forme_juridique(source_val) if field_type == "forme" else source_val
                        ecarts.append(f"{source_name} : «{display_val}»")

        verdict_champ = get_verdict(confirmations, len(sources_for_field), len(ecarts))

        # Commentaire si écart
        commentaire_champ = None
        if verdict_champ == "À CORRIGER" and ecarts:
            commentaire_champ = f"Écart sur {field_key} (Excel: «{excel_val}») → {'; '.join(ecarts)}"
            all_commentaires.append(commentaire_champ)

        fields_result[field_key] = {
            "verdict": verdict_champ,
            "confirmations": confirmations,
            "priority_confirmations": priority_confirmations,
            "ecarts": ecarts,
            "valeur_excel": excel_val,
            "valeurs_sources": valeurs_sources,
            "commentaire": commentaire_champ,
        }

        if excel_val is None and sources_for_field and field_key != "siret_siege":
            from collections import Counter
            source_vals = [str(r[field_key]) for r in source_results if r.get(field_key)]
            if source_vals:
                most_common = Counter(v.lower().strip() for v in source_vals).most_common(1)[0][0]
                fields_result[field_key]["valeur_excel"] = most_common

    # Verdict global : basé sur les champs prioritaires (SIREN, raison_sociale, statut)
    cles_verdict = ["siren", "raison_sociale", "statut", "code_ape"]
    verdicts_cles = [fields_result[k]["verdict"] for k in cles_verdict if k in fields_result]

    nb_conforme = sum(1 for v in verdicts_cles if v == "CORRECTE")
    nb_corriger = sum(1 for v in verdicts_cles if v == "À CORRIGER")
    nb_non_trouve = sum(1 for v in verdicts_cles if v == "NON TROUVÉ")

    if nb_non_trouve == len(verdicts_cles):
        verdict_global = "NON TROUVÉ"
    elif nb_corriger > 0:
        verdict_global = "À CORRIGER"
    elif nb_conforme >= 1:
        verdict_global = "CORRECTE"
    else:
        verdict_global = "NON TROUVÉ"

    # Sources confirmantes vs en écart
    sources_confirmantes = list({
        r["source"] for r in sources_with_data
        if compare_field(
            excel_row.get("raison_sociale"), r.get("raison_sociale"), "text"
        ) or compare_field(
            excel_row.get("siren"), r.get("siren"), "siren"
        )
    })
    sources_en_ecart = [r["source"] for r in sources_with_data if r["source"] not in sources_confirmantes]

    commentaire_global = " | ".join(all_commentaires) if all_commentaires else ("Concordance validée" if verdict_global == "CORRECTE" else "Données insuffisantes")

    return {
        "fields": fields_result,
        "verdict_global": verdict_global,
        "commentaire": commentaire_global,
        "sources_confirmantes": sources_confirmantes,
        "sources_en_ecart": sources_en_ecart,
        "nb_sources_avec_donnees": len(sources_with_data),
    }
