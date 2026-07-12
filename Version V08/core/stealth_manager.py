"""
Stealth Manager V3 — Anti-détection pour Playwright + curl_cffi
===============================================================
Intègre ULTRA_STEALTH_JS (stealth-browser) dans les connecteurs Playwright
et curl_cffi (TLS impersonation) pour les appels API.

Installation requise :
  pip install 'stealth-browser[all]' curl-cffi

Utilisation :
  from core.stealth_manager import patch_playwright_page, StealthAPI
"""

import asyncio
import random
import logging

logger = logging.getLogger(__name__)

_ULTRA_STEALTH_JS = None

def get_ultra_stealth_js() -> str:
    global _ULTRA_STEALTH_JS
    if _ULTRA_STEALTH_JS is not None:
        return _ULTRA_STEALTH_JS
    try:
        from stealth_browser.stealth import ULTRA_STEALTH_JS
        _ULTRA_STEALTH_JS = ULTRA_STEALTH_JS
        logger.info("ULTRA_STEALTH_JS loaded (%d bytes)", len(ULTRA_STEALTH_JS))
    except ImportError:
        _ULTRA_STEALTH_JS = ""
        logger.warning("stealth-browser non installe — ULTRA_STEALTH_JS indisponible")
    return _ULTRA_STEALTH_JS


async def patch_playwright_page(page, private: bool = True):
    """Injecte ULTRA_STEALTH_JS + anti-détection sur une page Playwright."""
    js = get_ultra_stealth_js()
    if js:
        await page.add_init_script(js)
    await page.add_init_script("""
        Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
        Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
        Object.defineProperty(navigator, 'languages', {get: () => ['fr-FR', 'fr', 'en-US', 'en']});
    """)
    if private:
        try:
            await page.context.clear_cookies()
        except Exception:
            pass


async def stealth_browser_context(browser, viewport: tuple = None):
    """Crée un context Playwright avec paramètres anti-détection."""
    if viewport is None:
        viewport = (random.choice([1440, 1366, 1920]), random.choice([900, 768, 1080]))
    context = await browser.new_context(
        user_agent=random.choice([
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:126.0) Gecko/20100101 Firefox/126.0",
        ]),
        viewport={"width": viewport[0], "height": viewport[1]},
        locale="fr-FR",
        timezone_id="Europe/Paris",
    )
    try:
        await context.clear_cookies()
    except Exception:
        pass
    return context


class StealthAPI:
    """curl_cffi pour les appels API (TLS impersonation Chrome 131)."""

    @staticmethod
    def get(url: str, params: dict = None, headers: dict = None, timeout: int = 15) -> dict:
        try:
            from curl_cffi import requests as curl_requests
            resp = curl_requests.get(
                url,
                params=params,
                headers=headers or {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
                impersonate="chrome131",
                timeout=timeout,
            )
            return {"status": resp.status_code, "data": resp.json(), "raw": resp.text}
        except ImportError:
            import requests
            resp = requests.get(url, params=params, headers=headers, timeout=timeout)
            return {"status": resp.status_code, "data": resp.json(), "raw": resp.text}
        except Exception as e:
            return {"status": 0, "error": str(e), "data": None, "raw": None}

    @staticmethod
    def get_text(url: str, params: dict = None, headers: dict = None, timeout: int = 15) -> str:
        try:
            from curl_cffi import requests as curl_requests
            resp = curl_requests.get(
                url, params=params, headers=headers,
                impersonate="chrome131", timeout=timeout,
            )
            return resp.text
        except ImportError:
            import requests
            resp = requests.get(url, params=params, headers=headers, timeout=timeout)
            return resp.text
        except Exception as e:
            return ""
