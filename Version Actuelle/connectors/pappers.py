"""
Connecteur Pappers -- 100% automatique (API + scraping stealth).

Mode 1 (si PAPPERS_API_KEY renseignee) :
  API : https://api.pappers.fr/v2/entreprise?siren={siren}&api_token={token}
  Inscription gratuite : https://www.pappers.fr/api (100 req/mois gratuit)

Mode 2 (fallback sans cle) :
  Scraping stealth de la page https://www.pappers.fr/entreprise/{siren}
  via Selenium + BeautifulSoup.
"""

import re
import logging
from datetime import datetime
from bs4 import BeautifulSoup

from connectors.base import BaseConnector

logger = logging.getLogger(__name__)

try:
    from config import PAPPERS_API_KEY
except ImportError:
    PAPPERS_API_KEY = ""


class PappersConnector(BaseConnector):
    SOURCE_NAME = "Pappers"
    API_BASE = "https://api.pappers.fr/v2"
    FICHE_BASE = "https://www.pappers.fr/entreprise"
    TIMEOUT = 12

    def fetch_company(self, siren: str, raison_sociale: str = None) -> dict:
        siren = self._format_siren(siren)
        if not siren and not raison_sociale:
            return self.empty_result(erreur="SIREN et raison sociale absents")

        fiche_url = f"{self.FICHE_BASE}/{siren}" if siren else None

        # Mode 1 : API officielle avec cle
        if PAPPERS_API_KEY:
            result = self._fetch_api(siren, raison_sociale)
            if result and not result.get("erreur"):
                return result
            logger.info("[Pappers] API echouee, bascule scraping stealth...")

        # Mode 2 : Scraping stealth
        return self._fetch_scraping(siren, raison_sociale, fiche_url)

    # -- Mode 1 : API Pappers ----------------------------------------
    def _fetch_api(self, siren: str, raison_sociale: str = None) -> dict:
        fiche_url = f"{self.FICHE_BASE}/{siren}" if siren else None
        try:
            import requests
            params = {"api_token": PAPPERS_API_KEY}
            if siren:
                url = f"{self.API_BASE}/entreprise"
                params["siren"] = siren
            else:
                url = f"{self.API_BASE}/recherche"
                params["q"] = raison_sociale
                params["par_page"] = 1

            resp = requests.get(url, params=params, timeout=self.TIMEOUT)

            if resp.status_code == 404:
                return self.empty_result(url=fiche_url, erreur="Non trouvee sur Pappers (404)")
            if resp.status_code == 401:
                return self.empty_result(url=fiche_url, erreur="Cle API Pappers invalide")
            if resp.status_code == 429:
                return self.empty_result(url=fiche_url, erreur="Quota Pappers depasse (429)")
            resp.raise_for_status()

            data = resp.json()

            # Si recherche, prendre le premier resultat
            if "resultats" in data:
                results = data.get("resultats", [])
                if not results:
                    return self.empty_result(url=fiche_url, erreur="Non trouvee sur Pappers")
                data = results[0]

            # Parse les etablissements
            etablissements = []
            for etab in data.get("etablissements", []):
                statut_etab = "actif" if etab.get("etat_administratif") == "Actif" else "ferme"
                adresse_parts = []
                if etab.get("adresse_ligne_1"):
                    adresse_parts.append(etab["adresse_ligne_1"])
                if etab.get("adresse_ligne_2"):
                    adresse_parts.append(etab["adresse_ligne_2"])
                if etab.get("code_postal") and etab.get("ville"):
                    adresse_parts.append(f"{etab['code_postal']} {etab['ville']}")
                etablissements.append({
                    "siret": etab.get("siret"),
                    "adresse": ", ".join(adresse_parts).upper() if adresse_parts else None,
                    "est_siege": etab.get("etablissement_siege", False),
                    "statut": statut_etab,
                    "date_fermeture": etab.get("date_cessation"),
                    "enseigne": etab.get("enseigne"),
                })

            # Adresse siege
            siege = next((e for e in etablissements if e.get("est_siege")), None)
            adresse_siege = siege["adresse"] if siege else None
            siret_siege = siege["siret"] if siege else data.get("siret_siege") or data.get("siret")

            # Statut global
            statut_raw = data.get("statut_rcs") or data.get("etat_administratif") or ""
            if any(x in statut_raw.lower() for x in ["actif", "activ", "immatricul"]):
                statut = "actif"
            elif any(x in statut_raw.lower() for x in ["radi", "ferm", "dissol", "liquid"]):
                statut = "ferme"
            else:
                statut = "actif" if not data.get("date_cessation_activite") else "ferme"

            siren_retour = data.get("siren") or siren

            return {
                "raison_sociale": data.get("nom_entreprise") or data.get("denomination") or data.get("nom_complet") or None,
                "siren": siren_retour,
                "siret_siege": siret_siege,
                "forme_juridique": data.get("forme_juridique") or None,
                "adresse_siege": adresse_siege or data.get("siege", {}).get("adresse_ligne_1"),
                "statut": statut,
                "date_creation": data.get("date_creation") or None,
                "date_fermeture": data.get("date_cessation_activite") or None,
                "capital_social": data.get("capital") or None,
                "code_ape": data.get("code_naf") or data.get("activite_principale") or None,
                "dirigeant": self._extract_dirigeant(data),
                "etablissements": etablissements,
                "nb_etablissements": data.get("nombre_etablissements") or len(etablissements),
                "nb_etablissements_ouverts": data.get("nombre_etablissements_ouverts"),
                "source": self.SOURCE_NAME,
                "url_source": f"{self.FICHE_BASE}/{siren_retour}",
                "date_extraction": datetime.now().isoformat(),
                "erreur": None,
            }

        except Exception as e:
            logger.warning(f"[Pappers API] Erreur : {e}")
            return self.empty_result(url=fiche_url, erreur=f"Erreur API Pappers : {e}")

    @staticmethod
    def _extract_dirigeant(data: dict) -> str | None:
        """Extrait le representant legal depuis les donnees Pappers."""
        representants = data.get("representants", [])
        for r in representants:
            qualite = (r.get("qualite") or "").lower()
            if any(q in qualite for q in ["president", "gerant", "directeur general", "administrateur"]):
                prenom = r.get("prenom") or ""
                nom = r.get("nom") or r.get("nom_complet") or ""
                return f"{prenom} {nom}".strip() or None
        # Fallback: premier representant
        if representants:
            r = representants[0]
            prenom = r.get("prenom") or ""
            nom = r.get("nom") or r.get("nom_complet") or ""
            return f"{prenom} {nom}".strip() or None
        return None

    # -- Mode 2 : Scraping stealth ------------------------------------
    def _fetch_scraping(self, siren: str, raison_sociale: str = None, fiche_url: str = None) -> dict:
        if not siren:
            return self.empty_result(erreur="SIREN requis pour scraping Pappers")

        url = f"{self.FICHE_BASE}/{siren}"
        
        try:
            from selenium import webdriver
            from selenium.webdriver.chrome.options import Options
            from selenium.webdriver.common.by import By
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC
            import time

            options = Options()
            options.add_argument("--window-size=800,600")
            options.add_argument("--window-position=-2400,-2400")
            options.add_argument("--disable-gpu")
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-dev-shm-usage")
            options.add_argument("--log-level=3")
            options.add_argument("--disable-blink-features=AutomationControlled")
            options.add_experimental_option("excludeSwitches", ["enable-automation"])
            options.add_experimental_option("useAutomationExtension", False)
            
            driver = webdriver.Chrome(options=options)
            driver.set_page_load_timeout(self.TIMEOUT + 10)
            
            try:
                # Remove webdriver flag
                js_script = 'Object.defineProperty(navigator, "webdriver", {get: () => undefined})'
                driver.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": js_script})

                driver.get(url)
                # Wait for Cloudflare challenge to resolve and page to render
                time.sleep(8)
                
                # Try to close any popup/modal
                try:
                    close_btns = driver.find_elements(By.CSS_SELECTOR, 
                        "button.close, .modal-close, [aria-label='Close'], [aria-label='Fermer'], "
                        ".popup-close, button[class*='close'], div[class*='modal'] button")
                    for btn in close_btns[:3]:
                        try:
                            btn.click()
                            time.sleep(0.3)
                        except Exception:
                            pass
                except Exception:
                    pass
                    
                html = driver.page_source
            finally:
                try:
                    driver.quit()
                except Exception:
                    pass
                
        except Exception as e:
            logger.warning(f"[Pappers Scraping] Erreur Selenium: {e}")
            return self.empty_result(url=url, erreur=f"Pappers Scraping echoue: {e}")

        if not html:
            return self.empty_result(url=url, erreur="Pappers injoignable")

        # Check for CAPTCHA / block page
        if "captcha" in html.lower() or len(html) < 2000:
            return self.empty_result(url=url, erreur="Pappers bloque (CAPTCHA detecte) -- ajoutez PAPPERS_API_KEY dans .env")

        return self._parse_html(html, siren, url)

    def _parse_html(self, html: str, siren: str, url: str) -> dict:
        """Parse la page HTML de Pappers pour extraire les donnees entreprise."""
        soup = BeautifulSoup(html, "lxml")

        # Extract all text lines for label/value pair matching
        body_text = soup.get_text(separator="\n")
        lines = [l.strip() for l in body_text.split("\n") if l.strip()]

        def _value_after_colon(label: str, start_idx: int = 0) -> str | None:
            """Find value after 'Label :' pattern - checks both same-line and next-line."""
            label_lower = label.lower().rstrip(" :")
            for i, line in enumerate(lines):
                if i < start_idx:
                    continue
                line_lower = line.lower().strip()
                # Pattern 1: "Label : value" on same line
                if line_lower.startswith(label_lower):
                    # Check for colon on same line
                    colon_match = re.match(
                        re.escape(label_lower) + r'\s*:\s*(.+)',
                        line_lower
                    )
                    if colon_match:
                        val = line[line.lower().index(":") + 1:].strip()
                        if val:
                            return val
                    # Pattern 2: Label alone on line, value on next line
                    clean_line = line_lower.rstrip(" :")
                    if clean_line == label_lower and i + 1 < len(lines):
                        return lines[i + 1].strip()
            return None

        # -- Raison sociale (H1 - skip promo banners)
        raison = None
        h1 = soup.find("h1")
        if h1:
            raison = h1.get_text(strip=True)
            raison = re.sub(r'\s*[-\u2013]\s*\d{9,}.*$', '', raison).strip() or raison

        if not raison:
            og = soup.find("meta", {"property": "og:title"})
            if og:
                raison = og.get("content", "").split("-")[0].strip()

        # Find the company info section (skip promo banners at top)
        # Look for SIREN number pattern to find the right section
        company_section_start = 0
        for i, line in enumerate(lines):
            # The SIREN formatted as "722 024 742" appears in the company section
            if siren and re.search(r'\b' + re.escape(siren[:3]) + r'\s*' + re.escape(siren[3:6]) + r'\s*' + re.escape(siren[6:]), line):
                company_section_start = max(0, i - 5)
                break

        # -- SIRET siege
        siret_siege = _value_after_colon("SIRET (siege)", company_section_start)
        if not siret_siege:
            siret_siege = _value_after_colon("SIRET")
        if siret_siege:
            siret_siege = re.sub(r'\D', '', siret_siege)[:14]
            siret_siege = siret_siege if len(siret_siege) == 14 else None

        # -- Forme juridique
        forme = _value_after_colon("Forme juridique", company_section_start)
        # Clean up: "SASU, societe par actions..." -> just take the code part
        if forme and "," in forme:
            forme = forme.split(",")[0].strip()

        # -- Capital social
        capital_text = _value_after_colon("Capital social", company_section_start)
        capital = None
        if capital_text:
            try:
                # Remove currency symbol and spaces: "8 116 809,00 EUR" -> 8116809.00
                clean = re.sub(r'[^\d,.]', '', capital_text.replace('\xa0', ''))
                capital = float(clean.replace(',', '.'))
            except (ValueError, TypeError):
                pass

        # -- Code NAF/APE
        code_ape = _value_after_colon("Code NAF ou APE", company_section_start)
        if not code_ape:
            code_ape = _value_after_colon("Code NAF", company_section_start)
        if not code_ape:
            code_ape = _value_after_colon("Code APE", company_section_start)

        # -- Date de creation
        # Look specifically in the company info section, not in promo banners
        date_creation = None
        for i, line in enumerate(lines):
            if i < company_section_start:
                continue
            if re.match(r'^Cr.ation\s*:', line, re.IGNORECASE):
                parts = line.split(":", 1)
                if len(parts) == 2 and parts[1].strip():
                    date_creation = parts[1].strip()
                    break
                elif i + 1 < len(lines):
                    date_creation = lines[i + 1].strip()
                    break

        # -- Adresse siege
        adresse = _value_after_colon("Adresse", company_section_start)

        # -- Statut (look for "Active" near company section)
        statut = None
        for i, line in enumerate(lines):
            if i < company_section_start:
                continue
            if i > company_section_start + 50:
                break
            low = line.lower().strip()
            if low in ["active", "en activite"]:
                statut = "actif"
                break
            elif low in ["fermee", "radiee", "en liquidation"]:
                statut = "ferme"
                break

        # -- Dirigeant(s)
        dirigeant = None
        for i, line in enumerate(lines):
            if i < company_section_start:
                continue
            if re.match(r'^Dirigeants?\s*:', line, re.IGNORECASE):
                parts = line.split(":", 1)
                if len(parts) == 2 and parts[1].strip():
                    dirigeant = parts[1].strip()
                elif i + 1 < len(lines):
                    dirigeant = lines[i + 1].strip()
                break

        # -- Effectif
        effectif = _value_after_colon("Effectif", company_section_start)

        # -- Number of establishments from page
        nb_etabs = None
        nb_etabs_ouverts = None
        # Look for establishment section
        for i, line in enumerate(lines):
            # Pattern: "92 etablissements actifs" or "212 etablissements"
            m = re.match(r'(\d+)\s+.tablissement', line, re.IGNORECASE)
            if m:
                nb_etabs = int(m.group(1))
                break
        # Also look for "X actifs" / "X fermes" pattern
        for i, line in enumerate(lines):
            m = re.match(r'(\d+)\s+actifs?', line, re.IGNORECASE)
            if m:
                nb_etabs_ouverts = int(m.group(1))
                break

        # -- Parse individual establishments from the page
        etablissements = []
        etab_section = False
        for i, line in enumerate(lines):
            if "tablissement" in line.lower() and ("entreprise" in line.lower() or "principal" in line.lower()):
                etab_section = True
                continue
            if etab_section:
                # Look for SIRET patterns
                siret_match = re.search(r'\b(\d{3}\s*\d{3}\s*\d{3}\s*\d{5})\b', line)
                if siret_match:
                    siret_val = re.sub(r'\s', '', siret_match.group(1))
                    # Check next lines for address and status
                    est_siege = any("siege" in lines[j].lower() or "principal" in lines[j].lower() 
                                   for j in range(max(0, i-3), min(len(lines), i+1)))
                    etab_adresse = None
                    etab_statut = "actif"
                    for j in range(i+1, min(len(lines), i+5)):
                        if re.search(r'\d{5}', lines[j]) and not re.search(r'^\d{9,}$', lines[j].replace(' ', '')):
                            etab_adresse = lines[j].strip()
                        if "ferm" in lines[j].lower():
                            etab_statut = "ferme"
                    etablissements.append({
                        "siret": siret_val,
                        "adresse": etab_adresse.upper() if etab_adresse else None,
                        "est_siege": est_siege,
                        "statut": etab_statut,
                        "date_fermeture": None,
                        "enseigne": None,
                    })

        return {
            "raison_sociale": raison,
            "siren": siren,
            "siret_siege": siret_siege,
            "forme_juridique": forme,
            "adresse_siege": adresse.upper() if adresse else None,
            "statut": statut,
            "date_creation": date_creation,
            "date_fermeture": None,
            "capital_social": capital,
            "code_ape": code_ape,
            "dirigeant": dirigeant,
            "effectif": effectif,
            "etablissements": etablissements,
            "nb_etablissements": nb_etabs or len(etablissements) or None,
            "nb_etablissements_ouverts": nb_etabs_ouverts,
            "source": self.SOURCE_NAME,
            "url_source": url,
            "date_extraction": datetime.now().isoformat(),
            "erreur": None if raison else "Parsing partiel -- donnees limitees",
        }
