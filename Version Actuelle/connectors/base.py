"""
Schéma commun (interface) pour tous les connecteurs.
Chaque connecteur retourne un dict normalisé selon ce schéma.

RÈGLE ABSOLUE ANTI-HALLUCINATION :
  → Tout champ non trouvé sur la page = None
  → Jamais de valeur supposée ou inventée
  → L'URL source doit toujours correspondre à la page réellement consultée
"""

import random
import time
import logging
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Optional

logger = logging.getLogger(__name__)


EMPTY_RESULT_TEMPLATE = {
    "raison_sociale": None,
    "siren": None,
    "siret_siege": None,
    "forme_juridique": None,
    "adresse_siege": None,
    "statut": None,
    "date_creation": None,
    "date_fermeture": None,
    "capital_social": None,
    "code_ape": None,
    "dirigeant": None,
    "etablissements": [],
    "nb_etablissements": None,
    "nb_etablissements_ouverts": None,
    "source": None,
    "url_source": None,
    "date_extraction": None,
    "erreur": None,
}

# ── User agents pool ────────────────────────────────────────
_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36 Edg/125.0.0.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:127.0) Gecko/20100101 Firefox/127.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
]


class BaseConnector(ABC):
    """Interface commune à tous les connecteurs."""

    SOURCE_NAME: str = "Unknown"

    def empty_result(self, url: str = None, erreur: str = None) -> dict:
        result = EMPTY_RESULT_TEMPLATE.copy()
        result["source"] = self.SOURCE_NAME
        result["url_source"] = url
        result["date_extraction"] = datetime.now().isoformat()
        result["erreur"] = erreur
        return result

    @abstractmethod
    def fetch_company(self, siren: str, raison_sociale: str = None) -> dict:
        pass

    def _format_siren(self, siren: Optional[str]) -> Optional[str]:
        if not siren:
            return None
        s = str(siren).strip().replace(" ", "").replace(".", "")
        return s if len(s) == 9 and s.isdigit() else None

    # ── Stealth HTTP helpers ─────────────────────────────────

    @staticmethod
    def _random_ua() -> str:
        return random.choice(_USER_AGENTS)

    @staticmethod
    def _stealth_headers(extra: dict = None) -> dict:
        """Headers mimicking a real Chrome browser."""
        headers = {
            "User-Agent": random.choice(_USER_AGENTS),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8",
            "Accept-Language": "fr-FR,fr;q=0.9,en-US;q=0.8,en;q=0.7",
            "Accept-Encoding": "gzip, deflate, br",
            "DNT": "1",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Cache-Control": "max-age=0",
        }
        if extra:
            headers.update(extra)
        return headers

    @staticmethod
    def _stealth_get(url: str, params: dict = None, timeout: int = 15, retries: int = 2) -> "requests.Response | None":
        """
        Stealth HTTP GET using curl_cffi (TLS impersonation) with fallback to requests.
        Returns a response object or None on failure.
        """
        # Try curl_cffi first (best anti-detection)
        try:
            from curl_cffi import requests as curl_requests
            for attempt in range(retries + 1):
                try:
                    resp = curl_requests.get(
                        url,
                        params=params,
                        headers=BaseConnector._stealth_headers(),
                        impersonate="chrome131",
                        timeout=timeout,
                    )
                    if resp.status_code == 200:
                        return resp
                    if resp.status_code == 429:
                        # Rate limited — wait and retry
                        time.sleep(2 * (attempt + 1))
                        continue
                    logger.warning(f"[Stealth] {url} → HTTP {resp.status_code}")
                    return resp
                except Exception as e:
                    if attempt < retries:
                        time.sleep(1 * (attempt + 1))
                    else:
                        logger.warning(f"[Stealth/curl_cffi] Échec final : {e}")
        except ImportError:
            pass

        # Fallback: standard requests
        import requests
        try:
            resp = requests.get(
                url,
                params=params,
                headers=BaseConnector._stealth_headers(),
                timeout=timeout,
            )
            return resp
        except Exception as e:
            logger.warning(f"[Stealth/requests] Échec : {e}")
            return None

    @staticmethod
    def _stealth_get_json(url: str, params: dict = None, headers: dict = None, timeout: int = 15) -> dict | None:
        """Stealth GET returning parsed JSON, or None on failure."""
        try:
            from curl_cffi import requests as curl_requests
            h = BaseConnector._stealth_headers(headers)
            h["Accept"] = "application/json"
            resp = curl_requests.get(url, params=params, headers=h, impersonate="chrome131", timeout=timeout)
            if resp.status_code == 200:
                return resp.json()
            logger.warning(f"[StealthJSON] {url} → HTTP {resp.status_code}")
            return None
        except ImportError:
            import requests
            h = BaseConnector._stealth_headers(headers)
            h["Accept"] = "application/json"
            resp = requests.get(url, params=params, headers=h, timeout=timeout)
            if resp.status_code == 200:
                return resp.json()
            return None
        except Exception as e:
            logger.warning(f"[StealthJSON] Échec : {e}")
            return None
