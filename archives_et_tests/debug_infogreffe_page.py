# -*- coding: utf-8 -*-
"""
Debug Infogreffe: capture le contenu brut de la page pour analyser
ce qui est disponible (SIRET, statut, date création).
"""
import sys
import os
import io
import asyncio
import random
import re
import json
import time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)

try:
    from config import SCRAPING_DELAY_MIN, SCRAPING_DELAY_MAX, SCRAPING_TIMEOUT
except ImportError:
    SCRAPING_DELAY_MIN, SCRAPING_DELAY_MAX, SCRAPING_TIMEOUT = 3, 8, 30

SIREN_TEST = "403296593"
URL = f"https://www.infogreffe.fr/entreprise/{SIREN_TEST}"

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 Edg/124.0.0.0",
]


async def debug_page():
    from playwright.async_api import async_playwright
    from bs4 import BeautifulSoup

    print(f"Chargement: {URL}")
    print(f"Délai initial: 5s...")
    await asyncio.sleep(5)

    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless=False,  # Visible pour debug
            args=["--disable-blink-features=AutomationControlled", "--no-sandbox"]
        )
        context = await browser.new_context(
            user_agent=random.choice(USER_AGENTS),
            viewport={"width": 1440, "height": 900},
            locale="fr-FR",
            timezone_id="Europe/Paris",
            extra_http_headers={
                "Accept-Language": "fr-FR,fr;q=0.9",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            }
        )
        page = await context.new_page()

        await page.add_init_script("""
            Object.defineProperty(navigator, 'webdriver', {get: () => undefined});
            Object.defineProperty(navigator, 'plugins', {get: () => [1, 2, 3, 4, 5]});
        """)

        print("Navigation vers la page...")
        await page.goto(URL, wait_until="networkidle", timeout=60000)
        await asyncio.sleep(3)

        # Scroll pour charger le contenu
        for _ in range(5):
            await page.evaluate("window.scrollBy(0, window.innerHeight)")
            await asyncio.sleep(0.8)
        await asyncio.sleep(2)

        content = await page.content()
        soup = BeautifulSoup(content, "lxml")
        page_text = soup.get_text(" ", strip=True)

        print(f"\n=== PAGE INFO ===")
        print(f"Taille HTML: {len(content)} octets")
        print(f"Taille texte: {len(page_text)} chars")

        # Chercher les éléments H1-H3
        print("\n=== TITRES ===")
        for tag in soup.find_all(["h1", "h2", "h3"])[:10]:
            t = tag.get_text(strip=True)
            if t:
                print(f"  <{tag.name}>: {t[:100]}")

        # Chercher les SIRETs
        print("\n=== SIRETs dans la page ===")
        siret_re = re.compile(r'\b(\d{14})\b')
        sirens_found = siret_re.findall(page_text)
        for s in set(sirens_found):
            print(f"  SIRET: {s}")

        # Chercher "activit" "statut" "immat"
        print("\n=== MOTS CLÉS (contexte 100 chars) ===")
        keywords = ["activit", "immatricul", "statut", "capital", "siret", "registre",
                    "greffe", "créé", "cree", "date", "kbis"]
        for kw in keywords:
            for m in re.finditer(kw, page_text.lower()):
                start = max(0, m.start()-30)
                end = min(len(page_text), m.end()+80)
                snippet = page_text[start:end].replace('\n', ' ')
                print(f"  [{kw}] ...{snippet}...")
                break  # Un seul exemple par mot clé

        # Scripts JSON embarqués
        print("\n=== SCRIPTS JSON (recherche SIREN/denomination) ===")
        scripts = soup.find_all("script", type="application/ld+json")
        for i, s in enumerate(scripts[:5]):
            try:
                data = json.loads(s.get_text())
                print(f"  JSON-LD {i}: type={data.get('@type')} name={data.get('name')} siren={data.get('identifier')}")
            except Exception:
                pass

        # Scripts inline avec données
        scripts_inline = soup.find_all("script", type=None)
        print(f"\n  Scripts inline: {len(scripts_inline)} trouvés")
        for s in scripts_inline[:20]:
            text = s.get_text() or ""
            if any(kw in text.lower() for kw in ["siren", "siret", "denomination", "entreprise"]):
                if len(text) > 50:
                    # Chercher les valeurs
                    for pattern in [r'"siren"\s*:\s*"?(\d{9})"?', r'"siret"\s*:\s*"?(\d{14})"?',
                                    r'"denomination"\s*:\s*"([^"]+)"', r'"statut"\s*:\s*"([^"]+)"']:
                        m = re.search(pattern, text, re.I)
                        if m:
                            print(f"    Pattern '{pattern}' -> {m.group(1)[:80]}")

        # Sauvegarder l'HTML pour inspection manuelle
        html_path = os.path.join(SCRIPT_DIR, f"debug_infogreffe_{SIREN_TEST}.html")
        with open(html_path, "w", encoding="utf-8", errors="replace") as f:
            f.write(content)
        print(f"\n[OK] HTML sauvegardé: {html_path}")

        # Sauvegarder le texte brut
        txt_path = os.path.join(SCRIPT_DIR, f"debug_infogreffe_{SIREN_TEST}_text.txt")
        with open(txt_path, "w", encoding="utf-8", errors="replace") as f:
            f.write(page_text[:20000])
        print(f"[OK] Texte sauvegardé: {txt_path}")

        await asyncio.sleep(3)
        await browser.close()
        print("\nDebug terminé.")


if __name__ == "__main__":
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    loop.run_until_complete(debug_page())
    loop.close()
