import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import time
import os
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

# ── Configuration de la page ─────────────────────────────────
st.set_page_config(
    page_title="Agent Audit Entreprises V2",
    page_icon="🏢",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Sidebar / Copyright ──────────────────────────────────────
with st.sidebar:
    st.image("https://cdn-icons-png.flaticon.com/512/3252/3252994.png", width=80)
    st.markdown("## Agent IA Audit V2")
    st.markdown("---")
    st.markdown("ℹ️ **Conception & Développement :**")
    st.markdown("© **Najd BEN THABET**")
    st.markdown("*Expert Comptable*")
    st.markdown("---")
    
    st.markdown("### 🧠 Moteur IA Actif")
    
    st.markdown("---")
    st.caption("Version 2.0 - Scraping profond, cascade LLM et Clic-Copier interactif.")

# ── Styles CSS personnalisés ─────────────────────────────────
st.markdown("""
<style>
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
    
    /* Styles pour la table interactive native Streamlit */
    .stDataFrame td[data-testid="stTableCell"] {
        cursor: copy !important;
    }
</style>
""", unsafe_allow_html=True)


# ── Initialisation des connecteurs ───────────────────────────
@st.cache_resource
def get_connectors():
    return [
        InfogreffeConnector(),
        PappersConnector(),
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
            overflow-y: auto;
            border-radius: 8px;
            border: 1px solid #2D3748;
            margin-bottom: 1rem;
        }
        .table-wrapper::-webkit-scrollbar { width: 8px; }
        .table-wrapper::-webkit-scrollbar-track { background: #1A202C; }
        .table-wrapper::-webkit-scrollbar-thumb { background: #4A5568; border-radius: 4px; }
        .custom-table {
            width: 100%;
            border-collapse: separate;
            border-spacing: 0;
            font-family: 'Inter', sans-serif;
            color: #E2E8F0;
            background-color: #1A202C;
        }
        .custom-table thead {
            position: sticky;
            top: 0;
            z-index: 10;
        }
        .custom-table th {
            background-color: #2D3748;
            padding: 12px;
            text-align: left;
            border-bottom: 2px solid #4A5568;
            font-weight: 600;
            white-space: nowrap;
        }
        .custom-table td {
            padding: 10px 12px;
            border-bottom: 1px solid #2D3748;
            cursor: copy;
            transition: all 0.2s;
            position: relative;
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
        .custom-table td.error-cell.copied {
            border-color: #00C896 !important;
        }
        .source-excel {
            background-color: rgba(43, 108, 176, 0.2);
            font-weight: bold;
        }
        .source-excel td {
            background-color: rgba(43, 108, 176, 0.2);
        }
        .copy-toast {
            position: fixed;
            top: 20px;
            right: 20px;
            background: #00C896;
            color: white;
            padding: 10px 20px;
            border-radius: 5px;
            font-weight: bold;
            opacity: 0;
            transition: opacity 0.3s;
            pointer-events: none;
            z-index: 9999;
        }
    </style>
    
    <div id="toast" class="copy-toast">✅ Copié !</div>
    <div class="table-wrapper">
    <table class="custom-table">
        <thead>
            <tr>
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
    html += "<p style='color:#A0AEC0; font-size:13px;'>👉 Astuce : Cliquez sur n'importe quelle cellule pour copier son contenu instantanément.</p>"
    
    components.html(html, height=150 + (min(len(df), 10) * 45), scrolling=True)


# ── Fonctions métier ─────────────────────────────────────────
def process_company(excel_row: dict) -> dict:
    siren = excel_row.get("siren")
    raison = excel_row.get("raison_sociale")
    
    source_results = []
    connectors = get_connectors()
    
    with ThreadPoolExecutor(max_workers=3) as executor:
        future_to_conn = {
            executor.submit(c.fetch_company, siren, raison): c 
            for c in connectors
        }
        for future in as_completed(future_to_conn):
            try:
                res = future.result()
                source_results.append(res)
            except Exception as e:
                c = future_to_conn[future]
                source_results.append(c.empty_result(erreur=str(e)))
                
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
    
    # Header & Temps gagné
    col_h1, col_h2 = st.columns([3, 1])
    with col_h1:
        st.markdown(f"### {emoji} Verdict : <span class='{color_class}'>{verdict}</span>", unsafe_allow_html=True)
    with col_h2:
        if processing_time > 0:
            temps_humain = 20.0  # Recherche 6 sources + lecture + vérif croisée humaine
            temps_agent = processing_time / 60
            temps_gagne = round(temps_humain - temps_agent, 1)
            st.markdown(f"<div class='metric-card'>⏱️ Temps gagné<br><b>~ {temps_gagne} min</b></div>", unsafe_allow_html=True)
            
    st.info(f"💡 **Résumé de l'Agent :** {res['resume']}")
    
    # 📊 Tableau comparatif interactif (Clic-Copier)
    st.markdown("#### 📊 Comparaison détaillée")
    
    excel = res["excel_row"]
    table_data = []
    
    FIXED_COLS = ["Source", "Raison Sociale", "SIREN", "SIRET Siège", "Forme", "Adresse", "Statut", "Nb Établissements", "URL"]
    COMPARISON_FIELDS = {
        "Raison Sociale": "raison_sociale",
        "SIREN": "siren",
        "SIRET Siège": "siret_siege",
        "Forme": "forme_juridique",
        "Adresse": "adresse_siege",
        "Statut": "statut",
    }
    
    table_data.append({
        "Source": "📄 Excel",
        "Raison Sociale": excel.get("raison_sociale"),
        "SIREN": excel.get("siren"),
        "SIRET Siège": excel.get("siret"),
        "Forme": _format_forme(excel.get("forme_juridique")),
        "Adresse": _clean_adresse(excel.get("adresse")),
        "Statut": excel.get("statut"),
        "Nb Établissements": None,
        "URL": None
    })
    
    sources_order = ["Infogreffe", "Pappers", "INSEE", "INPI", "entreprises.gouv.fr", "data.gouv.fr"]
    src_dict = res["source_results"]
    
    for src in sources_order:
        s_data = src_dict.get(src, {})
        etabs = s_data.get("etablissements") or []
        table_data.append({
            "Source": src,
            "Raison Sociale": s_data.get("raison_sociale"),
            "SIREN": s_data.get("siren"),
            "SIRET Siège": s_data.get("siret_siege"),
            "Forme": _format_forme(s_data.get("forme_juridique")),
            "Adresse": _clean_adresse(s_data.get("adresse_siege")),
            "Statut": s_data.get("statut"),
            "Nb Établissements": len(etabs) if etabs else 0,
            "URL": s_data.get("url_source")
        })
        
    df = pd.DataFrame(table_data, columns=FIXED_COLS)
    
    # Build error matrix (source_row × field → error)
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
    
    # 🏢 Vue Établissements (avec filtres V1 — radio horizontal)
    st.markdown("<br>#### 🏢 Établissements détectés", unsafe_allow_html=True)
    
    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1:
        etab_statut_filter = st.radio("Statut :", ["Tous", "Actifs", "Fermés"], horizontal=True, index=0, key="etab_statut_radio")
    with col_f2:
        etab_type_filter = st.radio("Type d'établissement :", ["Tous", "Principal", "Secondaire"], horizontal=True, index=0, key="etab_type_radio")
    with col_f3:
        all_sources = ["Toutes"] + sources_order
        etab_source_filter = st.selectbox("Source :", all_sources)
    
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
            
            etabs_data.append({
                "Source": src,
                "SIRET": et.get("siret"),
                "Adresse": et.get("adresse"),
                "Établissement": etab_type_str,
                "Statut": "🟢 Actif" if st_val == "actif" else "🔴 Fermé",
                "Date Fermeture": et.get("date_fermeture") or "",
                "_is_siege": is_siege
            })
            
    if etabs_data:
        df_etab = pd.DataFrame(etabs_data)
        
        def highlight_principal(row):
            if row['_is_siege']:
                return ['font-weight: bold; background-color: rgba(255, 255, 255, 0.05)'] * len(row)
            return [''] * len(row)
            
        df_display = df_etab.drop(columns=['_is_siege'])
        styled_df = df_display.style.apply(highlight_principal, axis=1)
        
        st.dataframe(
            styled_df,
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("Aucun établissement ne correspond à vos filtres.")


# ── Interface principale ──────────────────────────────────────
st.title("🏢 Agent IA V2 — Audit & Corroboration d'Entreprises")
st.markdown("Vérifiez automatiquement la fiabilité de vos fiches fournisseurs avec **6 sources officielles**.")

tab1, tab2 = st.tabs(["🔍 Recherche Unitaire", "📁 Traitement en Lot (Excel)"])

# ── ONGLET 1 : RECHERCHE UNITAIRE ──
with tab1:
    st.markdown("<div class='card'>", unsafe_allow_html=True)
    st.subheader("Vérification d'une entreprise")
    
    col1, col2 = st.columns(2)
    with col1:
        search_siren = st.text_input("N° SIREN (9 chiffres)")
        search_raison = st.text_input("Raison Sociale")
    
    with col2:
        st.write("Ou coller un texte libre (ex: Kbis) :")
        free_text = st.text_area("Texte libre", height=100, help="L'IA lira ce texte et extraira automatiquement toutes les informations (Siren, Adresse, Établissements, etc.)")
        
    if st.button("Lancer la vérification unitaire", type="primary"):
        excel_row = {
            "siren": search_siren.strip() if search_siren else None,
            "raison_sociale": search_raison.strip() if search_raison else None,
        }
        
        if free_text.strip():
            with st.spinner("🤖 Interprétation du texte par la cascade IA (Groq → Mistral)..."):
                extracted = extract_from_free_text(free_text)
                
                if extracted.get("siren"): excel_row["siren"] = extracted["siren"]
                if extracted.get("raison_sociale"): excel_row["raison_sociale"] = extracted["raison_sociale"]
                if extracted.get("siret"): excel_row["siret"] = extracted["siret"]
                if extracted.get("forme_juridique"): excel_row["forme_juridique"] = extracted["forme_juridique"]
                if extracted.get("adresse"): excel_row["adresse"] = extracted["adresse"]
                if extracted.get("statut"): excel_row["statut"] = extracted["statut"]
                
                llm_used = extracted.get("_llm_source", "IA")
                st.success(f"Données extraites avec succès via {llm_used}.")
                
                # Afficher ce qui a été extrait pour que l'utilisateur valide
                with st.expander("Voir les données extraites du texte"):
                    st.json({k:v for k,v in extracted.items() if k != "_llm_source" and v})
                
        if not excel_row.get("siren") and not excel_row.get("raison_sociale"):
            st.error("Veuillez saisir un SIREN, une Raison Sociale, ou coller un texte.")
        else:
            with st.spinner("🔍 Interrogation des 6 sources avec scraping profond en cours..."):
                start_time = time.time()
                result = process_company(excel_row)
                end_time = time.time()
                
                st.session_state["last_single_result"] = result
                st.session_state["last_single_time"] = end_time - start_time
                
    st.markdown("</div>", unsafe_allow_html=True)
    
    if "last_single_result" in st.session_state:
        st.markdown("<hr>", unsafe_allow_html=True)
        display_result(st.session_state["last_single_result"], st.session_state.get("last_single_time", 0))
        
        if st.button("📥 Télécharger rapport Excel de cette recherche"):
            fd, path = tempfile.mkstemp(suffix=".xlsx")
            os.close(fd)
            export_to_excel([st.session_state["last_single_result"]], path, "Utilisateur (Unitaire)")
            with open(path, "rb") as f:
                st.download_button("Cliquez ici pour télécharger", f, file_name="Rapport_Audit_Unitaire.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                
        # Interface Conversationnelle
        st.markdown("<hr>", unsafe_allow_html=True)
        st.subheader("💬 Assistant IA pour ce dossier")
        st.caption("Posez des questions libres (ex: 'Qui est le dirigeant ?', 'Résume l'historique').")
        
        current_res_id = st.session_state["last_single_result"]["excel_row"].get("siren") or st.session_state["last_single_result"]["excel_row"].get("raison_sociale") or "inconnu"
        if "chat_history" not in st.session_state or st.session_state.get("chat_current_id") != current_res_id:
            st.session_state["chat_history"] = []
            st.session_state["chat_current_id"] = current_res_id
            
        for msg in st.session_state["chat_history"]:
            st.chat_message(msg["role"]).write(msg["content"])
            
        if prompt := st.chat_input("Votre question..."):
            st.chat_message("user").write(prompt)
            st.session_state["chat_history"].append({"role": "user", "content": prompt})
            
            with st.spinner("Réflexion de l'IA..."):
                response = chat_about_company(prompt, st.session_state["last_single_result"], st.session_state["chat_history"])
                
            st.chat_message("assistant").write(response)
            st.session_state["chat_history"].append({"role": "assistant", "content": response})


# ── ONGLET 2 : TRAITEMENT EN LOT ──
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
                            
                # Exécution du lot avec st.status
                if st.session_state["batch_running"]:
                    
                    with st.status("Traitement du lot en cours...", expanded=True) as status:
                        progress_bar = st.progress(0)
                        status_text = st.empty()
                        
                        for idx, row in df.iterrows():
                            if not st.session_state.get("batch_running", False):
                                break
                                
                            pct = (idx) / len(df)
                            progress_bar.progress(pct)
                            
                            siren_val = str(row[col_siren]).strip() if col_siren and pd.notna(row[col_siren]) else None
                            if siren_val and siren_val.endswith('.0'): siren_val = siren_val[:-2]
                            rs_val = str(row[col_rs]).strip() if col_rs and pd.notna(row[col_rs]) else None
                            
                            status_text.write(f"🔄 **Recherche {idx+1}/{len(df)}** : {rs_val or siren_val}...")
                            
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
                            
                        if st.session_state["batch_running"]:
                            progress_bar.progress(1.0)
                            status.update(label="✅ Traitement terminé !", state="complete", expanded=False)
                            st.session_state["batch_running"] = False
                            st.session_state["batch_end_time"] = time.time()
                            st.rerun()
                        
                # Affichage des résultats Lot
                if st.session_state.get("batch_results"):
                    st.markdown("### Résultats du Lot")
                    
                    nb_processed = len(st.session_state["batch_results"])
                    time_taken = st.session_state.get("batch_end_time", time.time()) - st.session_state.get("batch_start_time", time.time())
                    temps_humain = 20.0  # minutes par dossier (recherche 6 sources + vérif croisée)
                    temps_total_humain = nb_processed * temps_humain
                    temps_total_agent = time_taken / 60
                    time_saved = round(temps_total_humain - temps_total_agent, 1)
                    st.success(f"🎉 Traitement de {nb_processed} entreprises terminé en {round(time_taken, 1)}s. **Temps économisé : ~ {time_saved} minutes !**<br><small>(Estimation humaine : {temps_humain} min/dossier × {nb_processed} dossiers = {temps_total_humain} min vs agent : {round(temps_total_agent, 1)} min)</small>", unsafe_allow_html=True)
                    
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

# Pied de page
st.markdown("---")
st.markdown("<div style='text-align: center; color: gray;'><small>© Najd BEN THABET - Développeur de l'Agent IA</small></div>", unsafe_allow_html=True)
