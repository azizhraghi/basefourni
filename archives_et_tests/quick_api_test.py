import requests
import sys
import io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# Test 1: ELIS VAL DE MARNE
print("=== Recherche: ELIS VAL DE MARNE ===")
r = requests.get(
    'https://recherche-entreprises.api.gouv.fr/search',
    params={'q': 'ELIS VAL DE MARNE', 'per_page': 10},
    headers={'User-Agent': 'Test/1.0'}
)
data = r.json()
for x in data.get('results', []):
    siege = x.get('siege', {}) or {}
    print(f"  SIREN: {x.get('siren')} | {x.get('nom_complet'):<40} | {siege.get('libelle_commune')} | Statut: {x.get('etat_administratif')}")

# Test 2: ELIS seul
print("\n=== Recherche: ELIS (filtre Val de Marne) ===")
r2 = requests.get(
    'https://recherche-entreprises.api.gouv.fr/search',
    params={'q': 'ELIS', 'per_page': 10, 'code_departement': '94'},
    headers={'User-Agent': 'Test/1.0'}
)
data2 = r2.json()
for x in data2.get('results', []):
    siege = x.get('siege', {}) or {}
    print(f"  SIREN: {x.get('siren')} | {x.get('nom_complet'):<40} | {siege.get('libelle_commune')} | Statut: {x.get('etat_administratif')}")

# Test 3: SIREN 403296593
print("\n=== SIREN 403296593 ===")
r3 = requests.get(
    'https://recherche-entreprises.api.gouv.fr/search',
    params={'q': '403296593', 'per_page': 1},
    headers={'User-Agent': 'Test/1.0'}
)
data3 = r3.json()
for x in data3.get('results', []):
    siege = x.get('siege', {}) or {}
    print(f"  SIREN: {x.get('siren')} | {x.get('nom_complet'):<40}")
    print(f"  Adresse siege: {siege.get('adresse') or siege.get('geo_adresse')}")
    print(f"  APE: {x.get('activite_principale')} | Statut: {x.get('etat_administratif')}")
    print(f"  Forme juridique: {x.get('nature_juridique')} | {x.get('libelle_nature_juridique_entreprise')}")
