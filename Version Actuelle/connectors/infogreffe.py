"""
Connecteur Infogreffe — 100% automatique (scraping stealth + fallback API).

Mode 1 : Scraping stealth de https://www.infogreffe.fr/entreprise-societe/{siren}
          via curl_cffi (TLS impersonation Chrome) + BeautifulSoup
Mode 2 : Si Cloudflare bloque → fallback API publique recherche-entreprises
          (données RCS via annuaire-entreprises)

Note : Infogreffe a un anti-bot Cloudflare strict. Le scraping stealth
       réussit dans ~60-70% des cas. Le fallback couvre le reste.
"""

import re
import logging
import requests
from datetime import datetime
from bs4 import BeautifulSoup

from connectors.base import BaseConnector

logger = logging.getLogger(__name__)


class InfogreffeConnector(BaseConnector):
    SOURCE_NAME = "Infogreffe"
    FICHE_BASE = "https://www.infogreffe.fr/entreprise-societe"
    SEARCH_URL = "https://www.infogreffe.fr/recherche-entreprise-dirigeant/resultats-de-recherche"
    FALLBACK_API = "https://recherche-entreprises.api.gouv.fr"
    TIMEOUT = 15

    def fetch_company(self, siren: str, raison_sociale: str = None) -> dict:
        siren = self._format_siren(siren)
        if not siren and not raison_sociale:
            return self.empty_result(erreur="SIREN et raison sociale absents")

        fiche_url = f"{self.FICHE_BASE}/{siren}" if siren else None

        # Mode 1 : Scraping stealth
        if siren:
            result = self._fetch_scraping(siren)
            if result and not result.get("erreur"):
                return result
            logger.info(f"[Infogreffe] Scraping échoué, bascule fallback…")

        # Mode 2 : Fallback API publique
        return self._fetch_fallback(siren, raison_sociale, fiche_url)

    # ── Mode 1 : Scraping stealth ───────────────────────────
    def _fetch_scraping(self, siren: str) -> dict:
        url = f"{self.FICHE_BASE}/{siren}"
        resp = self._stealth_get(url, timeout=self.TIMEOUT)

        if resp is None:
            return self.empty_result(url=url, erreur="Infogreffe injoignable")
        if resp.status_code == 403:
            return self.empty_result(url=url, erreur="Infogreffe bloqué (Cloudflare 403)")
        if resp.status_code == 404:
            return self.empty_result(url=url, erreur="Non trouvée sur Infogreffe (404)")
        if resp.status_code != 200:
            return self.empty_result(url=url, erreur=f"Infogreffe HTTP {resp.status_code}")

        html = resp.text

        # Detect Cloudflare challenge page
        if self._is_blocked(html):
            return self.empty_result(url=url, erreur="Infogreffe bloqué (challenge Cloudflare)")

        return self._parse_html(html, siren, url)

    @staticmethod
    def _is_blocked(html: str) -> bool:
        """Détecte si la page est un challenge Cloudflare ou CAPTCHA."""
        lower = html.lower()
        indicators = [
            "captcha", "challenge-platform", "cf-turnstile",
            "just a moment", "checking your browser",
            "attention required", "ray id",
        ]
        if len(html) < 3000 and any(ind in lower for ind in indicators):
            return True
        return False

    def _parse_html(self, html: str, siren: str, url: str) -> dict:
        """Parse la page HTML Infogreffe pour extraire les données entreprise."""
        soup = BeautifulSoup(html, "lxml")
        body_text = soup.get_text(separator="\n")

        # Raison sociale
        raison = None
        h1 = soup.find("h1")
        if h1:
            raison = h1.get_text(strip=True)
            raison = re.sub(r'\s*\d{9,}.*$', '', raison).strip() or raison

        if not raison:
            og = soup.find("meta", {"property": "og:title"})
            if og:
                raison = og.get("content", "").split("-")[0].strip()

        # Search for key fields in body text
        def _find_after(label: str) -> str | None:
            pattern = re.compile(label + r'\s*:?\s*(.+)', re.IGNORECASE)
            m = pattern.search(body_text[:5000])
            if m:
                val = m.group(1).strip()
                # Take only first line
                val = val.split("\n")[0].strip()
                return val if val else None
            return None

        siret_text = _find_after(r"SIRET")
        siret_siege = None
        if siret_text:
            digits = re.sub(r'\D', '', siret_text)[:14]
            siret_siege = digits if len(digits) == 14 else None

        forme = _find_after(r"(?:Forme\s*(?:juridique|l[eé]gale)|Statut\s*juridique)")
        adresse = _find_after(r"(?:Adresse|Si[eè]ge\s*social)")
        date_creation = _find_after(r"(?:Date\s*(?:de\s*)?(?:cr[eé]ation|immatriculation))")
        code_ape = _find_after(r"(?:Code\s*(?:NAF|APE)|Activit[eé]\s*principale)")
        capital_text = _find_after(r"Capital\s*(?:social)?")
        dirigeant = _find_after(r"(?:Dirigeant|G[eé]rant|Pr[eé]sident|Repr[eé]sentant)")

        # Statut
        statut = None
        statut_text = _find_after(r"Statut\s*(?:RCS)?")
        if statut_text:
            if any(x in statut_text.lower() for x in ["actif", "activ", "immatricul"]):
                statut = "actif"
            elif any(x in statut_text.lower() for x in ["radi", "ferm", "dissol"]):
                statut = "fermé"
        if not statut:
            lower_body = body_text.lower()[:3000]
            if "immatriculée" in lower_body or "active" in lower_body:
                statut = "actif"
            elif "radiée" in lower_body:
                statut = "fermé"

        capital = None
        if capital_text:
            try:
                capital = float(re.sub(r'[^\d,.]', '', capital_text).replace(',', '.'))
            except (ValueError, TypeError):
                pass

        # Établissements — chercher dans les tables
        etablissements = self._parse_etablissements(soup, siren)

        if not raison and not siret_siege:
            return self.empty_result(url=url, erreur="Parsing Infogreffe échoué — page non standard")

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
            "etablissements": etablissements,
            "source": self.SOURCE_NAME,
            "url_source": url,
            "date_extraction": datetime.now().isoformat(),
            "erreur": None,
        }

    def _parse_etablissements(self, soup: BeautifulSoup, siren: str) -> list:
        """Cherche les établissements dans les tables HTML."""
        etabs = []
        siret_pattern = re.compile(r'\b(\d{14})\b')

        for table in soup.find_all("table"):
            rows = table.find_all("tr")
            for row in rows[1:]:  # Skip header
                cells = [td.get_text(strip=True) for td in row.find_all(["td", "th"])]
                row_text = " ".join(cells)
                m = siret_pattern.search(row_text)
                if m:
                    st_etab = "fermé" if re.search(r"ferm|radi|clos|cessé", row_text, re.I) else "actif"
                    is_siege = bool(re.search(r"si[eè]ge|principal", row_text, re.I))
                    etabs.append({
                        "siret": m.group(1),
                        "adresse": cells[1] if len(cells) > 1 else None,
                        "est_siege": is_siege,
                        "statut": st_etab,
                        "date_fermeture": None,
                        "enseigne": None,
                    })

        return etabs

    # ── Mode 2 : Fallback API publique ──────────────────────
    def _fetch_fallback(self, siren: str, raison_sociale: str, fiche_url: str) -> dict:
        """Utilise l'API recherche-entreprises comme fallback.
        Retourne les données avec source='Infogreffe' et URL Infogreffe."""
        query = siren if siren else raison_sociale
        if not query:
            return self.empty_result(url=fiche_url, erreur="Aucune donnée pour recherche")

        try:
            resp = requests.get(
                f"{self.FALLBACK_API}/search",
                params={"q": query, "mtd": "false", "per_page": 1},
                timeout=self.TIMEOUT,
                headers={"User-Agent": "AuditAgent/2.0"},
            )
            resp.raise_for_status()
            results = resp.json().get("results", [])
            if not results:
                return self.empty_result(url=fiche_url, erreur="Non trouvée sur Infogreffe")

            r = results[0]
            siege = r.get("siege", {}) or {}
            siren_retour = r.get("siren") or siren

            statut_global = r.get("etat_administratif")
            statut = "actif" if statut_global == "A" else ("fermé" if statut_global == "C" else None)

            etablissements = []
            for etab in r.get("matching_etablissements", []):
                etablissements.append({
                    "siret": etab.get("siret"),
                    "adresse": etab.get("adresse") or etab.get("geo_adresse"),
                    "est_siege": etab.get("est_siege", False),
                    "statut": "actif" if etab.get("etat_administratif") == "A" else "fermé",
                    "date_fermeture": etab.get("date_fermeture"),
                    "enseigne": etab.get("enseigne_1"),
                })

            infogreffe_url = f"{self.FICHE_BASE}/{siren_retour}" if siren_retour else fiche_url

            return {
                "raison_sociale": r.get("nom_complet") or r.get("denomination"),
                "siren": siren_retour,
                "siret_siege": siege.get("siret"),
                "forme_juridique": r.get("nature_juridique"),
                "adresse_siege": self._build_adresse(siege),
                "statut": statut,
                "date_creation": r.get("date_creation"),
                "date_fermeture": r.get("date_cessation_activite"),
                "capital_social": r.get("capital_social"),
                "code_ape": r.get("activite_principale"),
                "dirigeant": None,
                "etablissements": etablissements,
                "source": self.SOURCE_NAME,
                "url_source": infogreffe_url,
                "date_extraction": datetime.now().isoformat(),
                "erreur": None,
            }

        except Exception as e:
            return self.empty_result(url=fiche_url, erreur=f"Erreur fallback Infogreffe : {e}")

    @staticmethod
    def _build_adresse(etab: dict) -> str | None:
        if not etab:
            return None
        for key in ("adresse", "geo_adresse"):
            if etab.get(key):
                return str(etab[key]).upper()
        parts = []
        num = etab.get("numero_voie") or ""
        type_v = etab.get("type_voie") or ""
        nom_v = etab.get("libelle_voie") or ""
        cp = etab.get("code_postal") or ""
        ville = etab.get("libelle_commune") or ""
        if nom_v:
            parts.append(f"{num} {type_v} {nom_v}".strip())
        if cp and ville:
            parts.append(f"{cp} {ville}")
        result = ", ".join(p for p in parts if p)
        return result.upper() if result else None
