# =============================================================
#  CONFIG — Agent IA Audit Entreprises — Evoriel
#  Les clés API sont chargées depuis le fichier .env
# =============================================================

import os
from dotenv import load_dotenv

load_dotenv()

# ── INSEE Sirene ────────────────────────────────────────────
INSEE_API_KEY = os.getenv("INSEE_API_KEY", "")

# ── INPI / Registre National des Entreprises ────────────────
INPI_LOGIN    = os.getenv("INPI_LOGIN", "")
INPI_PASSWORD = os.getenv("INPI_PASSWORD", "")

# ── Pappers API ─────────────────────────────────────────────
PAPPERS_API_KEY = os.getenv("PAPPERS_API_KEY", "")

# ── LLMs ────────────────────────────────────────────────────
GROQ_API_KEY    = os.getenv("GROQ_API_KEY", "")
GROQ_MODEL      = "llama-3.3-70b-versatile"

MISTRAL_API_KEY = os.getenv("MISTRAL_API_KEY", "")
MISTRAL_MODEL   = "mistral-small-latest"

# ── Paramètres de scraping ──────────────────────────────────
SCRAPING_DELAY_MIN  = 2    # secondes minimum entre requêtes
SCRAPING_DELAY_MAX  = 5    # secondes maximum entre requêtes
SCRAPING_TIMEOUT    = 15   # timeout page (secondes)

# ── Paramètres de concordance ───────────────────────────────
SIMILARITY_THRESHOLD = 85  # % similarité raison sociale (rapidfuzz)
MIN_SOURCES_CONFORME = 2   # Nombre min de sources pour verdict CONFORME

# ── Ordre de priorité des sources ───────────────────────────
SOURCE_PRIORITY = [
    "Infogreffe",
    "Pappers",
    "INSEE",
    "INPI",
    "entreprises.gouv.fr",
    "data.gouv.fr",
]

# ── Limite lot ───────────────────────────────────────────────
MAX_BATCH_SIZE = 50
