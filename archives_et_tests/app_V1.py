import streamlit as st
import pandas as pd
import time
import os
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed

from core.llm_helper import extract_from_free_text, generate_summary, chat_about_company
from core.comparator import compare_company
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
    page_title="Agent Audit Entreprises V1",
    page_icon="🏢",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ── Sidebar / Copyright ──────────────────────────────────────
with st.sidebar:
    st.image("https://cdn-icons-png.flaticon.com/512/3252/3252994.png", width=80)
    st.markdown("## Agent IA Audit")
    st.markdown("---")
    st.markdown("ℹ️ **Conception & Développement :**")
    st.markdown("© **Najd BEN THABET**")
    st.markdown("*Expert Comptable*")
    st.markdown("---")
    st.caption("Version 1.0 - Optimisée pour un audit complet et automatisé sans hallucination.")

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


# ── Fonctions métier ─────────────────────────────────────────
def process_company(excel_row: dict) -> dict:
    """Traite une entreprise via toutes les sources."""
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


def display_result(res: dict, processing_time: float = 0):
    """Affiche le résultat d'une entreprise dans l'interface."""
    cmp = res["comparison"]
    verdict = cmp["verdict_global"]
    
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
            temps_gagne = round(5.0 - (processing_time / 60), 1)  # Est. 5min manuel
            st.markdown(f"<div class='metric-card'>⏱️ Temps gagné<br><b>~ {temps_gagne} min</b></div>", unsafe_allow_html=True)
            
    st.info(f"💡 **Résumé de l'Agent :** {res['resume']}")
    
    # 📊 Tableau comparatif (avec st.dataframe pour URL cliquable et copie facile)
    st.markdown("#### 📊 Comparaison détaillée")
    st.caption("Astuce : Cliquez sur une cellule pour la sélectionner, ou survolez le tableau pour le bouton copier.")
    
    excel = res["excel_row"]
    table_data = []
    
    table_data.append({
        "Source": "📄 Excel",
        "Raison Sociale": excel.get("raison_sociale"),
        "SIREN": excel.get("siren"),
        "SIRET Siège": excel.get("siret"),
        "Forme": excel.get("forme_juridique"),
        "Adresse": excel.get("adresse"),
        "Statut": excel.get("statut"),
        "URL": None
    })
    
    sources_order = ["Infogreffe", "Pappers", "INSEE", "INPI", "entreprises.gouv.fr", "data.gouv.fr"]
    src_dict = res["source_results"]
    
    for src in sources_order:
        s_data = src_dict.get(src, {})
        table_data.append({
            "Source": src,
            "Raison Sociale": s_data.get("raison_sociale"),
            "SIREN": s_data.get("siren"),
            "SIRET Siège": s_data.get("siret_siege"),
            "Forme": s_data.get("forme_juridique"),
            "Adresse": s_data.get("adresse_siege"),
            "Statut": s_data.get("statut"),
            "URL": s_data.get("url_source")
        })
        
    df = pd.DataFrame(table_data)
    
    st.dataframe(
        df,
        use_container_width=True,
        hide_index=True,
        column_config={
            "URL": st.column_config.LinkColumn("Lien Source", display_text="Ouvrir ↗"),
            "Source": st.column_config.TextColumn("Source", width="medium"),
            "Raison Sociale": st.column_config.TextColumn("Raison Sociale"),
            "Adresse": st.column_config.TextColumn("Adresse"),
        }
    )
    
    # 🏢 Vue Établissements (avec filtre)
    st.markdown("<br>#### 🏢 Établissements détectés", unsafe_allow_html=True)
    
    etab_filter = st.radio("Filtre d'établissements :", ["Tous", "Actifs", "Fermés"], horizontal=True)
    
    etabs_data = []
    for src in sources_order:
        s_data = src_dict.get(src, {})
        for et in s_data.get("etablissements", []):
            st_val = et.get("statut", "").lower()
            
            # Application du filtre
            if etab_filter == "Actifs" and st_val != "actif": continue
            if etab_filter == "Fermés" and st_val != "cessé": continue
            
            etabs_data.append({
                "SIRET": et.get("siret"),
                "Adresse": et.get("adresse"),
                "Siège": "Oui" if et.get("est_siege") else "Non",
                "Statut": "🟢 Actif" if st_val == "actif" else "🔴 Fermé",
                "Date Fermeture": et.get("date_fermeture", ""),
                "Source": src
            })
            
    if etabs_data:
        df_etab = pd.DataFrame(etabs_data)
        st.dataframe(
            df_etab,
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.write("Aucun établissement trouvé selon vos critères.")


# ── Interface principale ──────────────────────────────────────
st.title("🏢 Agent IA — Audit & Corroboration informations d'Entreprises")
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
        free_text = st.text_area("Texte libre", height=100)
        
    if st.button("Lancer la vérification unitaire", type="primary"):
        excel_row = {
            "siren": search_siren.strip() if search_siren else None,
            "raison_sociale": search_raison.strip() if search_raison else None,
        }
        
        if free_text.strip():
            with st.spinner("🤖 Interprétation du texte par l'IA (Groq)..."):
                extracted = extract_from_free_text(free_text)
                if extracted.get("siren"): excel_row["siren"] = extracted["siren"]
                if extracted.get("raison_sociale"): excel_row["raison_sociale"] = extracted["raison_sociale"]
                if extracted.get("siret"): excel_row["siret"] = extracted["siret"]
                if extracted.get("forme_juridique"): excel_row["forme_juridique"] = extracted["forme_juridique"]
                if extracted.get("adresse"): excel_row["adresse"] = extracted["adresse"]
                if extracted.get("statut"): excel_row["statut"] = extracted["statut"]
                st.success("Données extraites du texte avec succès.")
                
        if not excel_row.get("siren") and not excel_row.get("raison_sociale"):
            st.error("Veuillez saisir un SIREN, une Raison Sociale, ou coller un texte.")
        else:
            with st.spinner("🔍 Interrogation des 6 sources en cours (peut prendre 10-15s)..."):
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
        
        current_res_id = st.session_state["last_single_result"]["excel_row"].get("siren") or st.session_state["last_single_result"]["excel_row"].get("raison_sociale") or "inconnu"
        if "chat_history" not in st.session_state or st.session_state.get("chat_current_id") != current_res_id:
            st.session_state["chat_history"] = []
            st.session_state["chat_current_id"] = current_res_id
            
        for msg in st.session_state["chat_history"]:
            st.chat_message(msg["role"]).write(msg["content"])
            
        if prompt := st.chat_input("Posez une question sur cette entreprise (ex: 'Quels sont les écarts ?', 'Fais-moi un résumé')"):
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
                    # Est. 5min per dossier
                    time_saved = (nb_processed * 5) - (time_taken / 60)
                    st.success(f"🎉 Traitement de {nb_processed} entreprises terminé en {round(time_taken, 1)}s. **Temps économisé : ~ {round(time_saved, 1)} minutes !**")
                    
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
