"""
Schéma commun (interface) pour tous les connecteurs.
Chaque connecteur retourne un dict normalisé selon ce schéma.

RÈGLE ABSOLUE ANTI-HALLUCINATION :
  → Tout champ non trouvé sur la page = None
  → Jamais de valeur supposée ou inventée
  → L'URL source doit toujours correspondre à la page réellement consultée
"""

from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional


EMPTY_RESULT_TEMPLATE = {
    "raison_sociale": None,
    "siren": None,
    "siret_siege": None,
    "forme_juridique": None,
    "adresse_siege": None,
    "statut": None,           # "actif" | "cessé" | None
    "date_creation": None,
    "date_fermeture": None,
    "capital_social": None,
    "code_ape": None,
    "etablissements": [],
    "source": None,
    "url_source": None,
    "date_extraction": None,
    "erreur": None,           # Message d'erreur si échec partiel
}


class BaseConnector(ABC):
    """Interface commune à tous les connecteurs."""

    SOURCE_NAME: str = "Unknown"

    def empty_result(self, url: str = None, erreur: str = None) -> dict:
        """Retourne un résultat vide (aucune hallucination)."""
        result = EMPTY_RESULT_TEMPLATE.copy()
        result["source"] = self.SOURCE_NAME
        result["url_source"] = url
        result["date_extraction"] = datetime.now().isoformat()
        result["erreur"] = erreur
        return result

    @abstractmethod
    def fetch_company(self, siren: str, raison_sociale: str = None) -> dict:
        """
        Interroge la source et retourne un dict normalisé.

        Args:
            siren: SIREN à 9 chiffres (peut être None si inconnu)
            raison_sociale: Nom de la société (utilisé si SIREN absent)

        Returns:
            dict normalisé selon EMPTY_RESULT_TEMPLATE
            Tous les champs non trouvés sont None (JAMAIS d'hallucination)
        """
        pass

    def _format_siren(self, siren: Optional[str]) -> Optional[str]:
        """Nettoie et formate un SIREN."""
        if not siren:
            return None
        s = str(siren).strip().replace(" ", "").replace(".", "")
        return s if len(s) == 9 and s.isdigit() else None
