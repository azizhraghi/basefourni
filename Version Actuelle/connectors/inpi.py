"""
Connecteur INPI / Registre National des Entreprises — 100% automatique (API REST).

Utilise l'API REST officielle du RNE :
  Auth : POST https://registre-national-entreprises.inpi.fr/api/sso/login
  Fetch : GET  https://registre-national-entreprises.inpi.fr/api/companies/{siren}

Nécessite INPI_LOGIN et INPI_PASSWORD dans .env
Fallback : données open data via annuaire-entreprises si auth échoue.
"""

import re
import time
import logging
import requests
from datetime import datetime

from connectors.base import BaseConnector

logger = logging.getLogger(__name__)

try:
    from config import INPI_LOGIN, INPI_PASSWORD
except ImportError:
    INPI_LOGIN = ""
    INPI_PASSWORD = ""


class INPIConnector(BaseConnector):
    SOURCE_NAME = "INPI"
    API_BASE = "https://registre-national-entreprises.inpi.fr/api"
    FICHE_BASE = "https://data.inpi.fr/entreprises"
    FALLBACK_API = "https://recherche-entreprises.api.gouv.fr"
    TIMEOUT = 15

    # Token cache (class-level to persist across requests)
    _token: str | None = None
    _token_expiry: float = 0

    def fetch_company(self, siren: str, raison_sociale: str = None) -> dict:
        siren = self._format_siren(siren)
        if not siren and not raison_sociale:
            return self.empty_result(erreur="SIREN et raison sociale absents")

        fiche_url = f"{self.FICHE_BASE}/{siren}" if siren else None

        # Mode 1 : API RNE avec authentification
        if INPI_LOGIN and INPI_PASSWORD and siren:
            result = self._fetch_api(siren)
            if result and not result.get("erreur"):
                return result
            logger.info("[INPI] API RNE échouée, bascule fallback…")

        # Mode 2 : Fallback open data
        return self._fetch_fallback(siren, raison_sociale, fiche_url)

    # ── Authentification INPI ───────────────────────────────
    def _get_token(self) -> str | None:
        """Obtient un JWT token via login/password. Cache le token."""
        # Retourner le token en cache s'il est encore valide
        if INPIConnector._token and time.time() < INPIConnector._token_expiry:
            return INPIConnector._token

        try:
            resp = requests.post(
                f"{self.API_BASE}/sso/login",
                json={"username": INPI_LOGIN, "password": INPI_PASSWORD},
                headers={"Content-Type": "application/json"},
                timeout=self.TIMEOUT,
            )

            if resp.status_code == 200:
                data = resp.json()
                token = data.get("token") or data.get("access_token")
                if token:
                    INPIConnector._token = token
                    # Cache pour 50 minutes (tokens INPI expirent en 60 min)
                    INPIConnector._token_expiry = time.time() + 3000
                    logger.info("[INPI] Authentification réussie")
                    return token

            # Certaines API INPI retournent le token dans le header
            if "Authorization" in resp.headers:
                token = resp.headers["Authorization"].replace("Bearer ", "")
                INPIConnector._token = token
                INPIConnector._token_expiry = time.time() + 3000
                return token

            logger.warning(f"[INPI] Auth échouée : HTTP {resp.status_code}")
            return None

        except Exception as e:
            logger.warning(f"[INPI] Auth erreur : {e}")
            return None

    # ── Mode 1 : API RNE officielle ─────────────────────────
    def _fetch_api(self, siren: str) -> dict:
        fiche_url = f"{self.FICHE_BASE}/{siren}"
        token = self._get_token()
        if not token:
            return self.empty_result(url=fiche_url, erreur="Auth INPI échouée — vérifiez INPI_LOGIN/INPI_PASSWORD dans .env")

        try:
            resp = requests.get(
                f"{self.API_BASE}/companies/{siren}",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/json",
                },
                timeout=self.TIMEOUT,
            )

            if resp.status_code == 404:
                return self.empty_result(url=fiche_url, erreur="Non trouvée sur INPI (404)")
            if resp.status_code == 401:
                # Token expiré, reset et réessayer une fois
                INPIConnector._token = None
                INPIConnector._token_expiry = 0
                token = self._get_token()
                if token:
                    resp = requests.get(
                        f"{self.API_BASE}/companies/{siren}",
                        headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
                        timeout=self.TIMEOUT,
                    )
                else:
                    return self.empty_result(url=fiche_url, erreur="Token INPI expiré, ré-auth échouée")

            resp.raise_for_status()
            data = resp.json()

            return self._parse_api_response(data, siren, fiche_url)

        except requests.exceptions.Timeout:
            return self.empty_result(url=fiche_url, erreur="Timeout INPI API")
        except Exception as e:
            logger.warning(f"[INPI API] Erreur : {e}")
            return self.empty_result(url=fiche_url, erreur=f"Erreur INPI API : {e}")

    def _parse_api_response(self, data: dict, siren: str, fiche_url: str) -> dict:
        """Parse la réponse JSON de l'API INPI RNE."""
        # L'API retourne une structure variable — gestion robuste
        formality = data.get("formality", {})
        content = formality.get("content", {}) if formality else data

        # Identité de l'entreprise
        identity = (
            content.get("personneMorale", {}).get("identite", {})
            or content.get("personnePhysique", {}).get("identite", {})
            or content.get("identity", {})
            or {}
        )

        # Données directes (format API v2)
        entreprise = identity.get("entreprise", {})
        raison = (
            data.get("denomination") or data.get("nom_complet")
            or entreprise.get("denomination") or entreprise.get("nomCommercial")
            or identity.get("denomination") or identity.get("nomCommercial")
            or data.get("names", {}).get("denomination")
            or None
        )

        forme = (
            data.get("forme_juridique") or data.get("nature_juridique")
            or entreprise.get("formeJuridique") or entreprise.get("codeFormeJuridique")
            or identity.get("formeJuridique") or identity.get("codeFormeJuridique")
            or None
        )

        # Adresse siège
        adresse_data = (
            data.get("siege", {}) or content.get("adresseEntreprise", {})
            or identity.get("adresse", {}) or {}
        )
        adresse = self._build_adresse(adresse_data) or data.get("adresse_siege")

        # Statut
        statut_raw = data.get("etat_administratif") or identity.get("etatAdministratif") or ""
        if statut_raw in ("A", "Actif", "actif"):
            statut = "actif"
        elif statut_raw in ("C", "Cessé", "cessé", "Fermé", "fermé", "Radié"):
            statut = "fermé"
        else:
            statut = "actif" if not data.get("date_cessation") else "fermé"

        # Établissements
        etablissements = []
        for etab in data.get("etablissements", []):
            etab_statut = "actif" if etab.get("etat_administratif") in ("A", "Actif", "actif") else "fermé"
            etablissements.append({
                "siret": etab.get("siret"),
                "adresse": self._build_adresse(etab) or etab.get("adresse"),
                "est_siege": etab.get("est_siege", False) or etab.get("etablissement_siege", False),
                "statut": etab_statut,
                "date_ouverture": etab.get("date_creation") or etab.get("dateCreation"),
                "date_fermeture": etab.get("date_fermeture") or etab.get("date_cessation"),
                "enseigne": etab.get("enseigne") or etab.get("enseigne_1"),
            })

        siege_etab = next((e for e in etablissements if e.get("est_siege")), None)

        return {
            "raison_sociale": raison,
            "siren": data.get("siren") or siren,
            "siret_siege": (siege_etab or {}).get("siret") or data.get("siret_siege") or data.get("siret"),
            "forme_juridique": forme,
            "adresse_siege": (siege_etab or {}).get("adresse") or adresse,
            "statut": statut,
            "date_creation": data.get("date_creation") or data.get("dateCreation") or identity.get("dateCreation"),
            "date_fermeture": data.get("date_cessation") or data.get("date_cessation_activite"),
            "capital_social": data.get("capital") or identity.get("capital"),
            "code_ape": data.get("activite_principale") or data.get("code_naf") or identity.get("codeAPE"),
            "dirigeant": None,
            "etablissements": etablissements,
            "source": self.SOURCE_NAME,
            "url_source": fiche_url,
            "date_extraction": datetime.now().isoformat(),
            "erreur": None,
        }

    # ── Mode 2 : Fallback open data ─────────────────────────
    def _fetch_fallback(self, siren: str, raison_sociale: str, fiche_url: str) -> dict:
        """Utilise l'API publique recherche-entreprises comme fallback."""
        query = siren if siren else raison_sociale
        if not query:
            return self.empty_result(url=fiche_url, erreur="Aucune donnée pour la recherche INPI")
        try:
            resp = requests.get(
                f"{self.FALLBACK_API}/search",
                params={"q": query, "mtd": "false", "per_page": 1},
                timeout=self.TIMEOUT,
                headers={"User-Agent": "AuditAgent/2.0"},
            )
            resp.raise_for_status()
            results = resp.json().get("results", [])
            if not results:
                return self.empty_result(url=fiche_url, erreur="Non trouvée (INPI fallback)")

            r = results[0]
            siege = r.get("siege", {}) or {}
            siren_retour = r.get("siren") or siren
            statut_global = r.get("etat_administratif")
            statut = "actif" if statut_global == "A" else ("fermé" if statut_global == "C" else None)

            etablissements = []
            for etab in r.get("matching_etablissements", []):
                etablissements.append({
                    "siret": etab.get("siret"),
                    "adresse": etab.get("adresse") or etab.get("geo_adresse"),
                    "est_siege": etab.get("est_siege", False),
                    "statut": "actif" if etab.get("etat_administratif") == "A" else "fermé",
                    "date_ouverture": etab.get("date_creation"),
                    "date_fermeture": etab.get("date_fermeture"),
                    "enseigne": etab.get("enseigne_1"),
                })

            return {
                "raison_sociale": r.get("nom_complet") or r.get("denomination"),
                "siren": siren_retour,
                "siret_siege": siege.get("siret"),
                "forme_juridique": r.get("nature_juridique"),
                "adresse_siege": siege.get("adresse") or siege.get("geo_adresse"),
                "statut": statut,
                "date_creation": r.get("date_creation"),
                "date_fermeture": r.get("date_cessation_activite"),
                "capital_social": None,
                "code_ape": r.get("activite_principale"),
                "dirigeant": None,
                "etablissements": etablissements,
                "source": self.SOURCE_NAME,
                "url_source": f"{self.FICHE_BASE}/{siren_retour}" if siren_retour else fiche_url,
                "date_extraction": datetime.now().isoformat(),
                "erreur": "Données via fallback open data (auth INPI non configurée)" if not INPI_LOGIN else None,
            }

        except Exception as e:
            return self.empty_result(url=fiche_url, erreur=f"Erreur fallback INPI : {e}")

    @staticmethod
    def _build_adresse(data: dict) -> str | None:
        if not data:
            return None
        # Try pre-built address
        for key in ("adresse", "geo_adresse", "adresseComplete"):
            if data.get(key):
                return str(data[key]).upper()
        # Build from components
        parts = []
        num = data.get("numero_voie") or data.get("numeroVoie") or ""
        type_v = data.get("type_voie") or data.get("typeVoie") or ""
        nom_v = data.get("libelle_voie") or data.get("libelleVoie") or data.get("voie") or ""
        cp = data.get("code_postal") or data.get("codePostal") or ""
        ville = data.get("libelle_commune") or data.get("commune") or data.get("ville") or ""
        if nom_v:
            parts.append(f"{num} {type_v} {nom_v}".strip())
        if cp and ville:
            parts.append(f"{cp} {ville}")
        result = ", ".join(p for p in parts if p)
        return result.upper() if result else None
