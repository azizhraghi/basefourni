# -*- coding: utf-8 -*-
"""
Test ciblé V2 — après corrections :
  1. Infogreffe SIREN 403296593 (LELIEVRE)
  2. Infogreffe raison sociale MAJ (SIREN 775733835 - société ELIS VAL DE MARNE résolue à tort)
  3. Chercher le VRAI SIREN de ELIS VAL DE MARNE
"""
import sys
import os
import io
import time
import requests

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)

def sep(msg): print(f"\n{'='*60}\n  {msg}\n{'='*60}")
def ok(m): print(f"  [OK] {m}")
def warn(m): print(f"  [!]  {m}")
def err(m): print(f"  [X]  {m}")

# ── 1. Trouver le VRAI SIREN d'ELIS VAL DE MARNE ─────────────
sep("1. Recherche precise ELIS VAL DE MARNE")

# Essais avec termes différents
queries = [
    "ELIS VAL DE MARNE",
    "ELIS 94",
    "ELIS CRETEIL",
    "ELIS VITRY",
    "ELIS IVRY",
    "ELIS MATONS",
]

print("\nRecherche via API data.gouv.fr:")
for q in queries:
    try:
        r = requests.get(
            "https://recherche-entreprises.api.gouv.fr/search",
            params={"q": q, "per_page": 3},
            headers={"User-Agent": "Test/1.0"},
            timeout=10
        )
        data = r.json()
        for x in data.get("results", []):
            siege = x.get("siege", {}) or {}
            cp = siege.get("code_postal", "")
            dept = cp[:2] if cp else ""
            nom = x.get("nom_complet", "?")
            print(f"  q='{q}' -> SIREN: {x.get('siren')} | {nom:<40} | CP: {cp} ({dept})")
    except Exception as e:
        err(f"Erreur requête '{q}': {e}")

# Recherche par département 94
print("\nRecherche ELIS dans dept 94 (code_commune):")
try:
    r = requests.get(
        "https://recherche-entreprises.api.gouv.fr/search",
        params={"q": "ELIS", "code_departement": "94", "per_page": 10},
        headers={"User-Agent": "Test/1.0"},
        timeout=10
    )
    data = r.json()
    for x in data.get("results", []):
        siege = x.get("siege", {}) or {}
        siren = x.get("siren")
        nom = x.get("nom_complet", "?")
        adresse = siege.get("adresse") or siege.get("geo_adresse") or ""
        statut = x.get("etat_administratif")
        activite = x.get("activite_principale", "")
        print(f"  SIREN: {siren} | {nom:<35} | {adresse[:40]} | {statut} | APE: {activite}")
except Exception as e:
    err(f"Erreur: {e}")

# ── 2. Test Infogreffe amélioré ───────────────────────────────
sep("2. Test Infogreffe amélioré - SIREN 403296593")

from connectors.infogreffe import InfogreffeConnector

connector = InfogreffeConnector()

print("\nExtraction Infogreffe SIREN 403296593 (LELIEVRE)...")
t0 = time.time()
res = connector.fetch_company(siren="403296593")
elapsed = round(time.time() - t0, 2)

print(f"\nDurée: {elapsed}s")
champs = ["raison_sociale", "siren", "siret_siege", "forme_juridique",
          "adresse_siege", "statut", "date_creation", "capital_social",
          "code_ape", "erreur"]
for c in champs:
    v = res.get(c)
    if v:
        ok(f"{c:<20}: {v}")
    else:
        warn(f"{c:<20}: —")

etabs = res.get("etablissements", [])
print(f"\n  Etablissements: {len(etabs)}")
for e in etabs[:5]:
    print(f"    SIRET: {e.get('siret')} | Adresse: {e.get('adresse')} | Statut: {e.get('statut')}")

remplis = sum(1 for c in ["raison_sociale","siren","siret_siege","forme_juridique","adresse_siege","statut","date_creation","code_ape"] if res.get(c))
print(f"\n  Score: {round(remplis/8*100)}% ({remplis}/8 champs principaux)")
