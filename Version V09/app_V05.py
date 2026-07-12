# ── Auto-install Dépendances ────────────────────────────────
import subprocess, sys, os, importlib
for pkg in ["cloakbrowser", "patchright", "2captcha-python", "selectolax", "tenacity"]:
    try:
        importlib.import_module(pkg.replace("-", "_") if pkg == "2captcha-python" else pkg)
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", pkg, "-q"])

import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import time
import re
import tempfile
import json
from concurrent.futures import ThreadPoolExecutor, as_completed

from core.llm_helper import extract_from_free_text, generate_summary, chat_about_company
from core.comparator import compare_company
from core.normalizer import normalize_forme_juridique
from export.excel_exporter import export_to_excel

from connectors.infogreffe import InfogreffeConnector
from connectors.pappers import PappersConnector
from connectors.insee import INSEEConnector
from connectors.inpi import INPIConnector
from connectors.entreprises_gouv import EntreprisesGouvConnector
from connectors.data_gouv import DataGouvConnector

try:
    from config import MAX_BATCH_SIZE
except ImportError:
    MAX_BATCH_SIZE = 50

# ── Configuration de la page (SANS sidebar) ──────────────────
st.set_page_config(
    page_title="Agent Audit Entreprises V05",
    page_icon="🏢",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── Styles CSS personnalisés ─────────────────────────────────
st.markdown("""
<style>
    /* Cacher la sidebar totalement */
    [data-testid="collapsedControl"] { display: none !important; }
    section[data-testid="stSidebar"] { display: none !important; }
    header[data-testid="stHeader"] { display: none; }

    .verdict-conforme { color: #00C896; font-weight: bold; }
    .verdict-corriger { color: #FFB347; font-weight: bold; }
    .verdict-inconnu  { color: #FF4B4B; font-weight: bold; }
    .card {
        background-color: #1A1F2E;
        padding: 1.5rem;
        border-radius: 0.5rem;
        border: 1px solid #2D3748;
        margin-bottom: 1rem;
    }
    .metric-card {
        background-color: #2D3748;
        padding: 1rem;
        border-radius: 0.5rem;
        text-align: center;
        border-left: 5px solid #00C896;
    }
    .ia-badge {
        display: inline-block;
        background: linear-gradient(135deg, #2D3748, #4A5568);
        padding: 6px 18px;
        border-radius: 20px;
        font-size: 13px;
        color: #E2E8F0;
        border: 1px solid #5A67D8;
        box-shadow: 0 2px 8px rgba(90, 103, 216, 0.3);
        margin-bottom: 1rem;
    }
    .title-wrapper {
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 10px;
    }

    /* Tableau responsive - colonnes adaptatives */
    .table-wrapper {
        max-height: 600px;
        overflow: auto;
        border-radius: 8px;
        border: 1px solid #2D3748;
        margin-bottom: 1rem;
    }
    .table-wrapper::-webkit-scrollbar { width: 8px; height: 8px; }
    .table-wrapper::-webkit-scrollbar-track { background: #1A202C; }
    .table-wrapper::-webkit-scrollbar-thumb { background: #4A5568; border-radius: 4px; }
    .custom-table {
        width: 100%;
        table-layout: fixed;
        border-collapse: separate;
        border-spacing: 0;
        font-family: 'Inter', sans-serif;
        color: #E2E8F0;
        background-color: #1A202C;
    }
    .custom-table colgroup col:nth-child(1) { width: 12%; }
    .custom-table colgroup col:nth-child(2) { width: 16%; }
    .custom-table colgroup col:nth-child(3) { width: 10%; }
    .custom-table colgroup col:nth-child(4) { width: 12%; }
    .custom-table colgroup col:nth-child(5) { width: 8%; }
    .custom-table colgroup col:nth-child(6) { width: 22%; }
    .custom-table colgroup col:nth-child(7) { width: 7%; }
    .custom-table colgroup col:nth-child(8) { width: 8%; }
    .custom-table colgroup col:nth-child(9) { width: 5%; }
    .custom-table thead {
        position: sticky;
        top: 0;
        z-index: 10;
    }
    .custom-table th {
        background-color: #2D3748;
        padding: 6px 10px;
        text-align: left;
        border-bottom: 2px solid #4A5568;
        font-weight: 600;
        font-size: 13px;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }
    .custom-table td {
        padding: 6px 10px;
        border-bottom: 1px solid #2D3748;
        font-size: 12px;
        cursor: copy;
        transition: all 0.2s;
        position: relative;
        word-break: break-word;
        overflow: hidden;
    }
    .custom-table tr:hover td {
        background-color: #2A3342;
    }
    .custom-table td.copied {
        border: 2px solid #00C896 !important;
        background-color: rgba(0, 200, 150, 0.1) !important;
        color: #00C896;
        font-weight: bold;
    }
    .custom-table td.error-cell {
        border: 2px solid #FF4B4B !important;
        background-color: rgba(255, 75, 75, 0.1) !important;
    }
    .custom-table td.error-cell.copied { border-color: #00C896 !important; }
    .source-excel td { background-color: rgba(43, 108, 176, 0.2); font-weight: bold; }
    .copy-toast {
        position: fixed; top: 20px; right: 20px;
        background: #00C896; color: white;
        padding: 10px 20px; border-radius: 5px;
        font-weight: bold; opacity: 0;
        transition: opacity 0.3s;
        pointer-events: none; z-index: 9999;
    }

    @media screen and (max-width: 768px) {
        .custom-table td { font-size: 12px; padding: 6px; }
        .custom-table th { font-size: 11px; padding: 6px; }
        .custom-table colgroup col:nth-child(1) { width: 14%; }
        .custom-table colgroup col:nth-child(2) { width: 18%; }
        .custom-table colgroup col:nth-child(3) { width: 10%; }
        .custom-table colgroup col:nth-child(4) { width: 12%; }
        .custom-table colgroup col:nth-child(5) { width: 8%; }
        .custom-table colgroup col:nth-child(6) { width: 18%; }
        .custom-table colgroup col:nth-child(7) { width: 7%; }
        .custom-table colgroup col:nth-child(8) { width: 8%; }
        .custom-table colgroup col:nth-child(9) { width: 5%; }
        .title-wrapper { flex-direction: column; align-items: flex-start; }
    }
    @media screen and (max-width: 480px) {
        .custom-table td { font-size: 10px; padding: 4px; }
        .custom-table th { font-size: 10px; padding: 4px; }
    }

    /* Sticky header dans le tableau établissements Streamlit natif */
    .stDataFrame thead tr th {
        position: sticky !important;
        top: 0 !important;
        z-index: 10 !important;
        background-color: #2D3748 !important;
    }
    .stDataFrame [data-testid="stScrollbar"] { display: none; }
    .stDataFrame div[data-testid="stDataFrameResizable"] { overflow: auto !important; }

    /* Footer */
    .footer {
        text-align: center;
        color: #718096;
        font-size: 12px;
        padding: 20px 0 10px 0;
        border-top: 1px solid #2D3748;
        margin-top: 30px;
    }
</style>
""", unsafe_allow_html=True)


# ── Initialisation des connecteurs ───────────────────────────
@st.cache_resource
def get_connectors():
    captcha_key = os.environ.get("CAPTCHA_API_KEY", "")
    return [
        InfogreffeConnector(captcha_api_key=captcha_key, headless=True),
        PappersConnector(captcha_api_key=captcha_key, headless=True),
        INSEEConnector(),
        INPIConnector(),
        EntreprisesGouvConnector(),
        DataGouvConnector()
    ]


def render_interactive_table(df, error_cells: dict = None):
    """Génère un tableau HTML interactif avec header figé, copie au clic et erreurs en rouge."""
    if error_cells is None:
        error_cells = {}
    html = """
    <style>
        .table-wrapper {
            max-height: 600px;
            overflow: auto;
            border-radius: 8px;
            border: 1px solid #2D3748;
            margin-bottom: 1rem;
        }
        .table-wrapper::-webkit-scrollbar { width: 8px; height: 8px; }
        .table-wrapper::-webkit-scrollbar-track { background: #1A202C; }
        .table-wrapper::-webkit-scrollbar-thumb { background: #4A5568; border-radius: 4px; }
        .custom-table {
            width: 100%;
            table-layout: fixed;
            border-collapse: separate;
            border-spacing: 0;
            font-family: 'Inter', sans-serif;
            color: #E2E8F0;
            background-color: #1A202C;
        }
        .custom-table colgroup col:nth-child(1) { width: 12%; }
        .custom-table colgroup col:nth-child(2) { width: 16%; }
        .custom-table colgroup col:nth-child(3) { width: 10%; }
        .custom-table colgroup col:nth-child(4) { width: 12%; }
        .custom-table colgroup col:nth-child(5) { width: 8%; }
        .custom-table colgroup col:nth-child(6) { width: 22%; }
        .custom-table colgroup col:nth-child(7) { width: 7%; }
        .custom-table colgroup col:nth-child(8) { width: 8%; }
        .custom-table colgroup col:nth-child(9) { width: 5%; }
        .custom-table thead { position: sticky; top: 0; z-index: 10; }
        .custom-table th {
            background-color: #2D3748;
            padding: 12px;
            text-align: left;
            border-bottom: 2px solid #4A5568;
            font-weight: 600;
            white-space: nowrap;
            overflow: hidden;
            text-overflow: ellipsis;
        }
        .custom-table td {
            padding: 10px 12px;
            border-bottom: 1px solid #2D3748;
            cursor: copy;
            transition: all 0.2s;
            position: relative;
            word-break: break-word;
            overflow: hidden;
        }
        .custom-table tr:hover td { background-color: #2A3342; }
        .custom-table td.copied {
            border: 2px solid #00C896 !important;
            background-color: rgba(0, 200, 150, 0.1) !important;
            color: #00C896; font-weight: bold;
        }
        .custom-table td.error-cell {
            border: 2px solid #FF4B4B !important;
            background-color: rgba(255, 75, 75, 0.1) !important;
        }
        .custom-table td.error-cell.copied { border-color: #00C896 !important; }
        .source-excel td { background-color: rgba(43, 108, 176, 0.2); font-weight: bold; }
        .copy-toast {
            position: fixed; top: 20px; right: 20px;
            background: #00C896; color: white;
            padding: 10px 20px; border-radius: 5px;
            font-weight: bold; opacity: 0;
            transition: opacity 0.3s;
            pointer-events: none; z-index: 9999;
        }
        @media screen and (max-width: 768px) {
            .custom-table td { font-size: 12px; padding: 6px; }
            .custom-table th { font-size: 11px; padding: 6px; }
            .custom-table colgroup col:nth-child(1) { width: 14%; }
            .custom-table colgroup col:nth-child(2) { width: 18%; }
            .custom-table colgroup col:nth-child(3) { width: 10%; }
            .custom-table colgroup col:nth-child(4) { width: 12%; }
            .custom-table colgroup col:nth-child(5) { width: 8%; }
            .custom-table colgroup col:nth-child(6) { width: 18%; }
            .custom-table colgroup col:nth-child(7) { width: 7%; }
            .custom-table colgroup col:nth-child(8) { width: 8%; }
            .custom-table colgroup col:nth-child(9) { width: 5%; }
        }
    </style>
    <div id="toast" class="copy-toast">✅ Copié !</div>
    <div class="table-wrapper">
    <table class="custom-table">
        <colgroup>
    """
    for _ in df.columns:
        html += "<col>"
    html += """
        </colgroup>
        <thead><tr>
    """
    for col in df.columns:
        html += f"<th>{col}</th>"
    html += "</tr></thead><tbody>"

    for idx, row in df.iterrows():
        is_excel = (row.get("Source") == "📄 Excel")
        tr_class = "source-excel" if is_excel else ""
        html += f"<tr class='{tr_class}'>"
        for col_idx, col in enumerate(df.columns):
            val = str(row[col]) if pd.notna(row[col]) and row[col] is not None else ""
            cell_classes = ""
            if (idx, col) in error_cells:
                cell_classes += "error-cell "
            if col == "URL" and val:
                html += f"<td><a href='{val}' target='_blank' style='color:#63B3ED;'>Ouvrir ↗</a></td>"
            else:
                onclick_js = f"""
                    navigator.clipboard.writeText(`{val.replace('`', '\\`')}`);
                    this.classList.add('copied');
                    setTimeout(() => this.classList.remove('copied'), 1000);
                    const toast = document.getElementById('toast');
                    toast.style.opacity = 1;
                    setTimeout(() => toast.style.opacity = 0, 1500);
                """
                if not val:
                    html += f"<td class='{cell_classes.strip()}' title='Vide'>-</td>"
                else:
                    html += f"<td class='{cell_classes.strip()}' onclick=\"{onclick_js}\" title='Cliquez pour copier'>{val}</td>"
        html += "</tr>"
    html += "</tbody></table></div>"
    html += "<p style='color:#A0AEC0; font-size:13px;'>👉 Cliquez sur une cellule pour copier son contenu.</p>"
    components.html(html, height=150 + (min(len(df), 10) * 45), scrolling=True)


def run_connector(c, siren, raison):
    import asyncio
    import inspect
    sig = inspect.signature(c.fetch_company)
    # Vérifie si le connecteur attend raison_sociale ou juste siren
    # len == 2 (self, siren), len > 2 (self, siren, raison_sociale)
    wants_raison = len(sig.parameters) > 2
    
    if asyncio.iscoroutinefunction(c.fetch_company):
        try:
            loop = asyncio.get_event_loop()
        except RuntimeError:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
        
        # Pappers et Infogreffe retournent un objet CompanyData au lieu d'un dict, on le convertit en dict
        if wants_raison:
            res = loop.run_until_complete(c.fetch_company(siren, raison))
        else:
            res = loop.run_until_complete(c.fetch_company(siren))
        
        if hasattr(res, '__dict__'):
            return res.__dict__
        return res
    else:
        if wants_raison:
            return c.fetch_company(siren, raison)
        else:
            return c.fetch_company(siren)

def process_company(excel_row: dict) -> dict:
    siren = excel_row.get("siren")
    raison = excel_row.get("raison_sociale")
    source_results = []
    connectors = get_connectors()
    with ThreadPoolExecutor(max_workers=3) as executor:
        future_to_conn = {
            executor.submit(run_connector, c, siren, raison): c
            for c in connectors
        }
        for future in as_completed(future_to_conn):
            try:
                res = future.result()
                source_results.append(res)
            except Exception as e:
                c = future_to_conn[future]
                err_dict = {"source": c.__class__.__name__.replace('Connector', ''), "erreur": str(e)}
                if hasattr(c, "empty_result"):
                    err_dict = c.empty_result(erreur=str(e))
                source_results.append(err_dict)
    comparison = compare_company(excel_row, source_results)
    nom_entreprise = raison or siren or "Entreprise inconnue"
    resume_llm = generate_summary(comparison, nom_entreprise)
    final_source_dict = {r["source"]: r for r in source_results}
    return {
        "excel_row": excel_row,
        "source_results": final_source_dict,
        "comparison": comparison,
        "resume": resume_llm
    }


def _clean_adresse(adr: str | None) -> str | None:
    if not adr:
        return None
    adr = str(adr).strip()
    adr = re.sub(r'\s*SIRET\s*:?\s*[\d\s]{11,}\s*$', '', adr, flags=re.I)
    adr = re.sub(r'\s*[\d\s]{11,}\s*$', '', adr)
    adr = re.sub(r'SIRET\s*:?\s*[\d\s]{11,}', '', adr, flags=re.I)
    adr = re.sub(r'INFORMATIONS\s+ENTREPRISE.*?(?=\d{1,5}\s)', '', adr, flags=re.I | re.DOTALL)
    adr = re.sub(r'[A-Z\s]{10,}:\s*', '', adr)
    return adr.strip() or None


def _format_forme(value: str | None) -> str | None:
    if not value:
        return None
    norm = normalize_forme_juridique(value)
    return norm if norm else str(value).strip().upper()


def display_result(res: dict, processing_time: float = 0):
    cmp = res["comparison"]
    verdict = cmp["verdict_global"]
    fields_cmp = cmp.get("fields", {})

    color_class = {
        "CORRECTE": "verdict-conforme",
        "À CORRIGER": "verdict-corriger",
        "NON TROUVÉ": "verdict-inconnu"
    }.get(verdict, "verdict-inconnu")
    emoji = {"CORRECTE": "✅", "À CORRIGER": "⚠️", "NON TROUVÉ": "❓"}.get(verdict, "❓")

    col_h1, col_h2 = st.columns([3, 1])
    with col_h1:
        st.markdown(f"### {emoji} Verdict : <span class='{color_class}'>{verdict}</span>", unsafe_allow_html=True)
    with col_h2:
        if processing_time > 0:
            temps_gagne = 19.7
            st.markdown(f"<div class='metric-card' title='Recherche (5m) + Lecture (4.7m) + Rapprochement sémantique (5m) + Consolidation SIREN/NIC (5m)'>⏱️ Temps gagné<br><b>~ {temps_gagne} min</b></div>", unsafe_allow_html=True)

    st.info(f"💡 **Résumé de l'Agent :** {res['resume']}")

    st.markdown("#### 📊 Comparaison détaillée")
    excel = res["excel_row"]
    table_data = []

    FIXED_COLS = ["Source", "Raison Sociale", "SIREN", "Code Établissement", "Forme", "Adresse", "Statut", "Nb Établissements", "URL"]
    COMPARISON_FIELDS = {
        "Raison Sociale": "raison_sociale",
        "SIREN": "siren",
        "Code Établissement": "siret_siege",
        "Forme": "forme_juridique",
        "Adresse": "adresse_siege",
        "Statut": "statut",
    }

    siret_excel = str(excel.get("siret") or "")
    nic_excel = siret_excel[-5:] if len(siret_excel.replace(" ", "")) >= 14 else siret_excel

    table_data.append({
        "Source": "📄 Excel",
        "Raison Sociale": excel.get("raison_sociale"),
        "SIREN": excel.get("siren"),
        "Code Établissement": nic_excel,
        "Forme": _format_forme(excel.get("forme_juridique")),
        "Adresse": _clean_adresse(excel.get("adresse")),
        "Statut": excel.get("statut"),
        "Nb Établissements": 0,
        "URL": None
    })

    sources_order = ["Infogreffe", "Pappers", "INSEE", "INPI", "entreprises.gouv.fr", "data.gouv.fr"]
    src_dict = res["source_results"]

    for src in sources_order:
        s_data = src_dict.get(src, {})
        etabs = s_data.get("etablissements") or []
        
        siret_src = str(s_data.get("siret_siege") or "")
        nic_src = siret_src[-5:] if len(siret_src.replace(" ", "")) >= 14 else siret_src
        
        table_data.append({
            "Source": src,
            "Raison Sociale": s_data.get("raison_sociale"),
            "SIREN": s_data.get("siren"),
            "Code Établissement": nic_src,
            "Forme": _format_forme(s_data.get("forme_juridique")),
            "Adresse": _clean_adresse(s_data.get("adresse_siege")),
            "Statut": s_data.get("statut"),
            "Nb Établissements": len(etabs),
            "URL": s_data.get("url_source")
        })

    df = pd.DataFrame(table_data, columns=FIXED_COLS)

    error_cells = {}
    for idx, row_data in enumerate(table_data):
        source = row_data["Source"]
        if source == "📄 Excel":
            continue
        for col_name, field_key in COMPARISON_FIELDS.items():
            if field_key in fields_cmp:
                ecarts = fields_cmp[field_key].get("ecarts", [])
                for ecart in ecarts:
                    if ecart.startswith(source + " :"):
                        error_cells[(idx, col_name)] = True

    render_interactive_table(df, error_cells)

    # 🏢 Vue Établissements
    st.markdown("<br>#### 🏢 Établissements détectés", unsafe_allow_html=True)

    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        etab_statut_filter = st.radio("Statut :", ["Tous", "Actifs", "Fermés"], horizontal=True, index=0, key="etab_statut_radio_v4")
    with col_f2:
        etab_type_filter = st.radio("Type :", ["Tous", "Principal", "Secondaire"], horizontal=True, index=0, key="etab_type_radio_v4")
    with col_f3:
        all_sources = ["Toutes"] + sources_order
        etab_source_filter = st.selectbox("Source :", all_sources, key="etab_source_v4")

    etabs_data = []
    for src in sources_order:
        s_data = src_dict.get(src, {})
        for et in (s_data.get("etablissements") or []):
            if et is None:
                continue
            st_val = (et.get("statut") or "").lower()
            is_siege = et.get("est_siege") or (et.get("type") or "").lower() == "principal"
            etab_type_str = "Principal" if is_siege else "Secondaire"

            if etab_statut_filter == "Actifs" and st_val != "actif": continue
            if etab_statut_filter == "Fermés" and st_val != "cessé": continue
            if etab_type_filter != "Tous" and etab_type_str != etab_type_filter: continue
            if etab_source_filter != "Toutes" and src != etab_source_filter: continue

            etab_siret = str(et.get("siret") or "")
            etab_siren = etab_siret[:9] if len(etab_siret.replace(" ", "")) >= 14 else etab_siret
            etab_nic = etab_siret[-5:] if len(etab_siret.replace(" ", "")) >= 14 else ""

            etabs_data.append({
                "Source": src,
                "SIREN": etab_siren,
                "Code Établissement": etab_nic,
                "Adresse": et.get("adresse"),
                "Établissement": etab_type_str,
                "Statut": "🟢 Actif" if st_val == "actif" else "🔴 Fermé",
                "Date Fermeture": et.get("date_fermeture") or "",
                "_is_siege": is_siege
            })

    if etabs_data:
        df_etab = pd.DataFrame(etabs_data)
        siege_flags = df_etab["_is_siege"].tolist()
        df_display = df_etab.drop(columns=["_is_siege"])

        def highlight_siege(row):
            idx = row.name
            if siege_flags[idx]:
                return ["font-weight: bold; background-color: rgba(255, 255, 255, 0.05)"] * len(row)
            return [""] * len(row)

        styled_df = df_display.style.apply(highlight_siege, axis=1)
        st.dataframe(styled_df, use_container_width=True, hide_index=True)
    else:
        st.info("Aucun établissement ne correspond à vos filtres.")


def render_chat_interface(result_key: str, tab_suffix: str = ""):
    """Affiche l'interface conversationnelle pour un résultat donné."""
    if result_key not in st.session_state:
        st.info("💬 Aucune donnée entreprise disponible. Effectuez d'abord une recherche.")
        return

    current_res = st.session_state[result_key]
    current_id = current_res["excel_row"].get("siren") or current_res["excel_row"].get("raison_sociale") or "inconnu"
    chat_key = f"chat_{result_key}{tab_suffix}"

    if st.session_state.get(f"{chat_key}_current_id") != current_id:
        st.session_state[chat_key] = []
        st.session_state[f"{chat_key}_current_id"] = current_id

    for msg in st.session_state.get(chat_key, []):
        st.chat_message(msg["role"]).write(msg["content"])

    chat_input_key = f"{chat_key}_input"
    if prompt := st.chat_input("Votre question sur ce dossier...", key=chat_input_key):
        st.chat_message("user").write(prompt)
        if chat_key not in st.session_state:
            st.session_state[chat_key] = []
        st.session_state[chat_key].append({"role": "user", "content": prompt})

        with st.spinner("Réflexion de l'IA..."):
            response = chat_about_company(prompt, current_res, st.session_state[chat_key])

        st.chat_message("assistant").write(response)
        st.session_state[chat_key].append({"role": "assistant", "content": response})


# ══════════════════════════════════════════════════════════════
#  INTERFACE PRINCIPALE
# ══════════════════════════════════════════════════════════════

# ── Titre + Badge Moteur IA Actif ───────────────────────────
st.markdown("""
<div class="title-wrapper">
    <h1 style="margin-bottom: 0;">🏢 Agent IA V04 — Audit & Corroboration d'Entreprises</h1>
</div>
<div class="ia-badge">🧠 Moteur IA Actif</div>
""", unsafe_allow_html=True)
st.markdown("Vérifiez automatiquement la fiabilité de vos fiches fournisseurs avec **6 sources officielles**.")

# ── Tabs ─────────────────────────────────────────────────────
tab1, tab2, tab3 = st.tabs(["🔍 Recherche Unitaire", "📁 Traitement en Lot (Excel)", "💬 Assistant IA"])

# ══════════════════════════════════════════════════════════════
#  ONGLET 1 : RECHERCHE UNITAIRE
# ══════════════════════════════════════════════════════════════
with tab1:
    st.markdown("<div class='card'>", unsafe_allow_html=True)
    st.subheader("Vérification d'une entreprise")

    col1, col2 = st.columns(2)
    with col1:
        search_siren = st.text_input("N° SIREN (9 chiffres)")
        search_raison = st.text_input("Raison Sociale")

    with col2:
        st.write("Ou coller un texte libre (ex: Kbis) :")
        free_text = st.text_area("Texte libre", height=100, help="L'IA extraira automatiquement les informations (SIREN, adresse, etc.)")

    if st.button("Lancer la vérification unitaire", type="primary"):
        excel_row = {
            "siren": search_siren.strip() if search_siren else None,
            "raison_sociale": search_raison.strip() if search_raison else None,
        }

        if free_text.strip():
            with st.spinner("🤖 Interprétation du texte par l'IA..."):
                extracted = extract_from_free_text(free_text)

                if extracted.get("siren"): excel_row["siren"] = extracted["siren"]
                if extracted.get("raison_sociale"): excel_row["raison_sociale"] = extracted["raison_sociale"]
                if extracted.get("siret"): excel_row["siret"] = extracted["siret"]
                if extracted.get("forme_juridique"): excel_row["forme_juridique"] = extracted["forme_juridique"]
                if extracted.get("adresse"): excel_row["adresse"] = extracted["adresse"]
                if extracted.get("statut"): excel_row["statut"] = extracted["statut"]

                st.success("Données extraites avec succès par l'IA.")

                with st.expander("Voir les données extraites du texte"):
                    st.json({k: v for k, v in extracted.items() if k != "_llm_source" and v})

        if not excel_row.get("siren") and not excel_row.get("raison_sociale"):
            st.error("Veuillez saisir un SIREN, une Raison Sociale, ou coller un texte.")
        else:
            with st.spinner("🔍 Interrogation des 6 sources en cours..."):
                try:
                    start_time = time.time()
                    result = process_company(excel_row)
                    end_time = time.time()
                    st.session_state["last_single_result"] = result
                    st.session_state["last_single_time"] = end_time - start_time
                except Exception as e:
                    st.error(f"Erreur lors du traitement : {e}")

    st.markdown("</div>", unsafe_allow_html=True)

    if "last_single_result" in st.session_state:
        st.markdown("<hr>", unsafe_allow_html=True)
        try:
            display_result(st.session_state["last_single_result"], st.session_state.get("last_single_time", 0))
        except Exception as e:
            st.error(f"Erreur lors de l'affichage : {e}")

        if st.button("📥 Télécharger rapport Excel"):
            try:
                fd, path = tempfile.mkstemp(suffix=".xlsx")
                os.close(fd)
                export_to_excel([st.session_state["last_single_result"]], path, "Utilisateur (Unitaire)")
                with open(path, "rb") as f:
                    st.download_button("Cliquez pour télécharger", f,
                                       file_name="Rapport_Audit_Unitaire.xlsx",
                                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            except Exception as e:
                st.error(f"Erreur export : {e}")

        # Chat intégré dans l'onglet 1 (après résultat)
        st.markdown("<hr>", unsafe_allow_html=True)
        st.subheader("💬 Assistant IA pour ce dossier")
        render_chat_interface("last_single_result", "_tab1")


# ══════════════════════════════════════════════════════════════
#  ONGLET 2 : TRAITEMENT EN LOT
# ══════════════════════════════════════════════════════════════
with tab2:
    st.markdown("<div class='card'>", unsafe_allow_html=True)
    st.subheader("Analyse en masse depuis un fichier Excel")
    st.write(f"Limite actuelle : **{MAX_BATCH_SIZE} lignes** par traitement.")

    uploaded_file = st.file_uploader("Sélectionnez votre fichier FRS (Excel)", type=["xlsx"])

    if uploaded_file is not None:
        try:
            df = pd.read_excel(uploaded_file, nrows=MAX_BATCH_SIZE + 10)

            if len(df) > MAX_BATCH_SIZE:
                st.warning(f"⚠️ Le fichier contient {len(df)} lignes. Seules les {MAX_BATCH_SIZE} premières seront traitées.")
                df = df.head(MAX_BATCH_SIZE)

            cols = [c.lower() for c in df.columns]
            col_siren = next((c for c in df.columns if "siren" in c.lower()), None)
            col_rs = next((c for c in df.columns if "soci" in c.lower() or "raison" in c.lower()), None)

            if not col_siren and not col_rs:
                st.error("Impossible de trouver une colonne 'SIREN' ou 'Société' dans le fichier.")
            else:
                st.dataframe(df.head(5), hide_index=True)

                col_btn1, col_btn2 = st.columns([1, 4])

                if "batch_results" not in st.session_state:
                    st.session_state["batch_results"] = []
                if "batch_running" not in st.session_state:
                    st.session_state["batch_running"] = False

                with col_btn1:
                    if st.button("🚀 Lancer le lot", type="primary", disabled=st.session_state["batch_running"]):
                        st.session_state["batch_running"] = True
                        st.session_state["batch_results"] = []
                        st.session_state["batch_start_time"] = time.time()
                        st.rerun()

                with col_btn2:
                    if st.session_state["batch_running"]:
                        if st.button("❌ Annuler"):
                            st.session_state["batch_running"] = False
                            st.warning("Traitement annulé.")
                            st.rerun()

                if st.session_state["batch_running"]:
                    with st.status("Traitement du lot en cours...", expanded=True) as status:
                        progress_bar = st.progress(0)
                        status_text = st.empty()

                        for idx, row in df.iterrows():
                            if not st.session_state.get("batch_running", False):
                                break

                            pct = (idx) / len(df)
                            progress_bar.progress(pct)

                            try:
                                siren_val = str(row[col_siren]).strip() if col_siren and pd.notna(row[col_siren]) else None
                                if siren_val and siren_val.endswith('.0'): siren_val = siren_val[:-2]
                                rs_val = str(row[col_rs]).strip() if col_rs and pd.notna(row[col_rs]) else None

                                status_text.write(f"🔄 **{idx+1}/{len(df)}** : {rs_val or siren_val}...")

                                excel_row = {
                                    "fu": str(row.get("FU", "")),
                                    "site": str(row.get("Site", "")),
                                    "raison_sociale": rs_val,
                                    "siren": siren_val,
                                    "siret": None,
                                    "adresse": str(row.get("Adresse", "")) if "Adresse" in df.columns and pd.notna(row.get("Adresse")) else None,
                                    "statut": None,
                                    "forme_juridique": str(row.get("Forme légale", "")) if "Forme légale" in df.columns and pd.notna(row.get("Forme légale")) else None,
                                }

                                if idx > 0:
                                    time.sleep(1.5)

                                res = process_company(excel_row)
                                st.session_state["batch_results"].append(res)
                            except Exception as e:
                                status_text.write(f"❌ Erreur ligne {idx+1} : {e}")

                        if st.session_state["batch_running"]:
                            progress_bar.progress(1.0)
                            status.update(label="✅ Traitement terminé !", state="complete", expanded=False)
                            st.session_state["batch_running"] = False
                            st.session_state["batch_end_time"] = time.time()
                            st.session_state["batch_has_results"] = True
                            st.rerun()

                if st.session_state.get("batch_results"):
                    st.markdown("### Résultats du Lot")

                    nb_processed = len(st.session_state["batch_results"])
                    time_taken = st.session_state.get("batch_end_time", time.time()) - st.session_state.get("batch_start_time", time.time())
                    temps_humain = 19.7
                    temps_total_humain = nb_processed * temps_humain
                    temps_total_agent = time_taken / 60
                    time_saved = round(temps_total_humain - temps_total_agent, 1)
                    st.success(f"🎉 Traitement de {nb_processed} entreprises terminé en {round(time_taken, 1)}s. **Temps économisé : ~ {time_saved} minutes !**<br><small>(Estimation humaine précise : 19.7 min/dossier [Recherche: 5m, Lecture: 4.7m, Comparaison Sémantique: 5m, SIREN/NIC: 5m] × {nb_processed} dossiers = {temps_total_humain} min vs agent : {round(temps_total_agent, 1)} min)</small>", unsafe_allow_html=True)

                    try:
                        fd, path = tempfile.mkstemp(suffix=".xlsx")
                        os.close(fd)
                        export_to_excel(st.session_state["batch_results"], path, "Utilisateur (Lot)")
                        with open(path, "rb") as f:
                            st.download_button(
                                label="📥 Télécharger le Fichier Excel d'Audit Global",
                                data=f,
                                file_name=f"Audit_Entreprises_Lot_{time.strftime('%Y%m%d_%H%M')}.xlsx",
                                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                type="primary"
                            )
                    except Exception as e:
                        st.error(f"Erreur export lot : {e}")

                    apercu_data = []
                    for r in st.session_state["batch_results"]:
                        cmp = r["comparison"]
                        apercu_data.append({
                            "Société": r["excel_row"]["raison_sociale"],
                            "SIREN": r["excel_row"]["siren"],
                            "Verdict": cmp["verdict_global"],
                            "Commentaire": cmp["commentaire"]
                        })
                    st.dataframe(pd.DataFrame(apercu_data), use_container_width=True, hide_index=True)

        except Exception as e:
            st.error(f"Erreur lors de la lecture du fichier : {e}")

    st.markdown("</div>", unsafe_allow_html=True)


# ══════════════════════════════════════════════════════════════
#  ONGLET 3 : ASSISTANT IA (toujours accessible)
# ══════════════════════════════════════════════════════════════
with tab3:
    st.markdown("<div class='card'>", unsafe_allow_html=True)
    st.subheader("💬 Assistant IA — Dialogue sur les dossiers")

    # Déterminer quel résultat utiliser (priorité au dernier résultat)
    has_single = "last_single_result" in st.session_state
    has_batch = st.session_state.get("batch_results") and len(st.session_state["batch_results"]) > 0

    if not has_single and not has_batch:
        st.info("Aucune entreprise analysée pour le moment. Effectuez d'abord une recherche dans l'onglet **🔍 Recherche Unitaire** ou **📁 Traitement en Lot**.")
    else:
        choix = "Dernière recherche unitaire"
        if has_single and has_batch:
            choix = st.radio("Quel dossier questionner ?",
                             ["Dernière recherche unitaire", "Dernier lot traité"],
                             horizontal=True)

        if choix == "Dernier lot traité" and has_batch:
            st.caption("Le chat porte sur le **dernier résultat du lot**. Pour un autre, utilisez l'onglet recherche unitaire.")
            # Utiliser le dernier résultat du lot
            last_batch = st.session_state["batch_results"][-1]
            st.session_state["chat_batch_result"] = last_batch
            render_chat_interface("chat_batch_result", "_tab3")
        else:
            render_chat_interface("last_single_result", "_tab3")

    st.markdown("</div>", unsafe_allow_html=True)

# ── Footer ───────────────────────────────────────────────────
st.markdown("<div class='footer'>Agent IA Audit — V04</div>", unsafe_allow_html=True)
