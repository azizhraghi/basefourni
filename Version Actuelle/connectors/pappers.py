"""
Connecteur Pappers — validation humaine.

La page pappers.fr peut afficher un CAPTCHA (reCAPTCHA).
→ L'utilisateur ouvre la page dans Playwright headed et résout le CAPTCHA manuellement.
→ Une fois validé, le HTML est récupéré et parsé avec selectolax.

Sélecteurs CSS à déterminer par inspection DOM (marqués TODO dans parse_from_html).
"""

import re
import unicodedata
from datetime import datetime, timezone
from typing import Optional

from selectolax.parser import HTMLParser

from connectors.base import InteractiveConnector


class PappersConnector(InteractiveConnector):
    SOURCE_NAME = "Pappers"
    BASE_URL = "https://www.pappers.fr/entreprise/{slug}-{siren}"

    def get_target_url(self, siren: str, raison_sociale: str = None) -> str:
        if raison_sociale:
            return self.BASE_URL.format(slug=self._slugify(raison_sociale), siren=siren)
        return f"https://www.pappers.fr/entreprise/{siren}"

    def fetch_company(self, siren: str, raison_sociale: str = None) -> dict:
        siren = self._format_siren(siren)
        if not siren:
            return self.empty_result(erreur="SIREN requis")
        self.open_browser(self.get_target_url(siren, raison_sociale))
        return self.empty_result(erreur="Validation humaine requise")

    @staticmethod
    def _slugify(raison_sociale: str) -> str:
        normalized = unicodedata.normalize("NFKD", raison_sociale)
        ascii_only = normalized.encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^a-zA-Z0-9]+", "-", ascii_only).strip("-").lower()

    def parse_from_html(self, html: str, siren: str) -> dict:
        tree = HTMLParser(html)

        raison = self._text(tree, "h1.company-title")                                         # TODO
        siret_siege = self._text(tree, "[data-field='siret']")                                # TODO
        forme = self._text(tree, "[data-field='forme-juridique']")                            # TODO
        adresse = self._text(tree, "[data-field='adresse']")                                  # TODO
        date_creation = self._text(tree, "[data-field='date-creation']")                      # TODO
        code_ape = self._text(tree, "[data-field='code-ape']")                                # TODO
        statut_text = self._text(tree, "[data-field='statut']")                               # TODO
        statut = "actif" if statut_text and "actif" in statut_text.lower() else "cessé"

        capital_text = self._text(tree, "[data-field='capital']")                             # TODO
        capital = None
        if capital_text:
            try:
                capital = float(re.sub(r"[^\d,.]", "", capital_text).replace(",", "."))
            except (ValueError, TypeError):
                pass

        etablissements = self._parse_etablissements(tree)

        return {
            "raison_sociale": raison,
            "siren": siren,
            "siret_siege": siret_siege,
            "forme_juridique": forme,
            "adresse_siege": adresse,
            "statut": statut,
            "date_creation": date_creation,
            "date_fermeture": None,
            "capital_social": capital,
            "code_ape": code_ape,
            "etablissements": etablissements,
            "source": self.SOURCE_NAME,
            "url_source": None,
            "date_extraction": datetime.now(timezone.utc).isoformat(),
            "erreur": None,
        }

    def _parse_etablissements(self, tree: HTMLParser) -> list:
        etabs = []
        for row in tree.css("table.etablissements tbody tr"):                                  # TODO
            siret = self._text(row, "td.siret")
            if not siret:
                continue
            statut_cell = self._text(row, "td.statut")
            type_cell = self._text(row, "td.type") or ""
            etabs.append({
                "siret": siret,
                "adresse": self._text(row, "td.adresse") or "",
                "est_siege": "siège" in type_cell.lower(),
                "statut": "actif" if statut_cell and "actif" in statut_cell.lower() else "cessé",
                "date_fermeture": None,
                "enseigne": None,
            })
        return etabs

    @staticmethod
    def _text(node, selector: str) -> Optional[str]:
        el = node.css_first(selector)
        return el.text(strip=True) if el else None
