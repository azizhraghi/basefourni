"""
LLM Helper V3 — Cascade Groq -> Mistral (V6 — Optimise)
========================================
- Cache local pour is_semantically_identical (evite doubles appels LLM)
- generate_summary retourne du HTML bullet-points (vert/orange/rouge) — sans appel LLM
- Reduction du contexte JSON pour le chat (evite timeouts)
"""
import json
import time
import logging
import hashlib
from typing import Optional

logger = logging.getLogger(__name__)

try:
    from config import GROQ_API_KEY, GROQ_MODEL, MISTRAL_API_KEY, MISTRAL_MODEL
except ImportError:
    GROQ_API_KEY = ""
    GROQ_MODEL = "llama-3.3-70b-versatile"
    MISTRAL_API_KEY = ""
    MISTRAL_MODEL = "mistral-small-latest"

# Cache semantique en memoire (session)
_SEMANTIC_CACHE: dict = {}

EXTRACTION_PROMPT = """Tu es un extracteur de donnees structurees expert en droit des societes francais.
Lis le texte suivant et extrait TOUTES les informations EXPLICITEMENT presentes.

Regles :
1. N'invente AUCUNE valeur
2. La forme juridique doit etre en TEXTE (SAS, SARL, SA, SASU, SCI...)
3. Si une information est absente, retourne null

Texte :
---
{text}
---

Retourne UNIQUEMENT un JSON valide :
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
}}"""


def _call_groq(prompt: str, max_tokens: int = 800, json_mode: bool = True) -> tuple:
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


def _call_mistral(prompt: str, max_tokens: int = 800, json_mode: bool = True) -> tuple:
    t0 = time.time()
    from mistralai import Mistral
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


def _cascade_extract(prompt: str, max_tokens: int = 800) -> tuple:
    if GROQ_API_KEY:
        try:
            content, ms = _call_groq(prompt, max_tokens=max_tokens, json_mode=True)
            data = json.loads(content)
            return data, f"Groq ({ms}ms)", ms
        except Exception as e:
            logger.warning(f"[LLM] Groq echoue ({e}), bascule Mistral...")

    if MISTRAL_API_KEY:
        try:
            content, ms = _call_mistral(prompt, max_tokens=max_tokens, json_mode=True)
            data = json.loads(content)
            return data, f"Mistral/{ms}ms (fallback)", ms
        except Exception as e:
            logger.warning(f"[LLM] Mistral aussi echoue : {e}")

    return {}, "Aucun LLM disponible", 0


def extract_from_free_text(free_text: str) -> dict:
    if not free_text or not free_text.strip():
        return {}
    if not GROQ_API_KEY and not MISTRAL_API_KEY:
        return {}
    prompt = EXTRACTION_PROMPT.format(text=free_text[:4000])
    data, llm_used, ms = _cascade_extract(prompt, max_tokens=800)
    data["_llm_source"] = llm_used
    return data


def generate_summary(comparison_result: dict, company_name: str) -> str:
    """
    Retourne un resume HTML structure en bullet points colores.
    N'appelle PAS le LLM — instantane.
    """
    fields = comparison_result.get("fields", {})
    verdict = comparison_result.get("verdict_global", "INCONNU")
    nb_sources = comparison_result.get("nb_sources_avec_donnees", 0)

    FIELD_LABELS = {
        "raison_sociale": "Raison sociale",
        "forme_juridique": "Forme légale",
        "siren": "SIREN",
        "siret_siege": "Code Établissement",
        "adresse_siege": "Adresse",
        "statut": "Statut",
    }

    lines = []
    for field_key, label in FIELD_LABELS.items():
        if field_key not in fields:
            continue
        f = fields[field_key]
        v = f.get("verdict", "NON TROUVE")
        val = f.get("valeur_excel") or ""
        ecarts = f.get("ecarts", [])

        if v == "CORRECTE":
            if field_key == "siren":
                lines.append(f'<span style="color:#00C896;font-weight:500">✅ {label} confirmé : {val}</span>')
            else:
                lines.append(f'<span style="color:#00C896;font-weight:500">✅ {label} : {val}</span>')
        elif v == "A CORRIGER":
            # Extraire la source de l'écart si possible (ex: "Infogreffe : ...")
            source_err = ecarts[0].split(" :")[0] if ecarts and " :" in ecarts[0] else "sources multiples"
            lines.append(f'<span style="color:#FFB347;font-weight:500">⚠️ {label} : écart détecté ({source_err})</span>')
        else:
            lines.append(f'<span style="color:#FF4B4B">❌ {label} non trouvé</span>')

    # Supprimer l'affichage explicite des sources OK/KO dans le résumé pour gagner de la place
    if nb_sources == 0:
        lines.append(f'<span style="color:#FF4B4B">❌ Aucune source n\'a retourné de données</span>')

    return "<br>".join(lines) if lines else f"Verdict : {verdict}"


def is_semantically_identical(val1: str, val2: str, field_type: str) -> bool:
    """Appel LLM avec cache pour eviter les doubles requetes couteuses."""
    if not val1 or not val2:
        return False
    if not GROQ_API_KEY and not MISTRAL_API_KEY:
        return False

    cache_key = hashlib.md5(f"{field_type}|{val1}|{val2}".encode()).hexdigest()
    if cache_key in _SEMANTIC_CACHE:
        return _SEMANTIC_CACHE[cache_key]

    prompt = f"""Champ '{field_type}':
A: "{val1}"
B: "{val2}"
Identiques semantiquement ? Reponds OUI ou NON uniquement."""

    result = False
    if GROQ_API_KEY:
        try:
            content, _ = _call_groq(prompt, max_tokens=5, json_mode=False)
            result = "OUI" in content.upper()
        except Exception:
            pass

    if not result and MISTRAL_API_KEY:
        try:
            content, _ = _call_mistral(prompt, max_tokens=5, json_mode=False)
            result = "OUI" in content.upper()
        except Exception:
            pass

    _SEMANTIC_CACHE[cache_key] = result
    return result


def chat_about_company(query: str, company_data: dict, chat_history: list) -> str:
    """Chat interactif sur le dossier — contexte compact pour eviter les timeouts."""
    cmp = company_data.get("comparison", {})
    fields = cmp.get("fields", {})

    compact_data = {
        "verdict": cmp.get("verdict_global"),
        "commentaire": cmp.get("commentaire"),
        "champs": {k: {"verdict": v.get("verdict"), "valeur_excel": v.get("valeur_excel"), "ecarts": v.get("ecarts", [])}
                   for k, v in fields.items()},
        "sources_confirmantes": cmp.get("sources_confirmantes", []),
        "sources_ecart": cmp.get("sources_en_ecart", []),
        "siren": company_data.get("excel_row", {}).get("siren"),
        "raison_sociale": company_data.get("excel_row", {}).get("raison_sociale"),
    }

    system_prompt = f"""Tu es un assistant IA expert en audit d entreprises francaises.
Donnees du dossier :
{json.dumps(compact_data, indent=2, ensure_ascii=False, default=str)}

Reponds de facon claire, professionnelle et concise en francais.
Base-toi UNIQUEMENT sur les donnees fournies. N invente pas."""

    messages = [{"role": "system", "content": system_prompt}]
    for msg in chat_history[-6:]:
        messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": query})

    if GROQ_API_KEY:
        try:
            from groq import Groq
            client = Groq(api_key=GROQ_API_KEY)
            response = client.chat.completions.create(
                model=GROQ_MODEL, messages=messages, temperature=0.3, max_tokens=600,
            )
            return response.choices[0].message.content.strip()
        except Exception:
            pass

    if MISTRAL_API_KEY:
        try:
            from mistralai import Mistral
            client = Mistral(api_key=MISTRAL_API_KEY)
            response = client.chat.complete(
                model=MISTRAL_MODEL, messages=messages, temperature=0.3, max_tokens=600,
            )
            return response.choices[0].message.content.strip()
        except Exception as e:
            return f"Erreur IA : {e}"

    return "Aucune cle API LLM configuree dans config.py."
