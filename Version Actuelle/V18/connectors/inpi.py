"""
Connecteur INPI / Registre National des Entreprises (RNE) — API REST.

Authentification SSO puis requêtes sur l'API RNE.
Plus besoin de Playwright ni de scraping.

Sources :
  - API RNE : https://registre-national-entreprises.inpi.fr/api/companies/{siren}
  - SSO    : https://registre-national-entreprises.inpi.fr/api/sso/login

Si l'authentification échoue ou que l'API ne répond pas, retourne empty_result.
"""

import json
import time
from datetime import datetime

import requests
from connectors.base import BaseConnector

try:
    from config import INPI_LOGIN, INPI_PASSWORD
except ImportError:
    INPI_LOGIN = None
    INPI_PASSWORD = None


class INPIConnector(BaseConnector):
    SOURCE_NAME = "INPI"
    API_BASE = "https://registre-national-entreprises.inpi.fr/api"
    SSO_URL = f"{API_BASE}/sso/login"
    COMPANIES_URL = f"{API_BASE}/companies"
    FICHE_URL = "https://data.inpi.fr/entreprises/{siren}"
    TIMEOUT = 20

    # Session / token cache
    _session: requests.Session | None = None
    _token: str | None = None
    _token_expires: float = 0

    def _ensure_session(self) -> requests.Session:
        if self._session is None:
            self._session = requests.Session()
            self._session.headers.update({
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
                "Accept": "application/json",
                "Origin": "https://registre-national-entreprises.inpi.fr",
                "Referer": "https://registre-national-entreprises.inpi.fr/",
            })
        return self._session

    def _login(self) -> str | None:
        if not INPI_LOGIN or not INPI_PASSWORD:
            return None
        if self._token and time.time() < self._token_expires - 60:
            return self._token

        try:
            resp = self._ensure_session().post(
                self.SSO_URL,
                json={"username": INPI_LOGIN, "password": INPI_PASSWORD},
                timeout=self.TIMEOUT,
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            token = data.get("token")
            if token:
                self._token = token
                self._token_expires = time.time() + 3600
                return token
        except Exception:
            pass
        return None

    def fetch_company(self, siren: str, raison_sociale: str = None) -> dict:
        siren = self._format_siren(siren)
        fiche_url = self.FICHE_URL.format(siren=siren) if siren else None

        if not siren:
            return self.empty_result(url=fiche_url, erreur="SIREN requis pour INPI")

        token = self._login()
        if not token:
            return self.empty_result(url=fiche_url, erreur="Authentification INPI échouée (vérifiez INPI_LOGIN/PASSWORD)")

        try:
            resp = self._ensure_session().get(
                f"{self.COMPANIES_URL}/{siren}",
                headers={"Authorization": f"Bearer {token}"},
                timeout=self.TIMEOUT,
            )

            if resp.status_code == 401:
                token = self._login()
                if not token:
                    return self.empty_result(url=fiche_url, erreur="Token INPI invalide et re-login échoué")
                resp = self._ensure_session().get(
                    f"{self.COMPANIES_URL}/{siren}",
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=self.TIMEOUT,
                )

            if resp.status_code == 404:
                return self.empty_result(url=fiche_url, erreur="Entreprise non trouvée sur INPI (404)")
            if resp.status_code != 200:
                return self.empty_result(url=fiche_url, erreur=f"API INPI a retourné {resp.status_code}")

            data = resp.json()
            return self._extract_data(data, siren, fiche_url)

        except requests.exceptions.Timeout:
            return self.empty_result(url=fiche_url, erreur="Timeout API INPI")
        except requests.exceptions.ConnectionError:
            return self.empty_result(url=fiche_url, erreur="Connexion INPI impossible")
        except Exception as e:
            return self.empty_result(url=fiche_url, erreur=f"Erreur API INPI : {e}")

    def _build_adresse(self, adr: dict | None) -> str | None:
        if not adr:
            return None
        parts = []
        voie = adr.get("voie") or ""
        cp = adr.get("codePostal") or ""
        commune = adr.get("commune") or ""
        if voie:
            parts.append(voie)
        if cp and commune:
            parts.append(f"{cp} {commune}")
        return ", ".join(p for p in parts if p).strip().upper() or None

    def _extract_data(self, data: dict, siren: str, fiche_url: str) -> dict:
        formality = data.get("formality", {}) or {}
        content = formality.get("content", {}) or {}
        pm = content.get("personneMorale", {}) or {}
        identite = pm.get("identite", {}) or {}
        entreprise = identite.get("entreprise", {}) or {}

        denomination = (entreprise.get("denomination") or None)
        if not denomination:
            return self.empty_result(url=fiche_url, erreur="Données entreprise INPI non trouvées")

        siren_retour = data.get("siren") or entreprise.get("siren") or siren
        forme_juridique = entreprise.get("formeJuridique") or None
        code_ape = entreprise.get("codeApe") or None
        date_creation = entreprise.get("dateImmat") or None
        nic_siege = entreprise.get("nicSiege") or None
        siege_siret = f"{siren_retour}{nic_siege}" if siren_retour and nic_siege else None

        # Établissements
        ep = pm.get("etablissementPrincipal", {}) or {}
        ep_desc = ep.get("descriptionEtablissement", {}) or {}
        autres = pm.get("autresEtablissements", []) or []

        etablissements = []
        statut_global = None

        def _extract_etab(desc: dict, is_siege: bool) -> dict | None:
            nonlocal statut_global
            if not desc or not isinstance(desc, dict):
                return None
            siret_e = desc.get("siret")
            if not siret_e:
                return None
            st_raw = (desc.get("statutPourFormalite") or "").lower()
            # Statut: "actif" si pas de date de fermeture
            date_ferm = desc.get("dateEffetFermeture")
            st = "fermé" if date_ferm else "actif"
            if st == "actif":
                statut_global = "actif"
            enseigne = desc.get("enseigne") or desc.get("nomCommercial")
            adr = self._build_adresse(desc.get("adresse") or ep.get("adresse") or {})
            return {
                "siret": siret_e,
                "adresse": adr,
                "est_siege": is_siege,
                "statut": st,
                "date_fermeture": date_ferm,
                "enseigne": enseigne,
            }

        # Principal (siège)
        principal = _extract_etab(ep_desc, is_siege=True)
        if principal:
            etablissements.append(principal)
            if not siege_siret:
                siege_siret = principal["siret"]

        # Autres établissements
        for ae in autres:
            desc = ae.get("descriptionEtablissement", {}) if isinstance(ae, dict) else {}
            e = _extract_etab(desc, is_siege=False)
            if e:
                etablissements.append(e)

        # Adresse du siège
        adresse_siege = None
        siege = next((e for e in etablissements if e["est_siege"]), None)
        if siege:
            adresse_siege = siege.get("adresse")

        return {
            "raison_sociale": denomination,
            "siren": siren_retour,
            "siret_siege": siege_siret,
            "forme_juridique": forme_juridique,
            "adresse_siege": adresse_siege,
            "statut": statut_global or "fermé",
            "date_creation": date_creation,
            "date_fermeture": None,
            "capital_social": None,
            "code_ape": code_ape,
            "etablissements": etablissements,
            "source": self.SOURCE_NAME,
            "url_source": fiche_url,
            "date_extraction": datetime.now().isoformat(),
            "erreur": None,
        }
