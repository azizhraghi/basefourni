"""
Normalisation des données textuelles pour comparaison équitable.
Opérations : majuscules, suppression accents, espaces, ponctuation.
"""

import re
import unicodedata
import os

def _load_cj_codes():
    try:
        import xlrd
        path = os.path.join(os.path.dirname(__file__), "..", "cj_septembre_2022.xls")
        wb = xlrd.open_workbook(path)
        ws = wb.sheet_by_name("Niveau III")
        codes = {}
        for r in range(4, ws.nrows):
            code = str(ws.cell_value(r, 0)).strip()
            lib = str(ws.cell_value(r, 1)).strip()
            if code and lib:
                codes[code] = lib.upper()
        return codes
    except Exception:
        return {}

CJ_CODES = _load_cj_codes()


INPI_CODES_ABREV = {
    "3120": "STE", "3220": "STE", "4110": "EPIC", "4120": "EPIC",
    "4140": "EPIC", "4150": "REGI", "4160": "BDF", "5191": "SCCP",
    "5192": "SCCP", "5193": "SCCP", "5194": "SCCP", "5195": "SCCP",
    "5196": "SCCP", "5202": "SNC", "5203": "SNC", "5306": "SCOM",
    "5307": "SCOM", "5308": "SCOM", "5309": "SCOM", "5370": "SCOM",
    "5385": "SCOM", "5410": "SARL", "5415": "SARL", "5422": "SARL",
    "5426": "SARL", "5430": "SARL", "5431": "SARL", "5432": "SARL",
    "5442": "SARL", "5443": "SARL", "5451": "SARL", "5453": "SARL",
    "5454": "SARL", "5455": "SARL", "5458": "SARL", "5459": "SARL",
    "5460": "SARL", "5470": "SARL", "5485": "SLRL", "5499": "SARL",
    "5505": "SA", "5510": "SA", "5515": "SEM", "5520": "STE",
    "5522": "STE", "5525": "SA", "5531": "SA", "5532": "SICA",
    "5542": "SA", "5543": "SA", "5546": "SA", "5547": "SA",
    "5548": "SA", "5551": "SA", "5552": "SA", "5553": "SA",
    "5554": "SA", "5555": "SA", "5558": "SCOP", "5559": "SA",
    "5560": "SA", "5570": "SA", "5585": "STE", "5599": "SA",
    "5605": "SA", "5610": "SA", "5615": "SA", "5620": "STE",
    "5622": "STE", "5625": "STE", "5631": "SA", "5632": "SA",
    "5642": "SA", "5643": "SA", "5646": "SA", "5647": "STE",
    "5648": "SA", "5651": "SA", "5652": "SA", "5653": "SA",
    "5654": "SA", "5655": "SA", "5658": "SCOP", "5659": "SA",
    "5660": "SA", "5699": "SA", "5710": "SAS", "5770": "SAS",
    "5800": "SE", "6100": "CEP", "6210": "GIE", "6220": "GIE",
    "6316": "CUMA", "6317": "SCA", "6318": "SCA", "6411": "SAM",
    "6412": "SAM", "6413": "SAM", "6414": "SAM", "6511": "STE",
    "6521": "SCPI", "6532": "SICA", "6533": "GAEC", "6534": "GFA",
    "6535": "GAF", "6536": "GFO", "6537": "GPAS", "6538": "GFR",
    "6539": "STE", "6540": "SCI", "6541": "SCI", "6542": "SC",
    "6543": "SC", "6544": "SCI", "6551": "SC", "6554": "SC",
    "6558": "SC", "6560": "SC", "6588": "SCM", "6589": "CCM",
    "6595": "CCAM",     "6596": "SCEA", "6597": "EARL", "6598": "SC", "6599": "SCS",
    "7112": "ETAT", "7113": "ETAT", "7120": "ETAT", "7150": "ETAT",
    "7160": "ETAT", "7171": "ETAT", "7172": "ETAT", "7179": "ETAT",
    "7210": "COM", "7220": "DEPT", "7225": "CTOM", "7229": "COLL",
    "7230": "COLL", "7321": "ASS", "7322": "AFU", "7323": "AFR",
    "7331": "EP", "7342": "DISU", "7343": "COMU", "7345": "SIVO",
    "7346": "CCOM", "7347": "COVI", "7348": "COAG", "7353": "SIVU",
    "7354": "SYMC", "7355": "SYMI", "7357": "PETR", "7361": "CCAS",
    "7363": "CCMU", "7367": "CIAS", "7371": "OHLM", "7372": "SDIS",
    "7373": "EP", "7378": "EPA", "7379": "EPA", "7381": "EPA",
    "7382": "EPA", "7383": "EPA", "7384": "EPA", "7385": "EPA",
    "7389": "EPA", "7410": "GIP", "7430": "EPA", "7450": "EPA",
    "7470": "GCS", "8110": "SSRG", "8120": "SSRS", "8130": "IRC",
    "8140": "MSA", "8210": "MUT", "8250": "MUT", "8290": "MUT",
    "8310": "COME", "8311": "COME", "8410": "OPRO", "8420": "OPRO",
    "8450": "OPRO", "8470": "OPRO", "8490": "OPRO", "8510": "IP",
    "8520": "IRS", "9110": "SYCO", "9150": "ASS", "9210": "ASS",
    "9220": "ASS", "9221": "ASS", "9222": "ASS", "9223": "ASS",
    "9230": "ASS", "9240": "ASS", "9260": "ASS", "9300": "FON",
    "9970": "GCS",
}

INPI_CODES_FULL = {}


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
    """Normalise un statut : 'actif' | 'fermé' | None."""
    if value is None:
        return None
    v = str(value).lower().strip()
    # Exact single-letter matches (API codes INSEE)
    if v == "a":
        return "actif"
    if v == "c":
        return "fermé"
    # Substring matches for full words
    if any(x in v for x in ["actif", "activ", "ouvert", "immatricul"]):
        return "actif"
    if any(x in v for x in ["cessé", "cesse", "fermé", "ferme", "radié", "radie",
                              "dissol", "liquid", "clos", "clôtur"]):
        return "fermé"
    return None


FRENCH_MONTHS = {
    "janvier": "01", "février": "02", "mars": "03", "avril": "04",
    "mai": "05", "juin": "06", "juillet": "07", "août": "08",
    "septembre": "09", "octobre": "10", "novembre": "11", "décembre": "12",
    "fevrier": "02", "aout": "08", "decembre": "12",
    "jan": "01", "fev": "02", "fév": "02", "mar": "03", "avr": "04",
    "jui": "06", "jul": "07", "aoû": "08", "sep": "09", "oct": "10",
    "nov": "11", "dec": "12", "déc": "12",
}


def normalize_date(value: str | None) -> str | None:
    """
    Normalise une date en format YYYY-MM-DD.
    Gère : ISO (2024-01-15), FR (15/01/2024), texte (15 janvier 2024), partiel (01/2024).
    """
    if not value:
        return None
    v = str(value).strip()
    if not v or v.lower() in ("none", "nan", "-", ""):
        return None

    # ISO: 2024-01-15 or 2024-01-15T...
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", v)
    if m:
        return f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}"

    # FR: 15/01/2024 or 15-01-2024
    m = re.match(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{4})$", v)
    if m:
        return f"{m.group(3)}-{m.group(2).zfill(2)}-{m.group(1).zfill(2)}"

    # Partial: 01/2024 or 2024
    m = re.match(r"^(\d{1,2})[/\-.](\d{4})$", v)
    if m:
        return f"{m.group(2)}-{m.group(1).zfill(2)}-01"

    # Text: "15 janvier 2024" or "janvier 2024"
    v_lower = v.lower().strip()
    for month_name, month_num in FRENCH_MONTHS.items():
        if month_name in v_lower:
            # "15 janvier 2024"
            m = re.match(r"(\d{1,2})\s+" + re.escape(month_name) + r"\s+(\d{4})", v_lower)
            if m:
                return f"{m.group(2)}-{month_num}-{m.group(1).zfill(2)}"
            # "janvier 2024"
            m = re.match(re.escape(month_name) + r"\s+(\d{4})", v_lower)
            if m:
                return f"{m.group(1)}-{month_num}-01"
            break

    # Year only: "2024"
    m = re.match(r"^(\d{4})$", v)
    if m:
        return f"{m.group(1)}-01-01"

    return None


def normalize_forme_juridique(value: str | None) -> str | None:
    """Normalise une forme juridique (expanse les abréviations courantes ou convertit les codes INPI/CJ)."""
    if not value:
        return None

    value_str = str(value).strip().upper()

    # Priorité 1 : code numérique → mapping INPI (abréviation), puis CJ codes, puis fallback
    if value_str.isdigit():
        if value_str in INPI_CODES_ABREV and INPI_CODES_ABREV[value_str]:
            return INPI_CODES_ABREV[value_str]
        if value_str in CJ_CODES:
            return CJ_CODES[value_str]
        if len(value_str) == 4:
            return f"INPI {value_str}"
        return value_str

    ABBREV = {
        "SAS": "SOCIETE PAR ACTIONS SIMPLIFIEE",
        "SASU": "SOCIETE PAR ACTIONS SIMPLIFIEE UNIPERSONNELLE",
        "SARL": "SOCIETE A RESPONSABILITE LIMITEE",
        "SA":   "SOCIETE ANONYME",
        "SNC":  "SOCIETE EN NOM COLLECTIF",
        "SCI":  "SOCIETE CIVILE IMMOBILIERE",
        "SC":   "SOCIETE CIVILE",
        "SCA":  "SOCIETE EN COMMANDITE PAR ACTIONS",
        "SCS":  "SOCIETE EN COMMANDITE SIMPLE",
        "GIE":  "GROUPEMENT D INTERET ECONOMIQUE",
        "EURL": "ENTREPRISE UNIPERSONNELLE A RESPONSABILITE LIMITEE",
        "EI":   "ENTREPRISE INDIVIDUELLE",
        "EIRL": "ENTREPRISE INDIVIDUELLE A RESPONSABILITE LIMITEE",
        "MICRO": "MICRO ENTREPRENEUR",
        "SEM":  "SOCIETE D ECONOMIE MIXTE",
        "SCOP": "SOCIETE COOPERATIVE DE PRODUCTION",
        "SICA": "SOCIETE D INTERET COLLECTIF AGRICOLE",
        "SCCP": "SOCIETE COOPERATIVE DE CAPITAL VARIABLE",
        "SCOM": "SOCIETE EN COMMANDITE",
        "SCOOP": "SOCIETE COOPERATIVE",
        "SE":   "SOCIETE EUROPEENNE",
        "EPIC": "ETABLISSEMENT PUBLIC INDUSTRIEL ET COMMERCIAL",
        "EPA":  "ETABLISSEMENT PUBLIC ADMINISTRATIF",
        "SAM":  "SOCIETE ANONYME MONEGASQUE",
        "SCPI": "SOCIETE CIVILE DE PLACEMENT IMMOBILIER",
        "SCEA": "SOCIETE CIVILE D EXPLOITATION AGRICOLE",
        "EARL": "EXPLOITATION AGRICOLE A RESPONSABILITE LIMITEE",
        "GAEC": "GROUPEMENT AGRICOLE D EXPLOITATION EN COMMUN",
        "GFA":  "GROUPEMENT FONCIER AGRICOLE",
        "SIVU": "SYNDICAT INTERCOMMUNAL A VOCATION UNIQUE",
        "SIVOM": "SYNDICAT INTERCOMMUNAL A VOCATIONS MULTIPLES",
        "CCAS": "CENTRE COMMUNAL D ACTION SOCIALE",
        "SDIS": "SERVICE DEPARTEMENTAL D INCENDIE ET DE SECOURS",
    }

    # Vérifier les codes INPI par abréviation (ex: "SASU" peut exister dans INPI)
    for code, abrev in INPI_CODES_ABREV.items():
        if value_str == abrev:
            return abrev

    norm = normalize_text(value_str) or ""

    # 1) Vérifier si la valeur est une abréviation connue
    for abbrev, full in ABBREV.items():
        if norm == abbrev or norm.startswith(abbrev + " "):
            return abbrev

    # 2) Vérifier si la valeur est une forme développée → retourner la première abréviation INPI ou l'abréviation statique
    for abbrev, full in ABBREV.items():
        if norm == full or norm.startswith(full):
            return abbrev

    # 3) Vérifier dans les labels INPI (full)
    for code, full_label in INPI_CODES_FULL.items():
        if norm == full_label or norm.startswith(full_label):
            abrev = INPI_CODES_ABREV.get(code, "")
            if abrev:
                return abrev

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
