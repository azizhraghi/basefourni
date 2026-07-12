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
    page_title="Agent Audit Entreprises",
    page_icon="🏢",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── Styles CSS personnalisés ─────────────────────────────────
st.markdown("""
<style>
    .verdict-conforme { color: #00C896; font-weight: bold; }
    .verdict-corriger { color: #FFB347; font-weight: bold; }
    .verdict-inconnu  { color: #FF4B4B; font-weight: bold; }
    .etab-actif { color: #00C896; font-weight: bold; }
    .etab-ferme { color: #FF4B4B; font-weight: bold; }
    .card {
        background-color: #1A1F2E;
        padding: 1.5rem;
        border-radius: 0.5rem;
        border: 1px solid #2D3748;
        margin-bottom: 1rem;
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
    
    # Exécution parallèle (2 max pour Pappers/Infogreffe, plus pour APIs)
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
                # Fallback vide
                c = future_to_conn[future]
                source_results.append(c.empty_result(erreur=str(e)))
                
    comparison = compare_company(excel_row, source_results)
    
    # Résumé LLM
    nom_entreprise = raison or siren or "Entreprise inconnue"
    resume_llm = generate_summary(comparison, nom_entreprise)
    
    # Construction de l'objet final
    final_source_dict = {r["source"]: r for r in source_results}
    
    return {
        "excel_row": excel_row,
        "source_results": final_source_dict,
        "comparison": comparison,
        "resume": resume_llm
    }


def display_result(res: dict):
    """Affiche le résultat d'une entreprise dans l'interface."""
    cmp = res["comparison"]
    verdict = cmp["verdict_global"]
    
    color_class = {
        "CONFORME": "verdict-conforme",
        "À CORRIGER": "verdict-corriger",
        "NON TROUVÉ": "verdict-inconnu"
    }.get(verdict, "verdict-inconnu")
    
    emoji = {"CONFORME": "✅", "À CORRIGER": "⚠️", "NON TROUVÉ": "❓"}.get(verdict, "❓")
    
    st.markdown(f"### {emoji} Verdict : <span class='{color_class}'>{verdict}</span>", unsafe_allow_html=True)
    st.info(f"💡 **Résumé de l'Agent :** {res['resume']}")
    
    # Tableau comparatif
    st.markdown("#### 📊 Comparaison détaillée")
    
    cols_display = ["Source", "Raison Sociale", "SIREN", "SIRET Siège", "Forme", "Adresse", "Statut", "URL"]
    
    # Ligne Excel
    excel = res["excel_row"]
    table_data = []
    table_data.append({
        "Source": "📄 Excel Source",
        "Raison Sociale": excel.get("raison_sociale", "—"),
        "SIREN": excel.get("siren", "—"),
        "SIRET Siège": excel.get("siret", "—"),
        "Forme": excel.get("forme_juridique", "—"),
        "Adresse": excel.get("adresse", "—"),
        "Statut": excel.get("statut", "—"),
        "URL": "—"
    })
    
    # Lignes sources
    sources_order = ["Infogreffe", "Pappers", "INSEE", "INPI", "entreprises.gouv.fr", "data.gouv.fr"]
    src_dict = res["source_results"]
    
    for src in sources_order:
        s_data = src_dict.get(src, {})
        url = s_data.get("url_source")
        url_link = f'<a href="{url}" target="_blank">Lien</a>' if url else "—"
        
        table_data.append({
            "Source": src,
            "Raison Sociale": s_data.get("raison_sociale", "—") or "—",
            "SIREN": s_data.get("siren", "—") or "—",
            "SIRET Siège": s_data.get("siret_siege", "—") or "—",
            "Forme": s_data.get("forme_juridique", "—") or "—",
            "Adresse": s_data.get("adresse_siege", "—") or "—",
            "Statut": s_data.get("statut", "—") or "—",
            "URL": url_link
        })
        
    df = pd.DataFrame(table_data)
    st.write(df.to_html(escape=False, index=False), unsafe_allow_html=True)
    
    # Vue Établissements
    st.markdown("<br>#### 🏢 Établissements détectés", unsafe_allow_html=True)
    etabs_data = []
    for src in sources_order:
        s_data = src_dict.get(src, {})
        for et in s_data.get("etablissements", []):
            st_class = "etab-actif" if et.get("statut") == "actif" else "etab-ferme"
            st_text = f"<span class='{st_class}'>{et.get('statut', '—').upper()}</span>"
            
            etabs_data.append({
                "SIRET": et.get("siret", "—"),
                "Adresse": et.get("adresse", "—"),
                "Siège ?": "Oui" if et.get("est_siege") else "Non",
                "Statut": st_text,
                "Source": src
            })
            
    if etabs_data:
        df_etab = pd.DataFrame(etabs_data)
        st.write(df_etab.to_html(escape=False, index=False), unsafe_allow_html=True)
    else:
        st.write("Aucun établissement trouvé.")


# ── Interface principale ──────────────────────────────────────
st.title("🏢 Agent IA — Audit & Corroboration d'Entreprises")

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
        
        # Extraction depuis texte libre si présent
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
                result = process_company(excel_row)
                st.session_state["last_single_result"] = result
                
    st.markdown("</div>", unsafe_allow_html=True)
    
    # Affichage du dernier résultat
    if "last_single_result" in st.session_state:
        st.markdown("<hr>", unsafe_allow_html=True)
        display_result(st.session_state["last_single_result"])
        
        # Bouton export
        if st.button("📥 Télécharger rapport Excel de cette recherche"):
            fd, path = tempfile.mkstemp(suffix=".xlsx")
            os.close(fd)
            export_to_excel([st.session_state["last_single_result"]], path, "Utilisateur (Unitaire)")
            with open(path, "rb") as f:
                st.download_button("Cliquez ici pour télécharger", f, file_name="Rapport_Audit_Unitaire.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                
        # Interface Conversationnelle
        st.markdown("<hr>", unsafe_allow_html=True)
        st.subheader("💬 Assistant IA pour ce dossier")
        
        # Initialisation historique du chat pour ce résultat spécifique
        current_res_id = st.session_state["last_single_result"]["excel_row"].get("siren") or st.session_state["last_single_result"]["excel_row"].get("raison_sociale") or "inconnu"
        if "chat_history" not in st.session_state or st.session_state.get("chat_current_id") != current_res_id:
            st.session_state["chat_history"] = []
            st.session_state["chat_current_id"] = current_res_id
            
        # Affichage historique
        for msg in st.session_state["chat_history"]:
            st.chat_message(msg["role"]).write(msg["content"])
            
        # Input utilisateur
        if prompt := st.chat_input("Posez une question sur cette entreprise (ex: 'Quels sont les écarts ?', 'Combien y a-t-il d'établissements ouverts ?')"):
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
            df = pd.read_excel(uploaded_file, nrows=MAX_BATCH_SIZE + 10) # Lire un peu plus pour vérifier la limite
            st.write(f"Fichier chargé : {len(df)} lignes trouvées.")
            
            if len(df) > MAX_BATCH_SIZE:
                st.warning(f"⚠️ Le fichier contient {len(df)} lignes. Seules les {MAX_BATCH_SIZE} premières seront traitées.")
                df = df.head(MAX_BATCH_SIZE)
                
            # Mapping flexible des colonnes
            cols = [c.lower() for c in df.columns]
            col_siren = next((c for c in df.columns if "siren" in c.lower()), None)
            col_rs = next((c for c in df.columns if "soci" in c.lower() or "raison" in c.lower()), None)
            
            if not col_siren and not col_rs:
                st.error("Impossible de trouver une colonne 'SIREN' ou 'Société' dans le fichier.")
            else:
                st.dataframe(df.head(5))
                
                col_btn1, col_btn2 = st.columns([1, 4])
                
                if "batch_results" not in st.session_state:
                    st.session_state["batch_results"] = []
                if "batch_running" not in st.session_state:
                    st.session_state["batch_running"] = False
                    
                with col_btn1:
                    if st.button("🚀 Lancer le lot", type="primary", disabled=st.session_state["batch_running"]):
                        st.session_state["batch_running"] = True
                        st.session_state["batch_results"] = []
                        st.rerun()
                        
                with col_btn2:
                    if st.session_state["batch_running"]:
                        if st.button("❌ Annuler"):
                            st.session_state["batch_running"] = False
                            st.warning("Traitement annulé.")
                            st.rerun()
                            
                # Exécution du lot
                if st.session_state["batch_running"]:
                    progress_bar = st.progress(0)
                    status_text = st.empty()
                    
                    for idx, row in df.iterrows():
                        if not st.session_state.get("batch_running", False):
                            break # Annulation
                            
                        pct = (idx) / len(df)
                        progress_bar.progress(pct)
                        
                        siren_val = str(row[col_siren]).strip() if col_siren and pd.notna(row[col_siren]) else None
                        if siren_val and siren_val.endswith('.0'): siren_val = siren_val[:-2] # Correction pandas
                        
                        rs_val = str(row[col_rs]).strip() if col_rs and pd.notna(row[col_rs]) else None
                        
                        status_text.write(f"⏳ Traitement de : **{rs_val or siren_val}** ({idx+1}/{len(df)})...")
                        
                        # Construction de la ligne Excel pivot
                        excel_row = {
                            "fu": str(row.get("FU", "")),
                            "site": str(row.get("Site", "")),
                            "raison_sociale": rs_val,
                            "siren": siren_val,
                            "siret": None, # À extraire si présent
                            "adresse": str(row.get("Adresse", "")) if "Adresse" in df.columns and pd.notna(row.get("Adresse")) else None,
                            "statut": None,
                            "forme_juridique": str(row.get("Forme légale", "")) if "Forme légale" in df.columns and pd.notna(row.get("Forme légale")) else None,
                        }
                        
                        # Pause de 1-2s entre les entreprises pour éviter le ban
                        if idx > 0:
                            time.sleep(1.5)
                            
                        res = process_company(excel_row)
                        st.session_state["batch_results"].append(res)
                        
                    if st.session_state["batch_running"]:
                        progress_bar.progress(1.0)
                        status_text.success("✅ Traitement par lot terminé !")
                        st.session_state["batch_running"] = False
                        st.rerun()
                        
                # Affichage des résultats
                if st.session_state.get("batch_results"):
                    st.markdown("### Résultats du Lot")
                    
                    # Génération fichier export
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
                        
                    # Aperçu
                    apercu_data = []
                    for r in st.session_state["batch_results"]:
                        cmp = r["comparison"]
                        apercu_data.append({
                            "Société": r["excel_row"]["raison_sociale"],
                            "SIREN": r["excel_row"]["siren"],
                            "Verdict": cmp["verdict_global"],
                            "Commentaire": cmp["commentaire"]
                        })
                    st.dataframe(pd.DataFrame(apercu_data), use_container_width=True)
                    
        except Exception as e:
            st.error(f"Erreur lors de la lecture du fichier : {e}")
            
    st.markdown("</div>", unsafe_allow_html=True)
