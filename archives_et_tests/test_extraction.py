# -*- coding: utf-8 -*-
"""
==============================================================
 TEST D'EXTRACTION — Pappers & Infogreffe — V4 Debug
==============================================================

Cas 1 : Recherche par RAISON SOCIALE → "ELIS VAL DE MARNE"
         Via Pappers  (scraping Playwright)
         Via Infogreffe (scraping Playwright)

Cas 2 : Recherche par SIREN → "403296593"
         Via Pappers  (scraping Playwright)
         Via Infogreffe (scraping Playwright)

Diagnostic complet :
  - Test d'accès réseau aux URLs cibles
  - Test import des modules
  - Extraction réelle + affichage champ par champ
  - Rapport final avec score de complétude
==============================================================
"""

import sys
import os
import json
import time
import requests
from datetime import datetime

# Force UTF-8 output on Windows
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# ── Forcer le bon répertoire de travail ───────────────────────
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)

# ── Couleurs console ──────────────────────────────────────────
GREEN  = "\033[92m"
YELLOW = "\033[93m"
RED    = "\033[91m"
BLUE   = "\033[94m"
CYAN   = "\033[96m"
BOLD   = "\033[1m"
RESET  = "\033[0m"

def ok(msg):    print(f"  {GREEN}[OK]{RESET} {msg}")
def warn(msg):  print(f"  {YELLOW}[!]{RESET}  {msg}")
def err(msg):   print(f"  {RED}[X]{RESET} {msg}")
def info(msg):  print(f"  {BLUE}[i]{RESET} {msg}")
def title(msg): print(f"\n{BOLD}{CYAN}{'='*60}{RESET}\n{BOLD}{CYAN}  {msg}{RESET}\n{BOLD}{CYAN}{'='*60}{RESET}", flush=True)
def section(msg): print(f"\n{BOLD}{BLUE}>> {msg}{RESET}")

# ==============================================================
# ETAPE 1 : Vérification des imports
# ==============================================================
def test_imports():
    title("ÉTAPE 1 — Vérification des imports Python")
    errors = []

    try:
        import playwright
        ok(f"playwright installé ({playwright.__version__ if hasattr(playwright, '__version__') else 'OK'})")
    except ImportError as e:
        err(f"playwright manquant : {e}")
        errors.append("playwright")

    try:
        from playwright.async_api import async_playwright
        ok("playwright.async_api importable")
    except Exception as e:
        err(f"playwright.async_api : {e}")
        errors.append("playwright.async_api")

    try:
        import bs4
        ok(f"beautifulsoup4 installé ({bs4.__version__})")
    except ImportError as e:
        err(f"beautifulsoup4 manquant : {e}")
        errors.append("beautifulsoup4")

    try:
        import lxml
        ok(f"lxml installé ({lxml.__version__})")
    except ImportError as e:
        warn(f"lxml manquant ({e}) — utilisation de html.parser à la place")

    try:
        from connectors.pappers import PappersConnector
        ok("PappersConnector importé")
    except Exception as e:
        err(f"PappersConnector : {e}")
        errors.append("PappersConnector")

    try:
        from connectors.infogreffe import InfogreffeConnector
        ok("InfogreffeConnector importé")
    except Exception as e:
        err(f"InfogreffeConnector : {e}")
        errors.append("InfogreffeConnector")

    try:
        from connectors.data_gouv import DataGouvConnector
        ok("DataGouvConnector importé (API gratuite, référence)")
    except Exception as e:
        warn(f"DataGouvConnector : {e}")

    try:
        from connectors.insee import INSEEConnector
        ok("INSEEConnector importé")
    except Exception as e:
        warn(f"INSEEConnector : {e}")

    try:
        import config
        ok(f"config.py chargé (HEADLESS={config.HEADLESS_BROWSER}, DELAY={config.SCRAPING_DELAY_MIN}-{config.SCRAPING_DELAY_MAX}s)")
    except Exception as e:
        warn(f"config.py : {e}")

    return errors


# ==============================================================
# ETAPE 2 : Test d'accès réseau
# ==============================================================
def test_network_access():
    title("ÉTAPE 2 — Test d'accès réseau aux sites cibles")

    urls_to_test = [
        ("Pappers (fiche SIREN)",     "https://www.pappers.fr/entreprise/403296593"),
        ("Infogreffe (fiche SIREN)",  "https://www.infogreffe.fr/entreprise/403296593"),
        ("API data.gouv.fr",          "https://recherche-entreprises.api.gouv.fr/search?q=403296593&per_page=1"),
        ("API INSEE Sirene",          "https://api.insee.fr/api-sirene/3.11/siren/403296593"),
        ("Pappers recherche",         "https://www.pappers.fr/recherche?q=ELIS+VAL+DE+MARNE"),
    ]

    results = {}
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/125.0.0.0 Safari/537.36",
        "Accept-Language": "fr-FR,fr;q=0.9",
    }

    for name, url in urls_to_test:
        try:
            t0 = time.time()
            r = requests.get(url, headers=headers, timeout=15, allow_redirects=True)
            elapsed = round(time.time() - t0, 2)
            status = r.status_code

            if status == 200:
                ok(f"{name} — HTTP {status} ({elapsed}s) — {len(r.content)} octets")
                results[name] = "OK"
            elif status in (301, 302, 303, 307, 308):
                warn(f"{name} — HTTP {status} (redirect → {r.headers.get('Location', '?')})")
                results[name] = f"REDIRECT_{status}"
            elif status == 403:
                err(f"{name} — HTTP 403 FORBIDDEN (anti-bot actif)")
                results[name] = "BLOCKED_403"
            elif status == 429:
                err(f"{name} — HTTP 429 RATE LIMIT (trop de requêtes)")
                results[name] = "RATE_LIMIT"
            else:
                warn(f"{name} — HTTP {status} ({elapsed}s)")
                results[name] = f"HTTP_{status}"
        except requests.exceptions.Timeout:
            err(f"{name} — TIMEOUT (>15s)")
            results[name] = "TIMEOUT"
        except requests.exceptions.ConnectionError as e:
            err(f"{name} — CONNEXION ÉCHOUÉE : {e}")
            results[name] = "CONNECTION_ERROR"
        except Exception as e:
            err(f"{name} — ERREUR : {e}")
            results[name] = f"ERROR: {e}"

    return results


# ==============================================================
# ETAPE 3 : Test API data.gouv.fr (référence rapide)
# ==============================================================
def test_api_reference():
    title("ÉTAPE 3 — Test API de référence (data.gouv.fr — sans scraping)")
    from connectors.data_gouv import DataGouvConnector

    connector = DataGouvConnector()
    results = {}

    # Test 1 : par raison sociale
    section("Cas 1 — Recherche par RAISON SOCIALE : 'ELIS VAL DE MARNE'")
    print()
    t0 = time.time()
    res = connector.fetch_company(siren=None, raison_sociale="ELIS VAL DE MARNE")
    elapsed = round(time.time() - t0, 2)
    _display_result(res, elapsed)
    results["data_gouv_raison_sociale"] = res

    # Test 2 : par SIREN
    section("Cas 2 — Recherche par SIREN : '403296593'")
    print()
    t0 = time.time()
    res = connector.fetch_company(siren="403296593")
    elapsed = round(time.time() - t0, 2)
    _display_result(res, elapsed)
    results["data_gouv_siren"] = res

    return results


# ==============================================================
# ETAPE 4 : Test Pappers (scraping Playwright)
# ==============================================================
def test_pappers():
    title("ÉTAPE 4 — Extraction PAPPERS (Playwright + Stealth)")
    from connectors.pappers import PappersConnector

    connector = PappersConnector()
    results = {}

    # ── Cas 1 : via Raison sociale → besoin d'abord du SIREN ──
    section("Cas 1 — ELIS VAL DE MARNE (via raison sociale → SIREN résolu d'abord)")
    print()

    # Résoudre le SIREN via l'API gratuite
    siren_elis = _resolve_siren("ELIS VAL DE MARNE")
    if siren_elis:
        ok(f"SIREN résolu : {siren_elis}")
        info(f"URL Pappers → https://www.pappers.fr/entreprise/{siren_elis}")
        print()
        info("Lancement du scraping Pappers (peut prendre 10-40s)...")
        t0 = time.time()
        res = connector.fetch_company(siren=siren_elis, raison_sociale="ELIS VAL DE MARNE")
        elapsed = round(time.time() - t0, 2)
        _display_result(res, elapsed)
        results["pappers_elis"] = res
    else:
        err("Impossible de résoudre le SIREN pour 'ELIS VAL DE MARNE' — test Pappers ignoré")
        results["pappers_elis"] = {"erreur": "SIREN non résolu"}

    # ── Cas 2 : via SIREN direct ──────────────────────────────
    section("Cas 2 — SIREN 403296593 (direct)")
    print()
    info(f"URL Pappers → https://www.pappers.fr/entreprise/403296593")
    info("Lancement du scraping Pappers (peut prendre 10-40s)...")
    t0 = time.time()
    res = connector.fetch_company(siren="403296593")
    elapsed = round(time.time() - t0, 2)
    _display_result(res, elapsed)
    results["pappers_siren"] = res

    return results


# ==============================================================
# ETAPE 5 : Test Infogreffe (scraping Playwright)
# ==============================================================
def test_infogreffe():
    title("ÉTAPE 5 — Extraction INFOGREFFE (Playwright + Stealth)")
    from connectors.infogreffe import InfogreffeConnector

    connector = InfogreffeConnector()
    results = {}

    # ── Cas 1 : via Raison sociale ────────────────────────────
    section("Cas 1 — ELIS VAL DE MARNE (via raison sociale → SIREN résolu d'abord)")
    print()

    siren_elis = _resolve_siren("ELIS VAL DE MARNE")
    if siren_elis:
        ok(f"SIREN résolu : {siren_elis}")
        info(f"URL Infogreffe → https://www.infogreffe.fr/entreprise/{siren_elis}")
        print()
        info("Lancement du scraping Infogreffe (peut prendre 10-40s)...")
        t0 = time.time()
        res = connector.fetch_company(siren=siren_elis, raison_sociale="ELIS VAL DE MARNE")
        elapsed = round(time.time() - t0, 2)
        _display_result(res, elapsed)
        results["infogreffe_elis"] = res
    else:
        err("SIREN non résolu — test Infogreffe ignoré")
        results["infogreffe_elis"] = {"erreur": "SIREN non résolu"}

    # ── Cas 2 : via SIREN direct ──────────────────────────────
    section("Cas 2 — SIREN 403296593 (direct)")
    print()
    info(f"URL Infogreffe → https://www.infogreffe.fr/entreprise/403296593")
    info("Lancement du scraping Infogreffe (peut prendre 10-40s)...")
    t0 = time.time()
    res = connector.fetch_company(siren="403296593")
    elapsed = round(time.time() - t0, 2)
    _display_result(res, elapsed)
    results["infogreffe_siren"] = res

    return results


# ==============================================================
# UTILITAIRES
# ==============================================================
def _resolve_siren(raison_sociale: str) -> str | None:
    """Résout un SIREN à partir d'une raison sociale via l'API gratuite."""
    try:
        resp = requests.get(
            "https://recherche-entreprises.api.gouv.fr/search",
            params={"q": raison_sociale, "mtd": "false", "per_page": 1},
            timeout=10,
            headers={"User-Agent": "AuditAgent/1.0"}
        )
        resp.raise_for_status()
        results = resp.json().get("results", [])
        if results:
            return results[0].get("siren")
    except Exception as e:
        warn(f"Résolution SIREN échouée : {e}")
    return None


def _display_result(res: dict, elapsed: float = None):
    """Affiche un résultat d'extraction de façon lisible."""
    if elapsed is not None:
        info(f"Durée extraction : {elapsed}s")
    print()

    champs = [
        ("raison_sociale",  "Raison sociale"),
        ("siren",           "SIREN"),
        ("siret_siege",     "SIRET siège"),
        ("forme_juridique", "Forme juridique"),
        ("adresse_siege",   "Adresse siège"),
        ("statut",          "Statut"),
        ("date_creation",   "Date création"),
        ("date_fermeture",  "Date fermeture"),
        ("capital_social",  "Capital social"),
        ("code_ape",        "Code APE/NAF"),
        ("source",          "Source"),
        ("url_source",      "URL source"),
    ]

    nb_remplis = 0
    nb_total   = len(champs)

    for key, label in champs:
        val = res.get(key)
        if val is not None and str(val).strip():
            ok(f"{label:<20} : {val}")
            nb_remplis += 1
        else:
            warn(f"{label:<20} : —")

    # Établissements
    etabs = res.get("etablissements", [])
    if etabs:
        ok(f"{'Établissements':<20} : {len(etabs)} trouvé(s)")
        for i, etab in enumerate(etabs[:5], 1):
            siret  = etab.get("siret", "?")
            adr    = etab.get("adresse", "?")
            st     = etab.get("statut", "?")
            siege  = " [SIÈGE]" if etab.get("est_siege") else ""
            print(f"    {i}. SIRET {siret}{siege} — {adr} — {st}")
    else:
        warn(f"{'Établissements':<20} : aucun trouvé")

    # Erreur
    erreur = res.get("erreur")
    if erreur:
        warn(f"Note                 : {erreur}")

    # Score de complétude
    score = round(nb_remplis / nb_total * 100)
    couleur = GREEN if score >= 70 else (YELLOW if score >= 40 else RED)
    print(f"\n  {couleur}{BOLD}Score complétude : {score}% ({nb_remplis}/{nb_total} champs){RESET}")
    print()


def _save_results(all_results: dict):
    """Sauvegarde les résultats en JSON."""
    output_file = os.path.join(SCRIPT_DIR, f"test_extraction_results_{datetime.now().strftime('%Y%m%d_%Hh%M')}.json")
    try:
        with open(output_file, "w", encoding="utf-8") as f:
            json.dump(all_results, f, ensure_ascii=False, indent=2, default=str)
        ok(f"Résultats sauvegardés → {output_file}")
    except Exception as e:
        warn(f"Sauvegarde échouée : {e}")


# ==============================================================
# RAPPORT FINAL
# ==============================================================
def _print_summary(all_results: dict):
    title("RAPPORT FINAL — SYNTHÈSE")

    champs_cles = ["raison_sociale", "siren", "siret_siege", "forme_juridique",
                   "adresse_siege", "statut", "date_creation", "code_ape"]

    print(f"  {'Source':<30} {'Score':>8} {'Erreur'}")
    print(f"  {'-'*70}")

    for key, res in all_results.items():
        if not isinstance(res, dict):
            continue
        remplis = sum(1 for c in champs_cles if res.get(c))
        score   = round(remplis / len(champs_cles) * 100)
        erreur  = res.get("erreur") or ""
        couleur = GREEN if score >= 70 else (YELLOW if score >= 40 else RED)
        err_short = (erreur[:45] + "...") if len(erreur) > 45 else erreur
        print(f"  {key:<30} {couleur}{score:>7}%{RESET}  {err_short}")

    print()


# ==============================================================
# MAIN
# ==============================================================
if __name__ == "__main__":
    print(f"\n{BOLD}{'='*60}")
    print(f"  TEST EXTRACTION V4 — {datetime.now().strftime('%d/%m/%Y %H:%M:%S')}")
    print(f"{'='*60}{RESET}\n")

    all_results = {}
    import_errors = []

    # ── 1. Imports ────────────────────────────────────────────
    import_errors = test_imports()
    if "PappersConnector" in import_errors or "InfogreffeConnector" in import_errors:
        err("Imports critiques manquants — arrêt du test")
        sys.exit(1)

    # ── 2. Accès réseau ───────────────────────────────────────
    network_results = test_network_access()
    all_results["_network"] = network_results

    # ── 3. API data.gouv.fr (référence rapide, sans Playwright) ──
    try:
        api_results = test_api_reference()
        all_results.update(api_results)
    except Exception as e:
        err(f"Erreur test API référence : {e}")

    # ── 4. Pappers (Playwright) ───────────────────────────────
    pappers_blocked = network_results.get("Pappers (fiche SIREN)") in ("BLOCKED_403", "TIMEOUT", "CONNECTION_ERROR")
    if pappers_blocked:
        warn("Pappers semble bloquer les accès HTTP directs — le scraping Playwright (stealth) sera quand même tenté")

    try:
        pappers_results = test_pappers()
        all_results.update(pappers_results)
    except Exception as e:
        err(f"Erreur test Pappers : {e}")
        import traceback
        traceback.print_exc()

    # ── 5. Infogreffe (Playwright) ────────────────────────────
    infogreffe_blocked = network_results.get("Infogreffe (fiche SIREN)") in ("BLOCKED_403", "TIMEOUT", "CONNECTION_ERROR")
    if infogreffe_blocked:
        warn("Infogreffe semble bloquer les accès HTTP directs — le scraping Playwright (stealth) sera quand même tenté")

    try:
        infogreffe_results = test_infogreffe()
        all_results.update(infogreffe_results)
    except Exception as e:
        err(f"Erreur test Infogreffe : {e}")
        import traceback
        traceback.print_exc()

    # ── Rapport & sauvegarde ──────────────────────────────────
    _print_summary(all_results)
    _save_results(all_results)

    title("FIN DES TESTS")
    print()
