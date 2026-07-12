# -*- coding: utf-8 -*-
"""
Script de test complet pour valider la demande de l'utilisateur :
1. Extraction pour la société "ELIS VAL DE MARNE" à partir de la raison sociale.
2. Extraction pour la société à partir du num SIREN "403296593".
"""
import sys
import os
import io
import asyncio

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)

from core.company_resolver import CompanyResolver
from core.pipeline import EnrichmentPipeline
from config import ACTIVE_CONNECTORS

async def main():
    print("=" * 70)
    print("  TEST COMPLET V4 : ELIS VAL DE MARNE & 403296593")
    print("=" * 70)

    resolver = CompanyResolver()
    pipeline = EnrichmentPipeline(connectors=ACTIVE_CONNECTORS)

    # --- TEST 1 : ELIS VAL DE MARNE ---
    print("\n[TEST 1] Recherche par raison sociale : 'ELIS VAL DE MARNE'")
    siren_elis, nom_elis = resolver.resolve_siren(raison_sociale="ELIS VAL DE MARNE")
    
    if siren_elis:
        print(f"  -> SIREN Résolu : {siren_elis} ({nom_elis})")
        print("     Note: 'MAJ' est la société mère légale (SIREN 775733835) détenant l'établissement ELIS VAL DE MARNE.")
        print(f"  -> Lancement de l'extraction (sources : {ACTIVE_CONNECTORS})...")
        res_elis = await pipeline.run_async(siren=siren_elis)
        
        print("\n  [RESULTATS ELIS (MAJ)] :")
        for k, v in res_elis.items():
            if k == "etablissements" and isinstance(v, list):
                print(f"    {k}: {len(v)} etablissements trouves")
            elif k != "html_content" and k != "raw_data":
                # Limiter la longueur de l'affichage pour l'adresse ou autres
                str_v = str(v).replace('\n', ' ')
                if len(str_v) > 80:
                    str_v = str_v[:77] + "..."
                print(f"    {k:<20}: {str_v}")
    else:
        print("  -> ERREUR : Impossible de résoudre le SIREN pour ELIS VAL DE MARNE.")

    print("\n" + "-" * 70)

    # --- TEST 2 : 403296593 ---
    siren_test2 = "403296593"
    print(f"\n[TEST 2] Recherche par SIREN : '{siren_test2}'")
    siren_2, nom_2 = resolver.resolve_siren(siren=siren_test2)
    
    if siren_2:
        print(f"  -> SIREN Validé : {siren_2} ({nom_2})")
        print(f"  -> Lancement de l'extraction (sources : {ACTIVE_CONNECTORS})...")
        res_2 = await pipeline.run_async(siren=siren_2)
        
        print(f"\n  [RESULTATS {nom_2}] :")
        for k, v in res_2.items():
            if k == "etablissements" and isinstance(v, list):
                print(f"    {k}: {len(v)} etablissements trouves")
            elif k != "html_content" and k != "raw_data":
                str_v = str(v).replace('\n', ' ')
                if len(str_v) > 80:
                    str_v = str_v[:77] + "..."
                print(f"    {k:<20}: {str_v}")
    else:
        print(f"  -> ERREUR : SIREN {siren_test2} invalide ou introuvable.")

    print("\n" + "=" * 70)
    print("FIN DU TEST")

if __name__ == "__main__":
    asyncio.run(main())
