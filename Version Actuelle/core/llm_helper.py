"""
LLM Helper V2 — Cascade Groq → Mistral
========================================
- Groq (llama-3.3-70b-versatile) : extraction ultra-rapide, JSON structuré
- Mistral (mistral-small-latest) : résumés en français, fallback extraction
- Cascade automatique : si Groq échoue → bascule Mistral
- Benchmark interne : log du LLM utilisé et du temps de réponse
"""
import json
import time
import logging
from typing import Optional

logger = logging.getLogger(__name__)

try:
    from config import GROQ_API_KEY, GROQ_MODEL, MISTRAL_API_KEY, MISTRAL_MODEL
except ImportError:
    GROQ_API_KEY = ""
    GROQ_MODEL = "llama-3.3-70b-versatile"
    MISTRAL_API_KEY = ""
    MISTRAL_MODEL = "mistral-small-latest"


# ── Classement des APIs (utilisé pour affichage UI) ──────────
LLM_RANKING = [
    {
        "rang": 1,
        "nom": "Groq (llama-3.3-70b)",
        "force": "Extraction JSON ultra-rapide (< 1s), grand contexte 128k tokens",
        "usage": "Extraction texte libre, fallback scraping HTML",
        "emoji": "🥇"
    },
    {
        "rang": 2,
        "nom": "Mistral (mistral-small)",
        "force": "Excellente compréhension du français, résumés professionnels",
        "usage": "Résumés d'écarts, fallback si Groq indisponible",
        "emoji": "🥈"
    },
]


# ── Prompt d'extraction enrichi (commun Groq & Mistral) ──────
EXTRACTION_PROMPT = """Tu es un extracteur de données structurées expert en droit des sociétés français.
Lis le texte suivant (page web, Kbis, fiche entreprise, extrait SIRENE, etc.) et extrait TOUTES les informations EXPLICITEMENT présentes.

Règles absolues :
1. N'invente AUCUNE valeur — uniquement ce qui est littéralement dans le texte
2. La forme juridique doit être en TEXTE (SAS, SARL, SA, SASU, SCI...) jamais en code numérique
3. Pour les établissements, liste tous ceux mentionnés (siège ET secondaires)
4. Si une information est absente, retourne null (jamais une valeur inventée)

Texte à analyser :
---
{text}
---

Retourne UNIQUEMENT un JSON valide avec exactement ces champs :
{{
  "raison_sociale": null,
  "siren": null,
  "siret": null,
  "forme_juridique": null,
  "adresse": null,
  "statut": null,
  "date_creation": null,
  "date_fermeture": null,
  "capital_social": null,
  "code_ape": null,
  "dirigeant": null,
  "etablissements": []
}}

Pour "etablissements", utilise ce format de liste (vide [] si aucun trouvé) :
[{{"siret": null, "adresse": null, "type": "Principal ou Secondaire", "statut": "actif ou cessé", "date_fermeture": null}}]"""


def _call_groq(prompt: str, max_tokens: int = 800, json_mode: bool = True) -> tuple[str, float]:
    """Appelle Groq et retourne (contenu, durée_ms)."""
    t0 = time.time()
    from groq import Groq
    client = Groq(api_key=GROQ_API_KEY)
    kwargs = dict(
        model=GROQ_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0,
        max_tokens=max_tokens,
    )
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    response = client.chat.completions.create(**kwargs)
    return response.choices[0].message.content, round((time.time() - t0) * 1000)


def _call_mistral(prompt: str, max_tokens: int = 800, json_mode: bool = True) -> tuple[str, float]:
    """Appelle Mistral et retourne (contenu, durée_ms)."""
    t0 = time.time()
    from mistralai.client import Mistral
    client = Mistral(api_key=MISTRAL_API_KEY)
    kwargs = dict(
        model=MISTRAL_MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.0,
        max_tokens=max_tokens,
    )
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    response = client.chat.complete(**kwargs)
    return response.choices[0].message.content, round((time.time() - t0) * 1000)


def _cascade_extract(prompt: str, max_tokens: int = 800) -> tuple[dict, str, float]:
    """
    Cascade LLM : Groq d'abord → Mistral en fallback.
    Retourne (données_json, llm_utilisé, durée_ms).
    """
    # Tentative 1 : Groq
    if GROQ_API_KEY:
        try:
            content, ms = _call_groq(prompt, max_tokens=max_tokens, json_mode=True)
            data = json.loads(content)
            logger.info(f"[LLM] Groq utilisé en {ms}ms")
            return data, f"Groq ({ms}ms)", ms
        except Exception as e:
            logger.warning(f"[LLM] Groq échoué ({e}), bascule Mistral…")

    # Tentative 2 : Mistral
    if MISTRAL_API_KEY:
        try:
            content, ms = _call_mistral(prompt, max_tokens=max_tokens, json_mode=True)
            data = json.loads(content)
            logger.info(f"[LLM] Mistral utilisé en {ms}ms (fallback)")
            return data, f"Mistral/{ms}ms (fallback)", ms
        except Exception as e:
            logger.warning(f"[LLM] Mistral aussi échoué : {e}")

    return {}, "Aucun LLM disponible", 0


# ── Extraction texte libre (Groq en priorité → Mistral) ──────
def extract_from_free_text(free_text: str) -> dict:
    """
    Envoie du texte libre à la cascade LLM et retourne les champs structurés.
    Groq est prioritaire (ultra-rapide), Mistral est le fallback.
    """
    if not free_text or not free_text.strip():
        return {}
    if not GROQ_API_KEY and not MISTRAL_API_KEY:
        return {}

    prompt = EXTRACTION_PROMPT.format(text=free_text[:4000])
    data, llm_used, ms = _cascade_extract(prompt, max_tokens=800)
    data["_llm_source"] = llm_used
    return data


# ── Résumé des écarts (Mistral préféré, Groq en fallback) ────
def generate_summary(comparison_result: dict, company_name: str) -> str:
    """
    Génère un résumé lisible des écarts détectés.
    Mistral est préféré pour la qualité du français, Groq en fallback.
    """
    verdict = comparison_result.get("verdict_global", "INCONNU")
    commentaire = comparison_result.get("commentaire", "")
    sources_ok = ", ".join(comparison_result.get("sources_confirmantes", []))
    sources_ecart = ", ".join(comparison_result.get("sources_en_ecart", []))
    nb_sources = comparison_result.get("nb_sources_avec_donnees", 0)

    prompt = f"""Rédige un résumé concis (2-3 phrases max) en français professionnel pour un auditeur concernant l'entreprise "{company_name}".

Données (ne pas modifier) :
- Verdict : {verdict}
- Sources avec données : {nb_sources}/6
- Sources confirmantes : {sources_ok or 'aucune'}
- Sources avec écart : {sources_ecart or 'aucune'}
- Détail : {commentaire}

Ton résumé doit être factuel, neutre et indiquer si une action est requise."""

    # Mistral d'abord pour les résumés (meilleur français)
    if MISTRAL_API_KEY:
        try:
            content, ms = _call_mistral(prompt, max_tokens=250, json_mode=False)
            return content.strip()
        except Exception:
            pass

    # Fallback Groq
    if GROQ_API_KEY:
        try:
            content, ms = _call_groq(prompt, max_tokens=250, json_mode=False)
            return content.strip()
        except Exception:
            pass

    return _generate_summary_local(comparison_result, company_name)


def _generate_summary_local(comparison_result: dict, company_name: str) -> str:
    verdict = comparison_result.get("verdict_global", "INCONNU")
    nb = comparison_result.get("nb_sources_avec_donnees", 0)
    ecarts = comparison_result.get("commentaire", "")

    if verdict == "CORRECTE":
        return f"✅ {company_name} : données confirmées sur {nb}/6 sources consultées."
    elif verdict == "À CORRIGER":
        return f"⚠️ {company_name} : écarts détectés — {ecarts}"
    else:
        return f"❓ {company_name} : données insuffisantes ({nb}/6 sources avec résultats)."


# ── Évaluation Sémantique d'Identité (LLM) ───────────────────
from functools import lru_cache

@lru_cache(maxsize=256)
def is_semantically_identical(val1: str, val2: str, field_type: str) -> bool:
    """
    Demande au LLM si deux valeurs sont sémantiquement identiques.
    Utilisé pour des cas où la comparaison exacte ou RapidFuzz échoue légèrement
    mais que le sens (adresse, forme juridique, raison sociale) est le même.
    Cached via LRU to avoid redundant API calls across sources.
    """
    if not val1 or not val2:
        return False
    if not GROQ_API_KEY and not MISTRAL_API_KEY:
        return False

    prompt = f"""Tu es un vérificateur de données. Les deux valeurs suivantes pour le champ '{field_type}' désignent-elles exactement la même entité/adresse/information, malgré des différences minimes de formatage, de ponctuation ou d'abréviations ?
    Valeur 1 : "{val1}"
    Valeur 2 : "{val2}"
    
    Réponds uniquement par OUI ou NON."""

    # On privilégie Groq pour sa vitesse, Mistral en fallback
    if GROQ_API_KEY:
        try:
            content, ms = _call_groq(prompt, max_tokens=10, json_mode=False)
            return "OUI" in content.upper()
        except Exception:
            pass
            
    if MISTRAL_API_KEY:
        try:
            content, ms = _call_mistral(prompt, max_tokens=10, json_mode=False)
            return "OUI" in content.upper()
        except Exception:
            pass

    return False


# ── Chat interactif (Groq prioritaire pour vitesse) ──────────
def chat_about_company(query: str, company_data: dict, chat_history: list) -> str:
    """
    Chat interactif sur le dossier entreprise.
    Groq prioritaire (rapide), Mistral en fallback.
    """
    system_prompt = f"""Tu es un assistant IA expert en audit d'entreprises françaises.
L'utilisateur te pose des questions sur le dossier en cours de vérification.
Voici les données récupérées (JSON) :

{json.dumps(company_data, indent=2, ensure_ascii=False, default=str)[:6000]}

Consignes :
1. Réponds de façon claire, professionnelle et concise en français.
2. Basé TOUTES tes réponses uniquement sur le JSON fourni. N'invente pas.
3. Si une information n'est pas présente dans les données, dis-le explicitement.
4. Synthétise les infos provenant des différentes sources quand c'est pertinent.
5. Signale les écarts ou anomalies détectés entre les sources."""

    messages = [{"role": "system", "content": system_prompt}]
    for msg in chat_history[-10:]:  # Garder les 10 derniers échanges
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": query})

    # Groq d'abord (plus rapide pour le chat)
    if GROQ_API_KEY:
        try:
            from groq import Groq
            client = Groq(api_key=GROQ_API_KEY)
            response = client.chat.completions.create(
                model=GROQ_MODEL,
                messages=messages,
                temperature=0.3,
                max_tokens=1024,
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            pass

    # Fallback Mistral
    if MISTRAL_API_KEY:
        try:
            from mistralai.client import Mistral
            client = Mistral(api_key=MISTRAL_API_KEY)
            response = client.chat.complete(
                model=MISTRAL_MODEL,
                messages=messages,
                temperature=0.3,
                max_tokens=1024,
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            return f"Erreur IA : {e}"

    return "Aucune clé API LLM configurée dans config.py."
