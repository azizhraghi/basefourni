"""
Connecteur INPI / Registre National des Entreprises (RNE).
Utilise cloakbrowser (stealth) pour scraper la fiche entreprise.

Sources :
  - RNE : https://registre-national-entreprises.inpi.fr/companies/{siren}
  - data.inpi.fr : https://data.inpi.fr/entreprises/{siren}

Si le scraping échoue (Cloudflare), retourne empty_result.
"""

import asyncio
import json
import random
import re
from datetime import datetime
from connectors.base import BaseConnector

try:
    from config import SCRAPING_DELAY_MIN, SCRAPING_DELAY_MAX, HEADLESS_BROWSER, PRIVATE_BROWSING, INPI_LOGIN, INPI_PASSWORD
except ImportError:
    SCRAPING_DELAY_MIN = 3
    SCRAPING_DELAY_MAX = 8
    HEADLESS_BROWSER = True
    PRIVATE_BROWSING = True
    INPI_LOGIN = None
    INPI_PASSWORD = None


class INPIConnector(BaseConnector):
    SOURCE_NAME = "INPI"
    FICHE_BASE = "https://data.inpi.fr/entreprises"
    RNE_BASE = "https://registre-national-entreprises.inpi.fr/companies"
    LOGIN_URL = "https://data.inpi.fr/login"
    TIMEOUT_MS = 30000

    USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_5) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    ]

    def fetch_company(self, siren: str, raison_sociale: str = None) -> dict:
        siren = self._format_siren(siren)
        fiche_url = f"{self.FICHE_BASE}/{siren}" if siren else None

        if not siren:
            return self.empty_result(url=fiche_url, erreur="SIREN requis pour INPI")

        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            result = loop.run_until_complete(self._scrape_async(siren, fiche_url))
            loop.close()
            return result
        except Exception as e:
            return self.empty_result(url=fiche_url, erreur=f"Erreur scraping INPI : {e}")

    async def _scrape_async(self, siren: str, fiche_url: str) -> dict:
        from playwright.async_api import async_playwright

        await asyncio.sleep(random.uniform(SCRAPING_DELAY_MIN, SCRAPING_DELAY_MAX))

        async with async_playwright() as p:
            extra_args = ["--no-sandbox", "--disable-blink-features=AutomationControlled"]
            if PRIVATE_BROWSING:
                extra_args += ["--incognito", "--disable-cache", "--disable-cookies"]

            browser = await p.chromium.launch(
                headless=HEADLESS_BROWSER,
                args=extra_args
            )
            context = await browser.new_context(
                user_agent=random.choice(self.USER_AGENTS),
                viewport={"width": random.choice([1440, 1366, 1920]), "height": random.choice([900, 768, 1080])},
                locale="fr-FR",
                timezone_id="Europe/Paris",
                extra_http_headers={"Accept-Language": "fr-FR,fr;q=0.9"},
            )
            if PRIVATE_BROWSING:
                await context.clear_cookies()
            page = await context.new_page()

            await page.add_init_script("""
                Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
                Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
                Object.defineProperty(navigator, 'languages', {get: () => ['fr-FR', 'fr', 'en-US', 'en']});
                Object.defineProperty(navigator, 'hardwareConcurrency', {get: () => 8});
                window.chrome = { runtime: {}, loadTimes: function() {}, csi: function() {} };
                delete window.__playwright;
            """)

            try:
                if INPI_LOGIN and INPI_PASSWORD:
                    try:
                        await self._login_inpi(page)
                    except Exception as e:
                        print(f"[INPI] Login échoué, tentative sans auth : {e}")

                resp = await page.goto(fiche_url, wait_until="domcontentloaded", timeout=self.TIMEOUT_MS)

                if await self._is_blocked(page):
                    await browser.close()
                    return self.empty_result(url=fiche_url, erreur="Accès INPI bloqué par Cloudflare")

                if resp and resp.status in (404, 500):
                    await browser.close()
                    return self.empty_result(url=fiche_url, erreur="Entreprise non trouvée sur INPI")

                try:
                    await page.wait_for_selector("h1, [class*='company'], [class*='entreprise'], [class*='identity']", timeout=15000)
                except Exception:
                    pass

                await page.evaluate("window.scrollTo(0, document.body.scrollHeight)")
                await asyncio.sleep(1.5)

                content = await page.content()
                await browser.close()
                return self._extract_data(content, siren, fiche_url)

            except Exception as e:
                await browser.close()
                return self.empty_result(url=fiche_url, erreur=f"Erreur scraping INPI : {e}")

    async def _is_blocked(self, page) -> bool:
        content = await page.content()
        markers = ["captcha", "recaptcha", "hcaptcha", "cf-challenge", "turnstile", "just a moment"]
        return any(m in content.lower() for m in markers)

    async def _login_inpi(self, page) -> None:
        try:
            await page.goto(self.LOGIN_URL, wait_until="domcontentloaded", timeout=self.TIMEOUT_MS)
        except Exception:
            pass

        await asyncio.sleep(2)

        email_selectors = [
            "input[type='email']",
            "input[name='email']",
            "input[name='login']",
            "input[id='email']",
            "input[id='login']",
            "input[placeholder*='mail']",
            "input[placeholder*='identifiant']",
        ]
        email_input = None
        for sel in email_selectors:
            try:
                email_input = await page.wait_for_selector(sel, timeout=3000)
                if email_input:
                    break
            except Exception:
                continue

        if email_input:
            await email_input.fill(INPI_LOGIN)
        else:
            raise Exception("Champ email/login non trouvé")

        pass_selectors = [
            "input[type='password']",
            "input[name='password']",
            "input[id='password']",
        ]
        pass_input = None
        for sel in pass_selectors:
            try:
                pass_input = await page.wait_for_selector(sel, timeout=3000)
                if pass_input:
                    break
            except Exception:
                continue

        if pass_input:
            await pass_input.fill(INPI_PASSWORD)
        else:
            raise Exception("Champ mot de passe non trouvé")

        submit_selectors = [
            "button[type='submit']",
            "input[type='submit']",
            "button:has-text('Se connecter')",
            "button:has-text('Connexion')",
            "button:has-text('Sign in')",
            "a:has-text('Se connecter')",
        ]
        submitted = False
        for sel in submit_selectors:
            try:
                btn = await page.query_selector(sel)
                if btn:
                    await btn.click()
                    submitted = True
                    break
            except Exception:
                continue

        if not submitted:
            await page.keyboard.press("Enter")

        await asyncio.sleep(3)

    def _extract_data(self, content: str, siren: str, fiche_url: str) -> dict:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(content, "lxml")
        text = soup.get_text(" ", strip=True)

        raison = None
        h1 = soup.find("h1")
        if h1:
            raison = h1.get_text(strip=True) or None

        statut = None
        tl = text.lower()
        if "actif" in tl or "active" in tl or "immatricul" in tl:
            statut = "actif"
        if "radié" in tl or "fermé" in tl or "cessé" in tl or "dissolution" in tl:
            statut = "cessé"

        forme = None
        for label in ["forme juridique", "statut juridique", "nature juridique"]:
            m = re.search(label + r'\s*:?\s*([^\n]{2,60})', text[:3000], re.I)
            if m:
                forme = m.group(1).strip()
                break

        adresse = None
        cp_match = re.search(r'\b(\d{5})\b', text)
        if cp_match:
            idx = text[:cp_match.start()].rfind(",")
            if idx > 0:
                adresse = text[max(0, idx - 80):cp_match.end() + 30].strip().upper()
            else:
                adresse = text[max(0, cp_match.start() - 100):cp_match.end() + 30].strip().upper()

        etablissements = []
        siret_pattern = re.compile(r'\b(\d{14})\b')
        for table in soup.find_all("table"):
            for row in table.find_all("tr")[1:]:
                cols = row.find_all(["td", "th"])
                row_text = " ".join(c.get_text(strip=True) for c in cols)
                sm = siret_pattern.search(row_text)
                if sm:
                    st_etab = "cessé" if re.search(r"ferm|radi|clos", row_text, re.I) else "actif"
                    is_siege = bool(re.search(r"si[eè]ge|principal", row_text, re.I))
                    etablissements.append({
                        "siret": sm.group(1),
                        "adresse": cols[1].get_text(strip=True) if len(cols) > 1 else None,
                        "est_siege": is_siege,
                        "type": "Principal" if is_siege else "Secondaire",
                        "statut": st_etab,
                        "date_fermeture": None,
                        "enseigne": None,
                    })

        if not raison:
            return self.empty_result(url=fiche_url, erreur="Données INPI non trouvées sur la page")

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
            "url_source": fiche_url,
            "date_extraction": datetime.now().isoformat(),
            "erreur": "Extraction via scraping INPI",
        }
