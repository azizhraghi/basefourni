# =============================================================
#  CONFIG — Agent IA Audit Entreprises — Evoriel
#  Remplir les clés API après inscription (voir README.md)
# =============================================================

# ── INSEE Sirene ────────────────────────────────────────────
# Inscription gratuite : https://portail.api.insee.fr
# Après inscription : Applications → Nouvelle app → Sirene V3.11
# Consumer Key (client ID) + Consumer Secret (client secret)
INSEE_API_KEY    = "6eaf0377-dfe6-4bba-af03-77dfe65bba58"  # ex: "aBcDeFgH1234..."
INSEE_API_SECRET = ""  # Consumer Secret OAuth2 (laisser vide si clé d'intégration utilisée)
INSEE_API_INTEGRATION_KEY = "6eaf0377-dfe6-4bba-af03-77dfe65bba58"  # Clé d'intégration (header X-INSEE-Api-Key-Integration)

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
