"""
Connecteur data.gouv.fr — API recherche-entreprises (100% gratuite, sans clé).
URL API : https://recherche-entreprises.api.gouv.fr/search?q={siren}
URL fiche : https://annuaire-entreprises.data.gouv.fr/entreprise/{siren}
"""

import requests
from datetime import datetime
from connectors.base import BaseConnector


class DataGouvConnector(BaseConnector):
    SOURCE_NAME = "data.gouv.fr"
    API_BASE = "https://recherche-entreprises.api.gouv.fr"
    FICHE_BASE = "https://annuaire-entreprises.data.gouv.fr/entreprise"
    TIMEOUT = 10

    def fetch_company(self, siren: str, raison_sociale: str = None) -> dict:
        siren = self._format_siren(siren)
        query = siren if siren else raison_sociale
        if not query:
            return self.empty_result(erreur="SIREN et raison sociale absents")

        fiche_url = f"{self.FICHE_BASE}/{siren}" if siren else None

        try:
            resp = requests.get(
                f"{self.API_BASE}/search",
                params={"q": query, "mtd": "false", "per_page": 1},
                timeout=self.TIMEOUT,
                headers={"User-Agent": "AuditAgent/1.0 (audit interne)"}
            )
            resp.raise_for_status()
            data = resp.json()

            results = data.get("results", [])
            if not results:
                return self.empty_result(
                    url=fiche_url,
                    erreur="Entreprise non trouvée sur data.gouv.fr"
                )

            r = results[0]
            matching = r.get("matching_etablissements", [])
            siege = r.get("siege", {}) or {}

            # Établissements
            etablissements = []
            for etab in r.get("matching_etablissements", []) + r.get("autres_etablissements_ouverts", []):
                siret = etab.get("siret") or etab.get("SIRET")
                statut_etab = "actif" if etab.get("etat_administratif") == "A" else "cessé"
                adresse_etab = self._build_adresse(etab)
                etablissements.append({
                    "siret": siret,
                    "adresse": adresse_etab,
                    "est_siege": etab.get("est_siege", False),
                    "statut": statut_etab,
                    "date_ouverture": etab.get("date_creation"),
                    "date_fermeture": etab.get("date_fermeture"),
                    "enseigne": etab.get("enseigne_1") or etab.get("denomination_usuelle"),
                })

            # Statut global
            statut_global = r.get("etat_administratif")
            if statut_global == "A":
                statut = "actif"
            elif statut_global == "C":
                statut = "cessé"
            else:
                statut = None

            # URL finale utilisée (avec SIREN réel retourné)
            siren_retour = r.get("siren") or siren
            url_reelle = f"{self.FICHE_BASE}/{siren_retour}" if siren_retour else fiche_url

            # Dirigeant
            dirigeant = None
            dirigeants_list = r.get("dirigeants", [])
            if dirigeants_list:
                d = dirigeants_list[0]
                prenom = d.get("prenom") or ""
                nom = d.get("nom") or ""
                dirigeant = f"{prenom} {nom}".strip() or None

            return {
                "raison_sociale": r.get("nom_complet") or r.get("denomination") or None,
                "siren": siren_retour or None,
                "siret_siege": siege.get("siret") or None,
                "forme_juridique": r.get("nature_juridique") or r.get("libelle_nature_juridique_entreprise") or None,
                "adresse_siege": self._build_adresse(siege),
                "statut": statut,
                "date_creation": r.get("date_creation") or None,
                "date_fermeture": r.get("date_cessation_activite") or None,
                "capital_social": r.get("capital_social") or None,
                "code_ape": r.get("activite_principale") or siege.get("activite_principale") or None,
                "dirigeant": dirigeant,
                "etablissements": etablissements,
                "nb_etablissements": r.get("nombre_etablissements") or len(etablissements) or None,
                "nb_etablissements_ouverts": r.get("nombre_etablissements_ouverts"),
                "source": self.SOURCE_NAME,
                "url_source": url_reelle,
                "date_extraction": datetime.now().isoformat(),
                "erreur": None,
            }

        except requests.exceptions.Timeout:
            return self.empty_result(url=fiche_url, erreur="Timeout — data.gouv.fr non joignable")
        except requests.exceptions.RequestException as e:
            return self.empty_result(url=fiche_url, erreur=f"Erreur réseau : {e}")
        except Exception as e:
            return self.empty_result(url=fiche_url, erreur=f"Erreur inattendue : {e}")

    def _build_adresse(self, etab: dict) -> str | None:
        """Construit une adresse normalisée depuis un dict établissement."""
        if not etab:
            return None
        parts = []
        num = etab.get("numero_voie") or ""
        type_v = etab.get("type_voie") or ""
        nom_v = etab.get("libelle_voie") or ""
        cp = etab.get("code_postal") or ""
        ville = etab.get("libelle_commune") or etab.get("commune") or ""
        adresse_complete = etab.get("adresse") or etab.get("geo_adresse")

        if adresse_complete:
            return adresse_complete.upper()

        if nom_v:
            parts.append(f"{num} {type_v} {nom_v}".strip())
        if cp and ville:
            parts.append(f"{cp} {ville}")
        return ", ".join(p for p in parts if p) or None
