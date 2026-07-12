# =============================================================
#  CONFIG — Agent IA Audit Entreprises — Evoriel
#  Remplir les clés API après inscription (voir README.md)
# =============================================================

# ── INSEE Sirene ────────────────────────────────────────────
# Inscription gratuite : https://portail.api.insee.fr
# Après inscription : Applications → Nouvelle app → Sirene V3.11
# Consumer Key (client ID) + Consumer Secret (client secret)
INSEE_API_KEY    = "6eaf0377-dfe6-4bba-af03-77dfe65bba58"  # ex: "aBcDeFgH1234..."
INSEE_API_SECRET = ""  # Consumer Secret fourni par INSEE (laisser vide pour fallback API publique)

# ── INPI / Registre National des Entreprises ────────────────
# Inscription gratuite : https://data.inpi.fr
# Cliquer "Créer un compte professionnel"
INPI_LOGIN = "najd.benthabet@gmail.com"     # Votre email data.inpi.fr
INPI_PASSWORD = "Aco*97661271*"  # Votre mot de passe data.inpi.fr

# ── LLMs (déjà configurés) ──────────────────────────────────
# Groq — ultra-rapide — interprétation texte libre (Kbis collé)
GROQ_API_KEY = "votre_cle_groq_ici"
GROQ_MODEL   = "llama-3.3-70b-versatile"

# Mistral — résumés d'écarts en français naturel
MISTRAL_API_KEY = "votre_cle_mistral_ici"
MISTRAL_MODEL   = "mistral-small-latest"

# ── Paramètres de scraping ──────────────────────────────────
SCRAPING_DELAY_MIN  = 3    # secondes minimum entre requêtes
SCRAPING_DELAY_MAX  = 8    # secondes maximum entre requêtes
SCRAPING_TIMEOUT    = 30   # timeout page (secondes)
HEADLESS_BROWSER    = True # False = affiche le navigateur (debug)
PRIVATE_BROWSING    = True # True = navigateur isolé (incognito) + fingerprint randomisé anti-bot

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
