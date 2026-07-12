"""
Normalisation des données textuelles pour comparaison équitable.
Opérations : majuscules, suppression accents, espaces, ponctuation.
"""

import re
import unicodedata


def normalize_text(value: str | None) -> str | None:
    """
    Normalise un texte pour comparaison :
    - Majuscules
    - Suppression des accents
    - Suppression de la ponctuation superflue
    - Espaces multiples → espace simple
    - Strip
    """
    if value is None:
        return None
    # Supprimer les accents
    nfkd = unicodedata.normalize("NFKD", str(value))
    without_accents = "".join(c for c in nfkd if not unicodedata.combining(c))
    # Majuscules
    upper = without_accents.upper()
    # Supprimer caractères spéciaux sauf lettres, chiffres, espaces, tirets
    cleaned = re.sub(r"[^\w\s\-]", " ", upper)
    # Normaliser espaces multiples
    normalized = re.sub(r"\s+", " ", cleaned).strip()
    return normalized or None


def normalize_siren(value: str | int | None) -> str | None:
    """Normalise un SIREN : 9 chiffres, strip."""
    if value is None:
        return None
    s = re.sub(r"\D", "", str(value))
    return s if len(s) == 9 else None


def normalize_siret(value: str | int | None) -> str | None:
    """Normalise un SIRET : 14 chiffres."""
    if value is None:
        return None
    s = re.sub(r"\D", "", str(value))
    return s if len(s) == 14 else None


def normalize_adresse(value: str | None) -> str | None:
    """Normalise une adresse postale."""
    if not value:
        return None
    # Suppression des compléments d'adresse courants avant comparaison
    cleaned = re.sub(r"\b(CHEZ|C/O|BP|CS|CEDEX|TSA)\b.*", "", normalize_text(value) or "")
    return cleaned.strip() or None


def normalize_statut(value: str | None) -> str | None:
    """Normalise un statut : 'actif' | 'cessé' | None."""
    if value is None:
        return None
    v = str(value).lower().strip()
    if any(x in v for x in ["actif", "activ", "ouvert", "a"]):
        return "actif"
    if any(x in v for x in ["cesse", "cessé", "ferm", "radi", "dissol", "liqui", "c"]):
        return "cessé"
    return None


def normalize_forme_juridique(value: str | None) -> str | None:
    """Normalise une forme juridique (expanse les abréviations courantes ou convertit les codes INSEE)."""
    if not value:
        return None
        
    value_str = str(value).strip().upper()
    
    # Mapping des codes INSEE (Nomenclature des catégories juridiques)
    INSEE_CODES = {
        "1000": "ENTREPRENEUR INDIVIDUEL",
        "2110": "INDIVISION ENTRE PERSONNES PHYSIQUES",
        "5498": "EURL",
        "5499": "SARL",
        "5599": "SA",
        "5710": "SAS",
        "5720": "SASU",
        "5202": "SNC",
        "6540": "SCI",
        "6599": "SOCIETE CIVILE",
        "6533": "SOCIETE CIVILE D'EXPLOITATION AGRICOLE",
        "7120": "SYNDICAT DE COPROPRIETE",
        "7210": "COMMUNE",
        "7313": "SECTION DE COMMUNE",
        "7346": "COMMUNAUTE D'AGGLOMERATION",
        "8110": "ETAT",
        "9220": "ASSOCIATION DECLAREE",
        "9260": "ASSOCIATION NON DECLAREE",
    }
    
    # Si c'est un code pur numérique, on le traduit
    if value_str in INSEE_CODES:
        return INSEE_CODES[value_str]

    ABBREV = {
        "SAS": "SOCIETE PAR ACTIONS SIMPLIFIEE",
        "SASU": "SOCIETE PAR ACTIONS SIMPLIFIEE UNIPERSONNELLE",
        "SARL": "SOCIETE A RESPONSABILITE LIMITEE",
        "SA":   "SOCIETE ANONYME",
        "SNC":  "SOCIETE EN NOM COLLECTIF",
        "SCI":  "SOCIETE CIVILE IMMOBILIERE",
        "SC":   "SOCIETE CIVILE",
        "GIE":  "GROUPEMENT D INTERET ECONOMIQUE",
        "EURL": "ENTREPRISE UNIPERSONNELLE A RESPONSABILITE LIMITEE",
        "EI":   "ENTREPRISE INDIVIDUELLE",
        "EIRL": "ENTREPRISE INDIVIDUELLE A RESPONSABILITE LIMITEE",
        "MICRO": "MICRO ENTREPRENEUR",
    }
    norm = normalize_text(value_str) or ""
    
    # 1) Vérifier si la valeur est une abréviation connue
    for abbrev, full in ABBREV.items():
        if norm == abbrev or norm.startswith(abbrev + " "):
            return abbrev
    
    # 2) Vérifier si la valeur est une forme développée → retourner l'abréviation
    for abbrev, full in ABBREV.items():
        if norm == full or norm.startswith(full):
            return abbrev
            
    # Si on tombe sur un code non mappé
    if norm.isdigit() and len(norm) == 4:
        return f"CODE INSEE {norm}"
        
    return norm


def normalize_result(result: dict) -> dict:
    """Normalise tous les champs d'un résultat connecteur pour comparaison."""
    return {
        **result,
        "_norm_raison_sociale":  normalize_text(result.get("raison_sociale")),
        "_norm_siren":           normalize_siren(result.get("siren")),
        "_norm_siret_siege":     normalize_siret(result.get("siret_siege")),
        "_norm_forme_juridique": normalize_forme_juridique(result.get("forme_juridique")),
        "_norm_adresse_siege":   normalize_adresse(result.get("adresse_siege")),
        "_norm_statut":          normalize_statut(result.get("statut")),
    }
