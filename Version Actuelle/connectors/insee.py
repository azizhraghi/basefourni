"""
Connecteur INSEE Sirene — API officielle + fallback scraping.

Mode 1 (si INSEE_API_KEY renseignée) :
  API : https://api.insee.fr/api-sirene/3.11/siren/{siren}
  Clé : https://portail.api.insee.fr (gratuit)

Mode 2 (fallback sans clé) :
  API publique : https://recherche-entreprises.api.gouv.fr (données Sirene)
  Pas de clé requise — données légèrement moins détaillées
"""

import requests
import base64
from datetime import datetime
from connectors.base import BaseConnector

try:
    from config import INSEE_API_KEY
except ImportError:
    INSEE_API_KEY = ""


class INSEEConnector(BaseConnector):
    SOURCE_NAME = "INSEE"
    API_BASE_V3 = "https://api.insee.fr/api-sirene/3.11"
    FALLBACK_API = "https://recherche-entreprises.api.gouv.fr"
    FICHE_URL    = "https://avis-situation-sirene.insee.fr/avisDesituation/pdf/avis?siren={siren}"
    TIMEOUT = 15

    def fetch_company(self, siren: str, raison_sociale: str = None) -> dict:
        siren = self._format_siren(siren)
        if not siren and not raison_sociale:
            return self.empty_result(erreur="SIREN et raison sociale absents")

        if INSEE_API_KEY and siren:
            return self._fetch_with_key(siren)
        else:
            return self._fetch_fallback(siren, raison_sociale)

    # ── Mode 1 : API officielle avec clé ──────────────────────
    def _fetch_with_key(self, siren: str) -> dict:
        url_api = f"{self.API_BASE_V3}/siret?q=siren:{siren}&nombre=1000"
        url_fiche = self.FICHE_URL.format(siren=siren)
        headers = {
            "Authorization": f"Bearer {INSEE_API_KEY}",
            "X-INSEE-Api-Key-Integration": INSEE_API_KEY,
            "Accept": "application/json",
        }
        try:
            resp = requests.get(url_api, headers=headers, timeout=self.TIMEOUT)
            if resp.status_code == 404:
                return self.empty_result(url=url_fiche, erreur="Entreprise non trouvée (INSEE 404)")
            resp.raise_for_status()
            data = resp.json()

            etabs = data.get("etablissements", [])
            if not etabs:
                return self.empty_result(url=url_fiche, erreur="Aucune donnée (liste vide)")
                
            # L'unité légale est incluse dans le premier établissement
            unite = etabs[0].get("uniteLegale", {})
            periode = (unite.get("periodesUniteLegale") or [{}])[0]

            statut_raw = periode.get("etatAdministratifUniteLegale") or unite.get("etatAdministratifUniteLegale")
            statut = "actif" if statut_raw == "A" else ("fermé" if statut_raw == "C" else None)

            siren_retour = unite.get("siren") or siren

            # Établissements
            etablissements = []
            siege_adresse = None
            for etab in etabs:
                periode_etab = (etab.get("periodesEtablissement") or [{}])[0]
                etat_etab = periode_etab.get("etatAdministratifEtablissement")
                statut_etab = "actif" if etat_etab == "A" else "fermé"
                adresse_etab = self._build_adresse_insee(etab.get("adresseEtablissement", {}))
                if etab.get("etablissementSiege", False):
                    siege_adresse = adresse_etab
                # Extract true closure date (earliest consecutive 'F' period)
                date_fermeture = periode_etab.get("dateFin") if etat_etab == "A" else None
                if etat_etab != "A":
                    for p in etab.get("periodesEtablissement", []):
                        if p.get("etatAdministratifEtablissement") == "F":
                            date_fermeture = p.get("dateDebut")
                        else:
                            break

                etablissements.append({
                    "siret": etab.get("siret"),
                    "adresse": adresse_etab,
                    "est_siege": etab.get("etablissementSiege", False),
                    "statut": statut_etab,
                    "date_ouverture": etab.get("dateCreationEtablissement"),
                    "date_fermeture": date_fermeture,
                    "enseigne": periode_etab.get("enseigne1Etablissement"),
                })

            # Siège (recherche le SIRET du siège parmi les établissements)
            siege_siret = None
            siege_etab = next((e for e in etablissements if e["est_siege"]), None)
            if siege_etab:
                siege_siret = siege_etab["siret"]

            return {
                "raison_sociale": (unite.get("denominationUniteLegale") or periode.get("denominationUniteLegale") or
                                   f"{unite.get('nomUniteLegale', '')} {unite.get('prenomUsuelUniteLegale', '')}".strip() or
                                   f"{periode.get('nomUniteLegale', '')} {periode.get('prenomUsuelUniteLegale', '')}".strip() or None),
                "siren": siren_retour,
                "siret_siege": siege_siret or None,
                "forme_juridique": unite.get("categorieJuridiqueUniteLegale") or periode.get("categorieJuridiqueUniteLegale") or None,
                "adresse_siege": siege_adresse,
                "statut": statut,
                "date_creation": unite.get("dateCreationUniteLegale") or None,
                "date_fermeture": periode.get("dateFin") or None,
                "capital_social": periode.get("capitalSocialUniteLegale") or None,
                "code_ape": periode.get("activitePrincipaleUniteLegale") or None,
                "etablissements": etablissements,
                "source": self.SOURCE_NAME,
                "url_source": url_fiche,
                "date_extraction": datetime.now().isoformat(),
                "erreur": None,
            }

        except requests.exceptions.Timeout:
            return self.empty_result(url=url_fiche, erreur="Timeout INSEE API")
        except requests.exceptions.RequestException as e:
            return self._fetch_fallback(siren, None)
        except Exception as e:
            return self.empty_result(url=url_fiche, erreur=f"Erreur : {e}")

    # ── Mode 2 : Fallback sans clé ─────────────────────────────
    def _fetch_fallback(self, siren: str, raison_sociale: str) -> dict:
        query = siren if siren else raison_sociale
        url_fiche = self.FICHE_URL.format(siren=siren) if siren else None
        try:
            resp = requests.get(
                f"{self.FALLBACK_API}/search",
                params={"q": query, "mtd": "false", "per_page": 1},
                timeout=self.TIMEOUT,
                headers={"User-Agent": "AuditAgent/1.0"}
            )
            resp.raise_for_status()
            data = resp.json()
            results = data.get("results", [])
            if not results:
                return self.empty_result(url=url_fiche, erreur="Entreprise non trouvée dans Sirene (fallback)")

            r = results[0]
            siege = r.get("siege", {}) or {}
            statut_global = r.get("etat_administratif")
            statut = "actif" if statut_global == "A" else ("fermé" if statut_global == "C" else None)
            siren_retour = r.get("siren") or siren
            url_reelle = self.FICHE_URL.format(siren=siren_retour) if siren_retour else url_fiche

            etablissements = []
            for etab in r.get("matching_etablissements", []) + r.get("autres_etablissements_ouverts", []):
                statut_etab = "actif" if etab.get("etat_administratif") == "A" else "fermé"
                etablissements.append({
                    "siret": etab.get("siret"),
                    "adresse": etab.get("adresse") or etab.get("geo_adresse"),
                    "est_siege": etab.get("est_siege", False),
                    "statut": statut_etab,
                    "date_ouverture": etab.get("date_creation"),
                    "date_fermeture": etab.get("date_fermeture"),
                    "enseigne": etab.get("enseigne_1"),
                })

            return {
                "raison_sociale": r.get("nom_complet") or r.get("denomination") or None,
                "siren": siren_retour or None,
                "siret_siege": siege.get("siret") or None,
                "forme_juridique": r.get("nature_juridique") or None,
                "adresse_siege": siege.get("adresse") or siege.get("geo_adresse") or None,
                "statut": statut,
                "date_creation": r.get("date_creation") or None,
                "date_fermeture": r.get("date_cessation_activite") or None,
                "capital_social": r.get("capital_social") or None,
                "code_ape": r.get("activite_principale") or siege.get("activite_principale") or None,
                "etablissements": etablissements,
                "source": self.SOURCE_NAME,
                "url_source": url_reelle,
                "date_extraction": datetime.now().isoformat(),
                "erreur": "Données via API publique (clé INSEE non configurée)" if not INSEE_API_KEY else None,
            }

        except Exception as e:
            return self.empty_result(url=url_fiche, erreur=f"Erreur fallback : {e}")

    def _build_adresse_insee(self, adr: dict) -> str | None:
        if not adr:
            return None
        parts = []
        num = adr.get("numeroVoieEtablissement") or ""
        type_v = adr.get("typeVoieEtablissement") or ""
        nom_v = adr.get("libelleVoieEtablissement") or ""
        cp = adr.get("codePostalEtablissement") or ""
        ville = adr.get("libelleCommuneEtablissement") or ""
        if nom_v:
            parts.append(f"{num} {type_v} {nom_v}".strip())
        if cp and ville:
            parts.append(f"{cp} {ville}")
        return ", ".join(p for p in parts if p).upper() or None
