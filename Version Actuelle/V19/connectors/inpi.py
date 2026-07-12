"""
Connecteur INPI / Registre National des Entreprises (RNE) — validation humaine.

La page data.inpi.fr est protégée par Cloudflare Turnstile.
→ L'utilisateur ouvre la page dans Playwright headed et résout le Turnstile manuellement.
→ Une fois validé, le HTML est récupéré et parsé avec selectolax.
"""

import re
from datetime import datetime
from typing import Optional

from selectolax.parser import HTMLParser

from connectors.base import InteractiveConnector


class INPIConnector(InteractiveConnector):
    SOURCE_NAME = "INPI"
    FICHE_BASE = "https://data.inpi.fr/entreprises"

    def get_target_url(self, siren: str, raison_sociale: str = None) -> str:
        return f"{self.FICHE_BASE}/{siren}"

    def fetch_company(self, siren: str, raison_sociale: str = None) -> dict:
        siren = self._format_siren(siren)
        if not siren:
            return self.empty_result(erreur="SIREN requis")
        self.open_browser(self.get_target_url(siren, raison_sociale))
        return self.empty_result(erreur="Validation humaine requise")

    def parse_from_html(self, html: str, siren: str) -> dict:
        tree = HTMLParser(html)
        body_text = tree.body.text(separator=" ") if tree.body else ""

        raison = self._text(tree, "h1") or self._text(tree, "[class*='company-name']")

        statut = None
        tl = body_text.lower()
        if "actif" in tl or "active" in tl or "immatricul" in tl:
            statut = "actif"
        if "radié" in tl or "fermé" in tl or "cessé" in tl or "dissolution" in tl:
            statut = "cessé"

        forme = None
        for label in ["forme juridique", "statut juridique", "nature juridique"]:
            m = re.search(label + r'\s*:?\s*([^\n]{2,60})', body_text[:3000], re.I)
            if m:
                forme = m.group(1).strip()
                break

        adresse = None
        cp_match = re.search(r'\b(\d{5})\b', body_text)
        if cp_match:
            idx = body_text[:cp_match.start()].rfind(",")
            if idx > 0:
                adresse = body_text[max(0, idx - 80):cp_match.end() + 30].strip().upper()
            else:
                adresse = body_text[max(0, cp_match.start() - 100):cp_match.end() + 30].strip().upper()

        etablissements = []
        siret_pattern = re.compile(r'\b(\d{14})\b')
        for table in tree.css("table"):
            for row in table.css("tr")[1:]:
                cols = [c.text(strip=True) or "" for c in row.css("td, th")]
                row_text = " ".join(cols)
                sm = siret_pattern.search(row_text)
                if sm:
                    st_etab = "cessé" if re.search(r"ferm|radi|clos", row_text, re.I) else "actif"
                    is_siege = bool(re.search(r"si[eè]ge|principal", row_text, re.I))
                    etablissements.append({
                        "siret": sm.group(1),
                        "adresse": cols[1] if len(cols) > 1 else None,
                        "est_siege": is_siege,
                        "type": "Principal" if is_siege else "Secondaire",
                        "statut": st_etab,
                        "date_fermeture": None,
                        "enseigne": None,
                    })

        if not raison:
            return self.empty_result(erreur="Données INPI non trouvées sur la page")

        return {
            "raison_sociale": raison,
            "siren": siren,
            "siret_siege": etablissements[0]["siret"] if etablissements else None,
            "forme_juridique": forme,
            "adresse_siege": adresse,
            "statut": statut,
            "date_creation": None,
            "date_fermeture": None,
            "capital_social": None,
            "code_ape": None,
            "etablissements": etablissements,
            "source": self.SOURCE_NAME,
            "url_source": self.get_target_url(siren),
            "date_extraction": datetime.now().isoformat(),
            "erreur": None,
        }

    @staticmethod
    def _text(node, selector: str) -> Optional[str]:
        el = node.css_first(selector)
        return el.text(strip=True) if el else None
