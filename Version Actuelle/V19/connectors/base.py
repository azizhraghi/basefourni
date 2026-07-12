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
    "statut": None,
    "date_creation": None,
    "date_fermeture": None,
    "capital_social": None,
    "code_ape": None,
    "etablissements": [],
    "source": None,
    "url_source": None,
    "date_extraction": None,
    "erreur": None,
}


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


class InteractiveConnector(BaseConnector, ABC):
    """
    Connecteur avec validation humaine anti-bot (Cloudflare / CAPTCHA).
    
    Cycle de vie :
      1. L'utilisateur clique "Ouvrir" → open_browser() lance Playwright en mode headed
      2. L'utilisateur résout manuellement l'anti-bot dans la fenêtre qui s'affiche
      3. L'utilisateur clique "Scraper" → scrape_and_close() récupère le HTML et parse
    """

    VALIDATION_TIMEOUT_SECONDS = 20

    @abstractmethod
    def get_target_url(self, siren: str, raison_sociale: str = None) -> str:
        """Retourne l'URL à ouvrir pour la validation humaine."""
        pass

    @abstractmethod
    def parse_from_html(self, html: str, siren: str) -> dict:
        """Parse le HTML récupéré après résolution de l'anti-bot."""
        pass

    def open_browser(self, url: str) -> None:
        """Ouvre l'URL dans une fenêtre Playwright visible."""
        import asyncio
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._open_async(url))

    async def _open_async(self, url: str) -> None:
        from playwright.async_api import async_playwright
        self._pw = await async_playwright().__aenter__()
        self._browser = await self._pw.chromium.launch(headless=False)
        self._page = await self._browser.new_page()
        await self._page.goto(url, wait_until="domcontentloaded")

    def scrape_and_close(self, siren: str) -> dict:
        """Récupère le contenu de la page ouverte, ferme le navigateur, retourne le dict normalisé."""
        if not hasattr(self, '_page') or not self._page:
            return self.empty_result(erreur="Page non ouverte. Cliquez d'abord sur Ouvrir.")
        return self._loop.run_until_complete(self._scrape_async(siren))

    async def _scrape_async(self, siren: str) -> dict:
        import asyncio
        await asyncio.sleep(0.3)
        content = await self._page.content()
        url = self._page.url
        try:
            await self._browser.close()
        except Exception:
            pass
        try:
            await self._pw.__aexit__(None, None, None)
        except Exception:
            pass
        self._page = None
        self._browser = None
        result = self.parse_from_html(content, siren)
        result["url_source"] = url
        return result
