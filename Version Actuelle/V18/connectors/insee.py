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
from datetime import datetime
from connectors.base import BaseConnector

try:
    from config import INSEE_API_KEY, INSEE_API_SECRET, INSEE_API_INTEGRATION_KEY
except ImportError:
    INSEE_API_KEY = ""
    INSEE_API_SECRET = ""
    INSEE_API_INTEGRATION_KEY = ""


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

        if INSEE_API_INTEGRATION_KEY and siren:
            return self._fetch_with_integration_key(siren)
        elif INSEE_API_KEY and INSEE_API_SECRET and siren:
            return self._fetch_with_oauth2(siren)
        else:
            return self._fetch_fallback(siren, raison_sociale)

    # ── Mode 1A : API officielle avec clé d'intégration (X-INSEE-Api-Key-Integration) ─
    def _fetch_with_integration_key(self, siren: str) -> dict:
        url_api = f"{self.API_BASE_V3}/siret?q=siren:{siren}"
        url_fiche = self.FICHE_URL.format(siren=siren)
        headers = {
            "X-INSEE-Api-Key-Integration": INSEE_API_INTEGRATION_KEY,
            "Accept": "application/json",
        }
        try:
            resp = requests.get(url_api, headers=headers, timeout=self.TIMEOUT)
            if resp.status_code == 404:
                return self.empty_result(url=url_fiche, erreur="Entreprise non trouvée (INSEE 404)")
            resp.raise_for_status()
            return self._parse_siret_response(resp.json(), siren, url_fiche)
        except requests.exceptions.Timeout:
            return self.empty_result(url=url_fiche, erreur="Timeout INSEE API")
        except requests.exceptions.RequestException as e:
            return self.empty_result(url=url_fiche, erreur=f"INSEE API error: {e}")
        except Exception as e:
            return self.empty_result(url=url_fiche, erreur=f"Erreur INSEE : {e}")

    # ── OAuth2 : obtenir un token ─────────────────────────────
    def _get_token(self) -> str | None:
        if not INSEE_API_SECRET:
            return None
        try:
            resp = requests.post(
                "https://api.insee.fr/token",
                data={"grant_type": "client_credentials"},
                auth=(INSEE_API_KEY, INSEE_API_SECRET),
                headers={"Accept": "application/json"},
                timeout=self.TIMEOUT,
            )
            resp.raise_for_status()
            return resp.json().get("access_token")
        except Exception:
            return None

    # ── Mode 1B : API officielle avec OAuth2 ──────────────────
    def _fetch_with_oauth2(self, siren: str) -> dict:
        token = self._get_token()
        if not token:
            return self._fetch_fallback(siren, None)

        url_api = f"{self.API_BASE_V3}/siret?q=siren:{siren}"
        url_fiche = self.FICHE_URL.format(siren=siren)
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
        }
        try:
            resp = requests.get(url_api, headers=headers, timeout=self.TIMEOUT)
            if resp.status_code == 404:
                return self.empty_result(url=url_fiche, erreur="Entreprise non trouvée (INSEE 404)")
            resp.raise_for_status()
            return self._parse_siret_response(resp.json(), siren, url_fiche)
        except requests.exceptions.Timeout:
            return self.empty_result(url=url_fiche, erreur="Timeout INSEE API")
        except requests.exceptions.RequestException as e:
            return self._fetch_fallback(siren, None)
        except Exception as e:
            return self.empty_result(url=url_fiche, erreur=f"Erreur : {e}")

    # ── Parse la réponse JSON de l'API SIRET (commun aux modes 1A et 1B) ─
    def _parse_siret_response(self, data: dict, siren: str, url_fiche: str) -> dict:
        etabs = data.get("etablissements", [])
        if not etabs:
            return self.empty_result(url=url_fiche, erreur="Aucune donnée (liste vide)")

        # uniteLegale dans la réponse /siret N'A PAS periodesUniteLegale
        unite = etabs[0].get("uniteLegale", {})
        siren_retour = etabs[0].get("siren") or unite.get("siren") or siren

        denomination = unite.get("denominationUniteLegale")
        if not denomination:
            periodes_ul = unite.get("periodesUniteLegale") or []
            if periodes_ul:
                denomination = periodes_ul[0].get("denominationUniteLegale")

        statut_raw = unite.get("etatAdministratifUniteLegale")
        statut = "actif" if statut_raw == "A" else ("fermé" if statut_raw == "C" else None)

        forme_juridique = unite.get("categorieJuridiqueUniteLegale")
        date_creation = unite.get("dateCreationUniteLegale")
        code_ape = unite.get("activitePrincipaleUniteLegale")

        # Le siège est identifié par nicSiegeUniteLegale (pas dans la 1ère page du /siret)
        siege_nic = unite.get("nicSiegeUniteLegale")
        siege_siret = f"{siren_retour}{siege_nic}" if siren_retour and siege_nic else None

        etablissements = []
        siege_adresse = None

        for etab in etabs:
            periode_etab = (etab.get("periodesEtablissement") or [{}])[0]
            etat_etab = periode_etab.get("etatAdministratifEtablissement")
            statut_etab = "actif" if etat_etab == "A" else "fermé"
            adresse_etab = self._build_adresse_insee(etab.get("adresseEtablissement", {}))

            est_siege = etab.get("etablissementSiege", False) or (siege_siret and etab.get("siret") == siege_siret)
            if est_siege:
                siege_adresse = adresse_etab

            etablissements.append({
                "siret": etab.get("siret"),
                "adresse": adresse_etab,
                "est_siege": est_siege,
                "statut": statut_etab,
                "date_fermeture": periode_etab.get("dateFin"),
                "enseigne": periode_etab.get("enseigne1Etablissement"),
            })

        return {
            "raison_sociale": denomination or None,
            "siren": siren_retour,
            "siret_siege": siege_siret,
            "forme_juridique": forme_juridique,
            "adresse_siege": siege_adresse,
            "statut": statut,
            "date_creation": date_creation,
            "date_fermeture": None,
            "capital_social": None,
            "code_ape": code_ape,
            "etablissements": etablissements,
            "source": self.SOURCE_NAME,
            "url_source": url_fiche,
            "date_extraction": datetime.now().isoformat(),
            "erreur": "Données INSEE API (clé d'intégration)" if INSEE_API_INTEGRATION_KEY else None,
        }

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
