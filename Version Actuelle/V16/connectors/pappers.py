"""
pappers_connector.py — Connecteur de scraping Pappers
==============================================================

Implémente fetch_company(...) -> CompanyData (schéma pivot).

⚠️ Le scraping de pappers.fr est contraire à ses CGU. Fourni à votre
demande, à vos risques juridiques — cf. échanges précédents.

Constats issus de tests réels (recherche + fetch de contenu) :
- URL confirmée : /entreprise/{slug-nom}-{siren}
  (ex. "maj-775733835", "lelievre-403296593")
- Liste d'établissements paginée côté client ("Voir plus") — non gérée
  ici, cf. TODO dans _parse_into().
- Aucun blocage robots.txt rencontré sur ce domaine lors de mes tests
  (contrairement à Infogreffe, cf. infogreffe_connector.py).
"""

import asyncio
import random
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

REQUIRED_PACKAGES = ["patchright", "2captcha-python", "tenacity", "selectolax"]


def ensure_dependencies_installed() -> None:
    import importlib

    for package in REQUIRED_PACKAGES:
        module_name = package.replace("-", "_")
        try:
            importlib.import_module(module_name)
        except ImportError:
            print(f"[setup] Installation de {package}...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", package])

    print("[setup] Installation du navigateur Chromium (patchright)...")
    subprocess.check_call([sys.executable, "-m", "patchright", "install", "chromium"])
    print("[setup] Dépendances prêtes.")


try:
    from patchright.async_api import async_playwright, Page, TimeoutError as PlaywrightTimeoutError
    from twocaptcha import TwoCaptcha
    from selectolax.parser import HTMLParser
    from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
except ImportError:
    raise ImportError(
        "Dépendances manquantes. Lancez d'abord :\n"
        "    python pappers_connector.py install"
    )

NAV_TIMEOUT_MS = 20_000
RATE_LIMIT_DELAY = (3, 8)


@dataclass
class Etablissement:
    siret: str
    adresse: str
    est_siege: bool
    statut: str
    date_fermeture: Optional[str] = None
    enseigne: Optional[str] = None


@dataclass
class CompanyData:
    raison_sociale: Optional[str] = None
    siren: Optional[str] = None
    siret_siege: Optional[str] = None
    forme_juridique: Optional[str] = None
    adresse_siege: Optional[str] = None
    date_creation: Optional[str] = None
    statut_entreprise: Optional[str] = None
    nombre_etablissements: Optional[int] = None
    etablissements: list = field(default_factory=list)
    code_ape: Optional[str] = None
    capital_social: Optional[float] = None
    source: str = "Pappers"
    url_source: Optional[str] = None
    date_extraction: Optional[str] = None
    erreur: Optional[str] = None


class PappersConnector:
    BASE_URL = "https://www.pappers.fr/entreprise/{slug}-{siren}"

    def __init__(self, captcha_api_key: str = "", headless: bool = True):
        self.captcha_solver = TwoCaptcha(captcha_api_key) if captcha_api_key else None
        self.headless = headless

    async def fetch_company(self, siren: str, raison_sociale: Optional[str] = None) -> CompanyData:
        if raison_sociale:
            url = self.BASE_URL.format(slug=self._slugify(raison_sociale), siren=siren)
        else:
            url = f"https://www.pappers.fr/entreprise/{siren}"  # TODO: non confirmé sans nom

        result = CompanyData(
            siren=siren, url_source=url,
            date_extraction=datetime.now(timezone.utc).isoformat(),
        )
        try:
            html = await self._fetch_rendered_html(url)
            self._parse_into(result, html)
        except Exception as exc:
            result.erreur = f"Échec extraction Pappers pour {siren}: {exc}"
        return result

    @staticmethod
    def _slugify(raison_sociale: str) -> str:
        normalized = unicodedata.normalize("NFKD", raison_sociale)
        ascii_only = normalized.encode("ascii", "ignore").decode("ascii")
        return re.sub(r"[^a-zA-Z0-9]+", "-", ascii_only).strip("-").lower()

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=4, max=30),
        retry=retry_if_exception_type(PlaywrightTimeoutError),
    )
    async def _fetch_rendered_html(self, url: str) -> str:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=self.headless)
            context = await browser.new_context(user_agent=self._random_user_agent(), locale="fr-FR")
            page = await context.new_page()
            await page.goto(url, timeout=NAV_TIMEOUT_MS, wait_until="domcontentloaded")
            await asyncio.sleep(random.uniform(*RATE_LIMIT_DELAY))
            if await self._captcha_present(page):
                await self._solve_captcha(page, url)
            await page.wait_for_selector("main", timeout=NAV_TIMEOUT_MS)  # TODO: ajuster
            html = await page.content()
            await browser.close()
            return html

    async def _captcha_present(self, page: Page) -> bool:
        selector = "iframe[src*='captcha'], div.g-recaptcha, div.h-captcha"
        return await page.locator(selector).count() > 0

    async def _solve_captcha(self, page: Page, page_url: str) -> None:
        if not self.captcha_solver:
            raise RuntimeError("CAPTCHA détecté mais aucune clé 2Captcha configurée.")
        sitekey_el = page.locator("[data-sitekey]").first
        if await sitekey_el.count() == 0:
            raise RuntimeError("CAPTCHA détecté mais sitekey introuvable")
        sitekey = await sitekey_el.get_attribute("data-sitekey")
        result = await asyncio.to_thread(self.captcha_solver.recaptcha, sitekey=sitekey, url=page_url)
        token = result["code"]
        await page.evaluate(
            """(token) => {
                const el = document.querySelector('textarea#g-recaptcha-response');
                if (el) el.innerHTML = token;
            }""",
            token,
        )
        submit_btn = page.locator("button[type=submit]")
        if await submit_btn.count() > 0:
            await submit_btn.first.click()
            await page.wait_for_load_state("networkidle")

    @staticmethod
    def _random_user_agent() -> str:
        return random.choice([
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        ])

    def _parse_into(self, result: CompanyData, html: str) -> None:
        tree = HTMLParser(html)
        result.raison_sociale = self._text(tree, "h1.company-title")               # TODO
        result.siret_siege = self._text(tree, "[data-field='siret']")              # TODO
        result.forme_juridique = self._text(tree, "[data-field='forme-juridique']")# TODO
        result.adresse_siege = self._text(tree, "[data-field='adresse']")          # TODO
        result.date_creation = self._text(tree, "[data-field='date-creation']")    # TODO
        result.code_ape = self._text(tree, "[data-field='code-ape']")              # TODO
        statut_text = self._text(tree, "[data-field='statut']")                    # TODO
        result.statut_entreprise = "actif" if statut_text and "actif" in statut_text.lower() else "cessé"
        result.etablissements = self._parse_etablissements(tree)
        result.nombre_etablissements = len(result.etablissements)
        # TODO CONNU : liste tronquée si "Voir plus" non déclenché (constaté sur
        # un cas réel à 90+ établissements) — à gérer via clics Playwright répétés.

    def _parse_etablissements(self, tree: HTMLParser) -> list:
        etabs = []
        for row in tree.css("table.etablissements tbody tr"):  # TODO: sélecteur à vérifier
            siret = self._text(row, "td.siret")
            if not siret:
                continue
            statut_cell = self._text(row, "td.statut")
            type_cell = self._text(row, "td.type") or ""
            etabs.append(Etablissement(
                siret=siret,
                adresse=self._text(row, "td.adresse") or "",
                est_siege="siège" in type_cell.lower(),
                statut="ouvert" if statut_cell and "ouvert" in statut_cell.lower() else "fermé",
            ))
        return etabs

    @staticmethod
    def _text(node, selector: str) -> Optional[str]:
        el = node.css_first(selector)
        return el.text(strip=True) if el else None


async def _demo(siren: str, raison_sociale: Optional[str]) -> None:
    import os
    connector = PappersConnector(captcha_api_key=os.environ.get("CAPTCHA_API_KEY", ""))
    print(await connector.fetch_company(siren, raison_sociale))


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "install":
        ensure_dependencies_installed()
    elif len(sys.argv) > 2 and sys.argv[1] == "demo":
        raison = sys.argv[3] if len(sys.argv) > 3 else None
        asyncio.run(_demo(sys.argv[2], raison))
    else:
        print("Usage: python pappers_connector.py [install | demo SIREN [NOM]]")
