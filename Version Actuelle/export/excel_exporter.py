"""
Export Excel multi-feuilles avec mise en forme conditionnelle.

Feuille 1 : Tableau comparatif (champs × sources + verdict)
Feuille 2 : Détail des établissements
Feuille 3 : Métadonnées (traçabilité audit)
"""

from datetime import datetime
from typing import List, Optional
import openpyxl
from openpyxl.styles import (
    PatternFill, Font, Alignment, Border, Side, GradientFill
)
from openpyxl.utils import get_column_letter
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.formatting.rule import Rule

# ── Palette de couleurs ──────────────────────────────────────
COLOR_CORRECTE       = "C6EFCE"   # Vert clair
COLOR_A_CORRIGER     = "FFEB9C"   # Orange/jaune
COLOR_NON_TROUVE     = "FFC7CE"   # Rouge clair
COLOR_HEADER_DARK    = "1A1F2E"   # Fond en-tête sombre
COLOR_HEADER_SOURCE  = "2D3748"   # Fond source
COLOR_EXCEL_REF      = "E8F4FD"   # Bleu très clair pour colonnes Excel
COLOR_WHITE          = "FFFFFF"
COLOR_LIGHT_GRAY     = "F5F5F5"

FONT_WHITE  = Font(color="FFFFFF", bold=True, size=10)
FONT_DARK   = Font(color="1A1F2E", bold=False, size=9)
FONT_BOLD   = Font(bold=True, size=9)
ALIGN_CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)
ALIGN_LEFT   = Alignment(horizontal="left",   vertical="center", wrap_text=True)

THIN_BORDER = Border(
    left=Side(style="thin", color="CCCCCC"),
    right=Side(style="thin", color="CCCCCC"),
    top=Side(style="thin", color="CCCCCC"),
    bottom=Side(style="thin", color="CCCCCC"),
)

SOURCE_COLORS = {
    "Infogreffe":          "E8D5FF",  # Violet clair
    "Pappers":             "D5E8FF",  # Bleu clair
    "INSEE":               "D5FFE8",  # Vert clair
    "INPI":                "FFE8D5",  # Orange clair
    "entreprises.gouv.fr": "FFD5E8",  # Rose clair
    "data.gouv.fr":        "E8FFD5",  # Lime clair
}

ORDERED_SOURCES = [
    "Infogreffe", "Pappers", "INSEE", "INPI",
    "entreprises.gouv.fr", "data.gouv.fr"
]


def export_to_excel(
    results: list[dict],
    output_path: str,
    username: str = "Auditeur"
) -> str:
    """
    Génère le fichier Excel de résultats.

    Args:
        results: liste de dicts {excel_row, source_results, comparison}
        output_path: chemin de sortie .xlsx
        username: nom de l'utilisateur pour traçabilité

    Returns:
        Chemin du fichier généré
    """
    wb = openpyxl.Workbook()

    # ── Feuille 1 : Tableau comparatif ──────────────────────────
    ws1 = wb.active
    ws1.title = "Tableau comparatif"
    _build_sheet_comparative(ws1, results)

    # ── Feuille 2 : Établissements ──────────────────────────────
    ws2 = wb.create_sheet("Établissements")
    _build_sheet_etablissements(ws2, results)

    # ── Feuille 3 : Métadonnées ──────────────────────────────────
    ws3 = wb.create_sheet("Métadonnées")
    _build_sheet_metadata(ws3, results, username)

    # Activer feuille 1 par défaut
    wb.active = ws1

    wb.save(output_path)
    return output_path


def _fill(color: str) -> PatternFill:
    return PatternFill(start_color=color, end_color=color, fill_type="solid")


def _cell(ws, row: int, col: int, value=None, fill=None, font=None, align=None, border=None, number_format=None, hyperlink=None):
    c = ws.cell(row=row, column=col, value=value)
    if fill:     c.fill = fill
    if font:     c.font = font
    if align:    c.alignment = align
    if border:   c.border = border
    if number_format: c.number_format = number_format
    if hyperlink:
        c.hyperlink = hyperlink
        c.font = Font(color="0563C1", underline="single", size=9)
    return c


def _verdict_fill(verdict: str) -> PatternFill:
    if verdict == "CORRECTE":
        return _fill(COLOR_CORRECTE)
    if verdict == "À CORRIGER":
        return _fill(COLOR_A_CORRIGER)
    return _fill(COLOR_NON_TROUVE)


def _verdict_emoji(verdict: str) -> str:
    return {"CORRECTE": "✅", "À CORRIGER": "⚠️", "NON TROUVÉ": "❓"}.get(verdict, "—")


# ── Construction Feuille 1 ──────────────────────────────────
def _build_sheet_comparative(ws, results: list[dict]):
    FIELDS_DISPLAY = [
        ("raison_sociale",  "Raison Sociale"),
        ("siren",           "SIREN"),
        ("siret_siege",     "SIRET Siège"),
        ("forme_juridique", "Forme Juridique"),
        ("adresse_siege",   "Adresse Siège"),
        ("statut",          "Statut"),
    ]

    # ── En-tête ligne 1 : blocs thématiques ─────────────────
    header_row1 = []
    # Colonnes Excel source (fixes)
    excel_cols = ["FU", "Site", "Raison Sociale\n(Excel)", "SIREN\n(Excel)",
                  "SIRET\n(Excel)", "Adresse\n(Excel)", "Statut\n(Excel)"]
    for h in excel_cols:
        header_row1.append((h, COLOR_HEADER_DARK))

    # Colonnes par source (6 sources × N champs + URL)
    for src in ORDERED_SOURCES:
        col_color = COLOR_HEADER_SOURCE
        src_color = SOURCE_COLORS.get(src, "EEEEEE")
        header_row1.append((src, src_color))  # Titre source (merge)
        for _, disp in FIELDS_DISPLAY:
            header_row1.append((disp, src_color))
        header_row1.append(("URL Source", src_color))

    # Verdict
    header_row1.append(("VERDICT\nGLOBAL",  "FFD700"))  # Or
    header_row1.append(("COMMENTAIRE",       "FFD700"))

    # Écrire ligne 1 (fusion source)
    row = 1
    col = 1
    for val, color in header_row1:
        c = ws.cell(row=row, column=col, value=val)
        c.fill = _fill(color)
        c.font = Font(color="FFFFFF" if color in (COLOR_HEADER_DARK, COLOR_HEADER_SOURCE) else "1A1F2E",
                      bold=True, size=9)
        c.alignment = ALIGN_CENTER
        c.border = THIN_BORDER
        ws.row_dimensions[row].height = 35
        col += 1

    # ── Données ─────────────────────────────────────────────
    for r_idx, entry in enumerate(results):
        data_row = row + 1 + r_idx
        excel_row = entry.get("excel_row", {})
        source_results = entry.get("source_results", {})
        comparison = entry.get("comparison", {})
        fields_cmp = comparison.get("fields", {})
        verdict_global = comparison.get("verdict_global", "NON TROUVÉ")
        commentaire = comparison.get("commentaire", "")

        bg = _fill(COLOR_LIGHT_GRAY if r_idx % 2 == 0 else COLOR_WHITE)

        col = 1
        # Colonnes Excel
        for val in [
            excel_row.get("fu"), excel_row.get("site"),
            excel_row.get("raison_sociale"), excel_row.get("siren"),
            excel_row.get("siret"), excel_row.get("adresse"), excel_row.get("statut"),
        ]:
            _cell(ws, data_row, col, val, fill=_fill(COLOR_EXCEL_REF), align=ALIGN_LEFT, border=THIN_BORDER)
            col += 1

        # Colonnes par source
        for src in ORDERED_SOURCES:
            src_res = source_results.get(src, {})
            src_color = SOURCE_COLORS.get(src, "EEEEEE")
            src_fill = _fill(src_color) if src_res.get("raison_sociale") else _fill("F8F8F8")

            # Cellule titre source (vide)
            _cell(ws, data_row, col, fill=src_fill, border=THIN_BORDER)
            col += 1

            # Champs
            for field_key, _ in FIELDS_DISPLAY:
                val = src_res.get(field_key)
                # Couleur selon concordance avec Excel
                field_cmp = fields_cmp.get(field_key, {})
                val_in_sources = field_cmp.get("valeurs_sources", {}).get(src)
                excel_val = field_cmp.get("valeur_excel")
                if val_in_sources is None:
                    cell_fill = _fill("F0F0F0")
                elif excel_val and val_in_sources:
                    from core.comparator import compare_field
                    ok = compare_field(excel_val, val_in_sources, "siren" if "siren" in field_key else "text")
                    cell_fill = _fill(COLOR_CORRECTE) if ok else _fill(COLOR_A_CORRIGER)
                else:
                    cell_fill = src_fill

                _cell(ws, data_row, col, val or "—", fill=cell_fill, align=ALIGN_LEFT, border=THIN_BORDER)
                col += 1

            # URL
            url = src_res.get("url_source")
            if url:
                _cell(ws, data_row, col, "🔗 Voir fiche", hyperlink=url, align=ALIGN_CENTER, border=THIN_BORDER)
            else:
                _cell(ws, data_row, col, "—", fill=_fill("F0F0F0"), align=ALIGN_CENTER, border=THIN_BORDER)
            col += 1

        # Verdict global
        v_fill = _verdict_fill(verdict_global)
        _cell(ws, data_row, col, f"{_verdict_emoji(verdict_global)} {verdict_global}",
              fill=v_fill, font=FONT_BOLD, align=ALIGN_CENTER, border=THIN_BORDER)
        col += 1
        # Commentaire
        _cell(ws, data_row, col, commentaire, fill=v_fill, align=ALIGN_LEFT, border=THIN_BORDER)
        ws.row_dimensions[data_row].height = 30

    # ── Largeurs colonnes ────────────────────────────────────
    ws.column_dimensions["A"].width = 10  # FU
    ws.column_dimensions["B"].width = 20  # Site
    ws.column_dimensions["C"].width = 25  # Raison sociale Excel
    ws.column_dimensions["D"].width = 12  # SIREN Excel
    ws.column_dimensions["E"].width = 16  # SIRET Excel
    ws.column_dimensions["F"].width = 35  # Adresse Excel
    ws.column_dimensions["G"].width = 10  # Statut Excel

    # Figer les volets
    ws.freeze_panes = "H2"


# ── Construction Feuille 2 : Établissements ─────────────────
def _build_sheet_etablissements(ws, results: list[dict]):
    headers = ["Raison Sociale", "SIREN", "SIRET", "Adresse", "Type", "Siège", "Statut", "Date Ouverture", "Date Fermeture", "Source", "URL"]
    row = 1
    for col, h in enumerate(headers, 1):
        c = ws.cell(row=row, column=col, value=h)
        c.fill = _fill(COLOR_HEADER_DARK)
        c.font = FONT_WHITE
        c.alignment = ALIGN_CENTER
        c.border = THIN_BORDER

    data_row = 2
    for entry in results:
        excel_row = entry.get("excel_row", {})
        for src, src_res in entry.get("source_results", {}).items():
            for etab in src_res.get("etablissements", []):
                statut_etab = etab.get("statut", "")
                is_siege = etab.get("est_siege") or (etab.get("type") or "").lower() == "principal"
                etab_fill = _fill(COLOR_CORRECTE if statut_etab == "actif" else COLOR_NON_TROUVE)
                vals = [
                    excel_row.get("raison_sociale"),
                    excel_row.get("siren"),
                    etab.get("siret"),
                    etab.get("adresse"),
                    "Siège" if is_siege else "Secondaire",
                    "✓" if is_siege else "",
                    "🟢 Actif" if statut_etab == "actif" else "🔴 Fermé",
                    etab.get("date_ouverture"),
                    etab.get("date_fermeture"),
                    src,
                    src_res.get("url_source"),
                ]
                for col, val in enumerate(vals, 1):
                    _cell(ws, data_row, col, val, fill=etab_fill, align=ALIGN_LEFT, border=THIN_BORDER)
                data_row += 1
                ws.row_dimensions[data_row - 1].height = 18

    # Largeurs
    ws.column_dimensions["A"].width = 25
    ws.column_dimensions["B"].width = 12
    ws.column_dimensions["C"].width = 16
    ws.column_dimensions["D"].width = 40
    ws.column_dimensions["E"].width = 12
    ws.column_dimensions["F"].width = 10
    ws.column_dimensions["G"].width = 12
    ws.column_dimensions["H"].width = 14
    ws.column_dimensions["I"].width = 14
    ws.column_dimensions["J"].width = 20
    ws.column_dimensions["K"].width = 45
    ws.freeze_panes = "A2"


# ── Construction Feuille 3 : Métadonnées ─────────────────────
def _build_sheet_metadata(ws, results: list[dict], username: str):
    infos = [
        ("Date d'extraction",      datetime.now().strftime("%d/%m/%Y %H:%M:%S")),
        ("Utilisateur",            username),
        ("Nombre d'entreprises",   len(results)),
        ("Sources interrogées",    ", ".join(ORDERED_SOURCES)),
        ("Outil",                  "Agent IA Audit Entreprises — Evoriel v1.0"),
        ("Règle CORRECTE",         "≥ 2 sources confirment (priorité : Infogreffe + Pappers)"),
        ("Seuil similarité texte", "85% (rapidfuzz token_sort_ratio)"),
        ("", ""),
        ("Légende verdict", ""),
        ("✅ CORRECTE",    "Les données Excel sont confirmées par au moins 2 sources officielles"),
        ("⚠️ À CORRIGER",  "Écart détecté entre l'Excel et les sources — correction recommandée"),
        ("❓ NON TROUVÉ",  "Aucune source n'a retourné de données (SIREN invalide ou entreprise inconnue)"),
        ("", ""),
        ("Sources", "URLs des fiches"),
    ]

    for r_idx, (key, val) in enumerate(infos, 1):
        c1 = ws.cell(row=r_idx, column=1, value=key)
        c1.font = Font(bold=True, size=10)
        c1.alignment = ALIGN_LEFT
        c2 = ws.cell(row=r_idx, column=2, value=val)
        c2.alignment = ALIGN_LEFT
        if key.startswith("✅"):
            c1.fill = _fill(COLOR_CORRECTE)
        elif key.startswith("⚠️"):
            c1.fill = _fill(COLOR_A_CORRIGER)
        elif key.startswith("❓"):
            c1.fill = _fill(COLOR_NON_TROUVE)

    # URLs des sources
    start_row = len(infos) + 2
    for i, (src, src_cls) in enumerate(ORDERED_SOURCES.__class__.__iter__(ORDERED_SOURCES) if False else [(s, None) for s in ORDERED_SOURCES], start_row):
        ws.cell(row=i, column=1, value=src).font = Font(bold=True, size=9)

    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 80
