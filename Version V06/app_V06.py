# ?? Auto-install Dependances ??????????????????????????????????
import subprocess, sys, os, importlib
for pkg in ["patchright", "2captcha-python", "selectolax", "tenacity"]:
    try:
        importlib.import_module(pkg.replace("-", "_") if pkg == "2captcha-python" else pkg)
    except ImportError:
        subprocess.check_call([sys.executable, "-m", "pip", "install", pkg, "-q"])

import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import time, re, tempfile, json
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

# Le temps de base n'est plus fixe, il sera calculé dynamiquement
# TEMPS_HUMAIN_PAR_DOSSIER = 8.5 

st.set_page_config(
    page_title="Agent Audit Entreprises V06",
    page_icon="??",
    layout="wide",
    initial_sidebar_state="collapsed",
)

st.markdown("""
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
    * { font-family: 'Inter', sans-serif !important; }
    [data-testid="collapsedControl"] { display: none !important; }
    section[data-testid="stSidebar"] { display: none !important; }
    header[data-testid="stHeader"] { display: none; }
    .verdict-conforme { color: #00C896; font-weight: bold; }
    .verdict-corriger { color: #FFB347; font-weight: bold; }
    .verdict-inconnu  { color: #FF4B4B; font-weight: bold; }
    .card { background-color: #1A1F2E; padding: 1.2rem 1.5rem; border-radius: 10px; border: 1px solid #2D3748; margin-bottom: 1rem; }
    .metric-card { background: linear-gradient(135deg, #1A2744, #1e3a5f); padding: 0.8rem 1rem; border-radius: 10px; text-align: center; border-left: 4px solid #00C896; font-size: 13px; }
    .ia-badge { display: inline-flex; align-items: center; gap: 6px; background: linear-gradient(135deg, #2D3748, #4A5568); padding: 5px 14px; border-radius: 20px; font-size: 12px; color: #E2E8F0; border: 1px solid #5A67D8; margin-bottom: 0.5rem; }
    .fiche-confirmee { background: linear-gradient(135deg, rgba(0,200,150,0.08), rgba(0,200,150,0.03)); border: 1px solid rgba(0,200,150,0.3); border-radius: 10px; padding: 1rem 1.5rem; margin: 1rem 0; }
    .fiche-confirmee h4 { color: #00C896; margin-bottom: 0.8rem; }
    .fiche-field { display: flex; gap: 10px; margin: 4px 0; font-size: 13px; }
    .fiche-label { color: #718096; min-width: 130px; }
    .fiche-value-ok { color: #00C896; font-weight: 500; }
    .fiche-value-ko { color: #FFB347; font-weight: 500; }
    .fiche-value-na { color: #4A5568; }
    .table-wrapper { max-height: 320px; overflow: auto; border-radius: 8px; border: 1px solid #2D3748; margin-bottom: 0.5rem; }
    .table-wrapper::-webkit-scrollbar { width: 6px; height: 6px; }
    .table-wrapper::-webkit-scrollbar-track { background: #1A202C; }
    .table-wrapper::-webkit-scrollbar-thumb { background: #4A5568; border-radius: 4px; }
    .cmp-table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 12px; color: #E2E8F0; background-color: #1A202C; table-layout: fixed; }
    .cmp-table colgroup col:nth-child(1) { width: 11%; }
    .cmp-table colgroup col:nth-child(2) { width: 15%; }
    .cmp-table colgroup col:nth-child(3) { width: 9%; }
    .cmp-table colgroup col:nth-child(4) { width: 8%; }
    .cmp-table colgroup col:nth-child(5) { width: 7%; }
    .cmp-table colgroup col:nth-child(6) { width: 20%; }
    .cmp-table colgroup col:nth-child(7) { width: 7%; }
    .cmp-table colgroup col:nth-child(8) { width: 12%; }
    .cmp-table colgroup col:nth-child(9) { width: 6%; }
    .cmp-table thead { position: sticky; top: 0; z-index: 10; }
    .cmp-table th { background-color: #2D3748; padding: 7px 8px; text-align: left; border-bottom: 2px solid #4A5568; font-weight: 700; font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .cmp-table td { padding: 6px 8px; border-bottom: 1px solid #2D3748; font-size: 12px; font-weight: 400; cursor: copy; word-break: break-word; overflow: hidden; transition: background 0.15s; }
    .cmp-table tr:hover td { background-color: #2A3342; }
    .cmp-table td.ok-cell { border: 2px solid #00C896 !important; background-color: transparent !important; }
    .cmp-table td.err-cell { border: 2px solid #FF4B4B !important; background-color: transparent !important; }
    .cmp-table td.copied { border: 2px solid #63B3ED !important; background-color: rgba(99,179,237,0.1) !important; color: #63B3ED; font-weight: 600; }
    .source-excel td { background-color: rgba(43,108,176,0.15); font-weight: 600; }
    .copy-toast { position: fixed; top: 16px; right: 16px; background: #2D3748; color: #63B3ED; padding: 8px 16px; border-radius: 6px; font-size: 12px; font-weight: 600; border: 1px solid #63B3ED; opacity: 0; pointer-events: none; z-index: 9999; transition: opacity 0.25s; }
    .resume-box { background: #1A1F2E; border: 1px solid #2D3748; border-radius: 8px; padding: 10px 14px; font-size: 13px; line-height: 1.6; margin-bottom: 0.8rem; }
    .stDataFrame table { font-size: 12px !important; font-weight: 400 !important; }
    .stDataFrame th { font-weight: 700 !important; }
    .stDataFrame thead tr th { position: sticky !important; top: 0 !important; z-index: 10 !important; background-color: #2D3748 !important; }
    .voice-btn { display: inline-flex; align-items: center; gap: 6px; background: #2D3748; border: 1px solid #4A5568; border-radius: 20px; padding: 6px 14px; font-size: 12px; color: #E2E8F0; cursor: pointer; transition: all 0.2s; }
    .voice-btn:hover { background: #4A5568; border-color: #5A67D8; }
    .voice-btn.listening { background: rgba(255,75,75,0.15); border-color: #FF4B4B; color: #FF4B4B; }
    .footer { text-align: center; color: #4A5568; font-size: 11px; padding: 16px 0 8px; border-top: 1px solid #2D3748; margin-top: 24px; }
</style>
""", unsafe_allow_html=True)



# ?? Connecteurs ???????????????????????????????????????????????
@st.cache_resource
def get_connectors(use_scrapers: bool = False):
    captcha_key = os.environ.get("CAPTCHA_API_KEY", "")
    base = [INSEEConnector(), INPIConnector(), EntreprisesGouvConnector(), DataGouvConnector()]
    if use_scrapers and captcha_key:
        base = [InfogreffeConnector(captcha_api_key=captcha_key, headless=True),
                PappersConnector(captcha_api_key=captcha_key, headless=True)] + base
    return base


# ?? Tableau HTML interactif avec cellules vertes/rouges ??????
def render_comparison_table(df, ok_cells: dict = None, error_cells: dict = None):
    if ok_cells is None: ok_cells = {}
    if error_cells is None: error_cells = {}

    html = '<div id="toast-v6" class="copy-toast">Copie</div><div class="table-wrapper"><table class="cmp-table"><colgroup>'
    for _ in df.columns:
        html += "<col>"
    html += "</colgroup><thead><tr>"
    for col in df.columns:
        html += f"<th title='{col}'>{col}</th>"
    html += "</tr></thead><tbody>"

    for idx, row in df.iterrows():
        is_excel = (str(row.get("Source", "")) == "Excel")
        tr_cls = "source-excel" if is_excel else ""
        html += f"<tr class='{tr_cls}'>"
        for col in df.columns:
            raw = row[col]
            val = str(raw) if pd.notna(raw) and raw is not None else ""
            cls = ""
            if not is_excel:
                if (idx, col) in ok_cells:
                    cls = "ok-cell"
                elif (idx, col) in error_cells:
                    cls = "err-cell"

            if col == "URL" and val and val not in ("None", ""):
                html += f"<td><a href='{val}' target='_blank' style='color:#63B3ED;font-size:11px'>Ouvrir</a></td>"
            elif col == "Nb Etbs" and not is_excel:
                parts = val.split("/") if "/" in val else [val, "0"]
                try:
                    actif = int(parts[0].strip()) if parts[0].strip().isdigit() else 0
                    ferme = int(parts[1].strip()) if len(parts) > 1 and parts[1].strip().isdigit() else 0
                except Exception:
                    actif, ferme = 0, 0
                badge = ""
                if actif > 0:
                    badge += f'<span style="color:#00C896;font-weight:700">{actif}</span> '
                if ferme > 0:
                    badge += f'<span style="color:#FC8181;font-weight:700">{ferme}</span>'
                html += f"<td>{badge if badge else '-'}</td>"
            elif not val or val in ("None", "nan"):
                html += f"<td class='{cls}' style='color:#4A5568'>-</td>"
            else:
                safe_val = val.replace("\\", "\\\\").replace("`", "'").replace('"', "'")
                js = (f"navigator.clipboard.writeText('{safe_val}');"
                      "this.classList.add('copied');"
                      "setTimeout(()=>this.classList.remove('copied'),900);"
                      "var t=document.getElementById('toast-v6');"
                      "t.style.opacity=1;setTimeout(()=>t.style.opacity=0,1200);")
                html += f'<td class="{cls}" onclick="{js}" title="Copier">{val}</td>'
        html += "</tr>"
    html += "</tbody></table></div>"
    html += "<p style='color:#4A5568;font-size:11px;margin:2px 0'>Cliquer une cellule pour copier. Vert=Concordant, Rouge=Ecart, A=Actif, F=Ferme</p>"
    components.html(html, height=min(110 + len(df) * 36, 380), scrolling=True)


# ?? Interface vocale (WebSpeech API) ?????????????????????????
def render_voice_interface(chat_key: str):
    ck = chat_key.replace("-", "_")
    voice_html = f"""
<div style="margin:8px 0;display:flex;align-items:center;gap:10px;">
<button id="vb_{ck}" onclick="tv_{ck}()"
  style="display:inline-flex;align-items:center;gap:6px;background:#2D3748;border:1px solid #4A5568;
  border-radius:20px;padding:6px 14px;font-size:12px;color:#E2E8F0;cursor:pointer;">
Parler a l IA
</button>
<span id="vs_{ck}" style="font-size:11px;color:#718096;"></span>
</div>
<script>
var rec_{ck}=null,li_{ck}=false;
function tv_{ck}(){{
  var b=document.getElementById('vb_{ck}'),s=document.getElementById('vs_{ck}');
  if(!('webkitSpeechRecognition' in window)&&!('SpeechRecognition' in window)){{
    s.textContent='Navigateur non compatible (utilisez Chrome)';return;}}
  if(li_{ck}){{rec_{ck}.stop();return;}}
  var SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  rec_{ck}=new SR();rec_{ck}.lang='fr-FR';rec_{ck}.interimResults=false;
  rec_{ck}.onstart=function(){{li_{ck}=true;b.textContent='Arreter';s.textContent='Ecoute...';s.style.color='#FF4B4B';}};
  rec_{ck}.onresult=function(e){{
    var t=e.results[0][0].transcript;s.textContent='"'+t+'"';s.style.color='#00C896';
    var inp=parent.document.querySelectorAll('input[data-testid="stChatInputTextInput"]');
    if(inp.length>0){{
      var i=inp[inp.length-1];
      Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set.call(i,t);
      i.dispatchEvent(new Event('input',{{bubbles:true}}));
      i.dispatchEvent(new KeyboardEvent('keydown',{{key:'Enter',bubbles:true}}));
    }}
  }};
  rec_{ck}.onerror=function(e){{s.textContent='Erreur: '+e.error;s.style.color='#FF4B4B';}};
  rec_{ck}.onend=function(){{li_{ck}=false;b.textContent='Parler a l IA';}};
  rec_{ck}.start();
}}
</script>"""
    components.html(voice_html, height=55)


# ?? Fonctions metier ??????????????????????????????????????????
def run_connector(c, siren, raison, timeout=12):
    import asyncio, inspect, threading
    sig = inspect.signature(c.fetch_company)
    wants_raison = len(sig.parameters) > 2
    if asyncio.iscoroutinefunction(c.fetch_company):
        result_holder = [None]
        def run_in_thread():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                coro = c.fetch_company(siren, raison) if wants_raison else c.fetch_company(siren)
                result_holder[0] = loop.run_until_complete(coro)
            finally:
                loop.close()
        t = threading.Thread(target=run_in_thread)
        t.start()
        t.join(timeout=timeout)
        if t.is_alive():
            raise TimeoutError(f"Timeout {timeout}s depasse")
        res = result_holder[0]
        return res.__dict__ if hasattr(res, "__dict__") else res
    else:
        return c.fetch_company(siren, raison) if wants_raison else c.fetch_company(siren)


def _count_etabs(etabs: list) -> str:
    if not etabs: return "0/0"
    actifs = sum(1 for e in etabs if e and (e.get("statut") or "").lower() in ("actif", "ouvert"))
    return f"{actifs}/{len(etabs) - actifs}"


def process_company(excel_row: dict, use_scrapers: bool = False) -> dict:
    siren = excel_row.get("siren")
    raison = excel_row.get("raison_sociale")
    source_results = []
    connectors = get_connectors(use_scrapers)
    with ThreadPoolExecutor(max_workers=4) as executor:
        future_to_conn = {executor.submit(run_connector, c, siren, raison): c for c in connectors}
        for future in as_completed(future_to_conn):
            try:
                res = future.result()
                if isinstance(res, dict):
                    source_results.append(res)
            except Exception as e:
                c = future_to_conn[future]
                err = {"source": getattr(c, "source_name", c.__class__.__name__), "erreur": str(e)}
                if hasattr(c, "empty_result"):
                    try: err = c.empty_result(erreur=str(e))
                    except Exception: pass
                source_results.append(err)
    comparison = compare_company(excel_row, source_results)
    resume_html = generate_summary(comparison, raison or siren or "Entreprise")
    final_dict = {}
    for r in source_results:
        name = r.get("source") or r.get("source_name", "?")
        final_dict[name] = r
    return {"excel_row": excel_row, "source_results": final_dict, "comparison": comparison, "resume": resume_html}


def _clean_adresse(adr):
    if not adr: return None
    adr = str(adr).strip()
    adr = re.sub(r'\s*SIRET\s*:?\s*[\d\s]{11,}\s*$', '', adr, flags=re.I)
    adr = re.sub(r'\s*[\d\s]{11,}\s*$', '', adr)
    return adr.strip() or None


def _format_forme(value):
    if not value: return None
    norm = normalize_forme_juridique(value)
    return norm if norm else str(value).strip().upper()


def _nic(siret_str):
    s = str(siret_str or "").replace(" ", "")
    return s[-5:] if len(s) >= 14 else s


def calculate_human_time(cmp: dict, source_results: dict) -> float:
    """Calcule dynamiquement le temps humain estimé en fonction de la complexité du dossier."""
    time_min = 3.0  # Temps de base minimum (recherche simple sur 2 sites)
    
    fields = cmp.get("fields", {})
    rs = str(fields.get("raison_sociale", {}).get("valeur_excel") or "")
    adr = str(fields.get("adresse_siege", {}).get("valeur_excel") or "")
    
    # Pénalité si le nom ou l'adresse sont longs (plus long à lire et vérifier)
    if len(rs) > 20: time_min += 0.5
    if len(adr) > 30: time_min += 1.0
    
    # Pénalité majeure si des écarts existent (oblige l'humain à creuser la 3e/4e source)
    ecarts_count = sum(1 for f in fields.values() if f.get("verdict") == "A CORRIGER")
    if ecarts_count > 0:
        time_min += ecarts_count * 2.0  # 2 min supplémentaires par conflit à analyser
        
    # Pénalité si de nombreux établissements (beaucoup plus long à vérifier pour l'humain)
    total_etabs = 0
    for r in source_results.values():
        etabs = r.get("etablissements") or []
        if len(etabs) > total_etabs:
            total_etabs = len(etabs)
    
    if total_etabs > 1:
        time_min += 1.0 + (total_etabs * 0.3)
        
    return round(time_min, 1)


# ── Affichage du résultat complet ────────────────────────────
def display_result(res: dict, processing_time: float = 0):
    cmp = res["comparison"]
    verdict = cmp["verdict_global"]
    fields_cmp = cmp.get("fields", {})
    human_time = calculate_human_time(cmp, res["source_results"])
    color_map = {"CORRECTE": "verdict-conforme", "A CORRIGER": "verdict-corriger", "NON TROUVE": "verdict-inconnu"}
    emoji_map = {"CORRECTE": "OK", "A CORRIGER": "ATTENTION", "NON TROUVE": "INCONNU"}
    color_class = color_map.get(verdict, "verdict-inconnu")
    emoji = {"CORRECTE": "OK", "A CORRIGER": "ATTENTION", "NON TROUVE": "INCONNU"}.get(verdict, "?")

    col_h1, col_h2 = st.columns([3, 1])
    with col_h1:
        st.markdown(f"### Verdict : <span class='{color_class}'>{verdict}</span>", unsafe_allow_html=True)
    with col_h2:
        if processing_time > 0:
            agent_min = round(processing_time / 60, 1)
            saved = max(0, round(human_time - agent_min, 1))
            st.markdown(
                f"<div class='metric-card'>Temps humain estimé<br>"
                f"<b style='font-size:15px'>~ {human_time} min</b><br>"
                f"<span style='color:#00C896;font-size:13px'>Économisé : {saved} min</span><br>"
                f"<span style='color:#718096;font-size:10px'>IA : {agent_min} min</span></div>",
                unsafe_allow_html=True)

    st.markdown("<div class='resume-box'>" + res["resume"] + "</div>", unsafe_allow_html=True)

    # Fiche de synthese avant le tableau de comparaison
    LABELS = {"raison_sociale": "Raison Sociale", "siren": "SIREN", "siret_siege": "Code Etbs",
              "forme_juridique": "Forme juridique", "adresse_siege": "Adresse siege", "statut": "Statut"}
    confirmed_count = sum(1 for k in LABELS if fields_cmp.get(k, {}).get("verdict") == "CORRECTE")
    fiche_lines = ""
    for fk, fl in LABELS.items():
        f_data = fields_cmp.get(fk, {})
        fv = f_data.get("verdict", "NON TROUVE")
        val = f_data.get("valeur_excel") or "-"
        ecarts = f_data.get("ecarts", [])
        if fv == "CORRECTE":
            fiche_lines += f'<div class="fiche-field"><span class="fiche-label">{fl}</span><span class="fiche-value-ok">OK {val}</span></div>'
        elif "CORRIGER" in fv:
            fiche_lines += f'<div class="fiche-field"><span class="fiche-label">{fl}</span><span class="fiche-value-ko">ATTENTION {val} ({len(ecarts)} ecart(s))</span></div>'
        else:
            fiche_lines += f'<div class="fiche-field"><span class="fiche-label">{fl}</span><span class="fiche-value-na">Non trouve</span></div>'
            
    with st.expander(f"▶ Fiche Officielle Confirmée — {confirmed_count}/{len(LABELS)} champs validés", expanded=True):
        st.markdown(f'<div class="fiche-confirmee" style="margin: 0; padding: 0.5rem 1rem; border: none; background: transparent;">{fiche_lines}</div>', unsafe_allow_html=True)

    st.markdown("#### Comparaison detaillee")
    FIXED_COLS = ["Source", "Raison Sociale", "SIREN", "Code Etbs", "Forme", "Adresse", "Statut", "Nb Etbs", "URL"]
    COMPARE_MAP = {
        "Raison Sociale": "raison_sociale", "SIREN": "siren", "Code Etbs": "siret_siege",
        "Forme": "forme_juridique", "Adresse": "adresse_siege", "Statut": "statut",
    }
    excel = res["excel_row"]
    sources_order = ["Infogreffe", "Pappers", "INSEE", "INPI", "entreprises.gouv.fr", "data.gouv.fr"]
    src_dict = res["source_results"]

    table_data = [{"Source": "Excel", "Raison Sociale": excel.get("raison_sociale"), "SIREN": excel.get("siren"),
                   "Code Etbs": _nic(excel.get("siret")), "Forme": _format_forme(excel.get("forme_juridique")),
                   "Adresse": _clean_adresse(excel.get("adresse")), "Statut": excel.get("statut"),
                   "Nb Etbs": "-", "URL": None}]

    for src in sources_order:
        s = src_dict.get(src, {})
        etabs = s.get("etablissements") or []
        table_data.append({"Source": src, "Raison Sociale": s.get("raison_sociale"), "SIREN": s.get("siren"),
                            "Code Etbs": _nic(s.get("siret_siege")), "Forme": _format_forme(s.get("forme_juridique")),
                            "Adresse": _clean_adresse(s.get("adresse_siege")), "Statut": s.get("statut"),
                            "Nb Etbs": _count_etabs(etabs), "URL": s.get("url_source")})

    df = pd.DataFrame(table_data, columns=FIXED_COLS)
    ok_cells, error_cells = {}, {}
    for idx, row_data in enumerate(table_data):
        if row_data["Source"] == "Excel": continue
        for col_name, field_key in COMPARE_MAP.items():
            if field_key in fields_cmp:
                ecarts = fields_cmp[field_key].get("ecarts", [])
                if any(e.startswith(row_data["Source"] + " :") for e in ecarts):
                    error_cells[(idx, col_name)] = True
                elif fields_cmp[field_key].get("confirmations", 0) > 0 and row_data.get(col_name):
                    ok_cells[(idx, col_name)] = True
    render_comparison_table(df, ok_cells, error_cells)

    # Etablissements
    st.markdown("<br>#### Etablissements detectes", unsafe_allow_html=True)
    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1: etab_statut_filter = st.radio("Statut :", ["Tous", "Actifs", "Fermes"], horizontal=True, key="esf_v6")
    with col_f2: etab_type_filter = st.radio("Type :", ["Tous", "Principal", "Secondaire"], horizontal=True, key="etf_v6")
    with col_f3: etab_source_filter = st.selectbox("Source :", ["Toutes"] + sources_order, key="esrc_v6")

    etabs_data = []
    for src in sources_order:
        s_data = src_dict.get(src, {})
        for et in (s_data.get("etablissements") or []):
            if et is None: continue
            st_val = (et.get("statut") or "").lower()
            is_siege = et.get("est_siege") or (et.get("type") or "").lower() == "principal"
            t_str = "Principal" if is_siege else "Secondaire"
            if etab_statut_filter == "Actifs" and st_val not in ("actif", "ouvert"): continue
            if etab_statut_filter == "Fermes" and st_val in ("actif", "ouvert"): continue
            if etab_type_filter != "Tous" and t_str != etab_type_filter: continue
            if etab_source_filter != "Toutes" and src != etab_source_filter: continue
            siret_full = str(et.get("siret") or "").replace(" ", "")
            etabs_data.append({"Source": src,
                "SIREN": siret_full[:9] if len(siret_full) >= 14 else siret_full,
                "Code Etbs": siret_full[-5:] if len(siret_full) >= 14 else "",
                "Adresse": et.get("adresse"), "Type": t_str,
                "Statut": "Actif" if st_val in ("actif", "ouvert") else "Ferme",
                "Date Fermeture": et.get("date_fermeture") or ""})
    if etabs_data:
        st.dataframe(pd.DataFrame(etabs_data), use_container_width=True, hide_index=True, height=200)
    else:
        st.info("Aucun etablissement ne correspond aux filtres.")


# ?? Chat ?????????????????????????????????????????????????????
def render_chat_interface(result_key: str, tab_suffix: str = ""):
    if result_key not in st.session_state:
        st.info("Effectuez d abord une recherche.")
        return
    current_res = st.session_state[result_key]
    current_id = current_res["excel_row"].get("siren") or current_res["excel_row"].get("raison_sociale") or "inconnu"
    chat_key = f"chat_{result_key}{tab_suffix}"
    if st.session_state.get(f"{chat_key}_id") != current_id:
        st.session_state[chat_key] = []
        st.session_state[f"{chat_key}_id"] = current_id
    for msg in st.session_state.get(chat_key, []):
        st.chat_message(msg["role"]).write(msg["content"])
    render_voice_interface(chat_key)
    if prompt := st.chat_input("Votre question sur ce dossier...", key=f"{chat_key}_input"):
        st.chat_message("user").write(prompt)
        st.session_state.setdefault(chat_key, []).append({"role": "user", "content": prompt})
        with st.spinner("Reflexion de l IA..."):
            response = chat_about_company(prompt, current_res, st.session_state[chat_key])
        st.chat_message("assistant").write(response)
        st.session_state[chat_key].append({"role": "assistant", "content": response})


# ??????????????????????????????????????????????????????????????
#  INTERFACE PRINCIPALE
# ??????????????????????????????????????????????????????????????
st.markdown("""
<div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin-bottom:4px">
    <h1 style="margin:0;font-size:22px">Agent IA V06 - Audit et Corroboration d Entreprises</h1>
</div>
<div class="ia-badge">Moteur IA Actif - 4 a 6 sources officielles - Analyse semantique</div>
""", unsafe_allow_html=True)

tab1, tab2, tab3 = st.tabs(["Recherche Unitaire", "Traitement en Lot (Excel)", "Assistant IA"])

# ?????????????????????????????????????????????????????????????
#  ONGLET 1
# ?????????????????????????????????????????????????????????????
with tab1:
    st.markdown("<div class='card'>", unsafe_allow_html=True)
    col1, col2, col3 = st.columns([2, 2, 1])
    with col1:
        search_siren = st.text_input("N SIREN (9 chiffres)", placeholder="ex: 775733835")
        search_raison = st.text_input("Raison Sociale", placeholder="ex: TOTAL SE")
    with col2:
        free_text = st.text_area("Coller un texte libre (Kbis, fiche...)", height=88,
                                 help="L IA extraira automatiquement SIREN, adresse, forme...")
    with col3:
        st.markdown("<br>", unsafe_allow_html=True)
        use_scrapers = st.toggle("Activer Infogreffe/Pappers", value=False,
                                 help="Lent (scraping) - necessite cle 2Captcha")
        launch_btn = st.button("Lancer la verification", type="primary", use_container_width=True)
    st.markdown("</div>", unsafe_allow_html=True)

    if launch_btn:
        excel_row = {"siren": search_siren.strip() if search_siren else None,
                     "raison_sociale": search_raison.strip() if search_raison else None}
        if free_text.strip():
            with st.spinner("Extraction IA du texte..."):
                extracted = extract_from_free_text(free_text)
                for k in ("siren", "raison_sociale", "siret", "forme_juridique", "adresse", "statut"):
                    if extracted.get(k): excel_row[k] = extracted[k]
                with st.expander("Donnees extraites par l IA"):
                    st.json({k: v for k, v in extracted.items() if k != "_llm_source" and v})
        if not excel_row.get("siren") and not excel_row.get("raison_sociale"):
            st.error("Veuillez saisir un SIREN, une Raison Sociale, ou coller un texte.")
        else:
            with st.spinner("Interrogation des sources..."):
                try:
                    t0 = time.time()
                    result = process_company(excel_row, use_scrapers=use_scrapers)
                    st.session_state["last_single_result"] = result
                    st.session_state["last_single_time"] = time.time() - t0
                except Exception as e:
                    st.error(f"Erreur lors du traitement : {e}")

    if "last_single_result" in st.session_state:
        st.markdown("<hr>", unsafe_allow_html=True)
        try:
            display_result(st.session_state["last_single_result"], st.session_state.get("last_single_time", 0))
        except Exception as e:
            st.error(f"Erreur affichage : {e}")
        if st.button("Telecharger rapport Excel"):
            try:
                fd, path = tempfile.mkstemp(suffix=".xlsx")
                os.close(fd)
                export_to_excel([st.session_state["last_single_result"]], path, "Unitaire")
                with open(path, "rb") as f:
                    st.download_button("Telecharger", f, file_name="Rapport_Audit_Unitaire.xlsx",
                                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
            except Exception as e:
                st.error(f"Erreur export : {e}")
        st.markdown("<hr>", unsafe_allow_html=True)
        st.subheader("Assistant IA - Dossier en cours")
        render_chat_interface("last_single_result", "_tab1")


# ?????????????????????????????????????????????????????????????
#  ONGLET 2
# ?????????????????????????????????????????????????????????????
with tab2:
    st.markdown("<div class='card'>", unsafe_allow_html=True)
    st.subheader("Analyse en masse depuis un fichier Excel")
    st.caption(f"Limite : {MAX_BATCH_SIZE} lignes par traitement.")
    uploaded_file = st.file_uploader("Selectionnez votre fichier FRS (Excel)", type=["xlsx"])
    if uploaded_file is not None:
        try:
            df = pd.read_excel(uploaded_file, nrows=MAX_BATCH_SIZE + 10)
            if len(df) > MAX_BATCH_SIZE:
                st.warning(f"{len(df)} lignes - seules les {MAX_BATCH_SIZE} premieres seront traitees.")
                df = df.head(MAX_BATCH_SIZE)
            col_siren = next((c for c in df.columns if "siren" in c.lower()), None)
            col_rs = next((c for c in df.columns if "soci" in c.lower() or "raison" in c.lower()), None)
            if not col_siren and not col_rs:
                st.error("Impossible de trouver une colonne SIREN ou Societe.")
            else:
                st.dataframe(df.head(5), hide_index=True)
                if "batch_results" not in st.session_state: st.session_state["batch_results"] = []
                if "batch_running" not in st.session_state: st.session_state["batch_running"] = False
                c1, c2 = st.columns([1, 4])
                with c1:
                    if st.button("Lancer le lot", type="primary", disabled=st.session_state["batch_running"]):
                        st.session_state.update({"batch_running": True, "batch_results": [], "batch_start_time": time.time()})
                        st.rerun()
                with c2:
                    if st.session_state["batch_running"] and st.button("Annuler"):
                        st.session_state["batch_running"] = False
                        st.warning("Annule.")
                        st.rerun()
                if st.session_state["batch_running"]:
                    with st.status("Traitement en cours...", expanded=True) as status:
                        pb = st.progress(0)
                        stxt = st.empty()
                        for idx, row in df.iterrows():
                            if not st.session_state.get("batch_running"): break
                            pb.progress(idx / len(df))
                            try:
                                sv = str(row[col_siren]).strip().rstrip(".0") if col_siren and pd.notna(row[col_siren]) else None
                                rv = str(row[col_rs]).strip() if col_rs and pd.notna(row[col_rs]) else None
                                stxt.write(f"{idx+1}/{len(df)} : {rv or sv}")
                                er = {"raison_sociale": rv, "siren": sv, "siret": None,
                                      "adresse": str(row.get("Adresse","")) if "Adresse" in df.columns and pd.notna(row.get("Adresse")) else None,
                                      "forme_juridique": str(row.get("Forme legale","")) if "Forme legale" in df.columns else None}
                                if idx > 0: time.sleep(1.2)
                                st.session_state["batch_results"].append(process_company(er))
                            except Exception as e:
                                stxt.write(f"Erreur ligne {idx+1} : {e}")
                        pb.progress(1.0)
                        status.update(label="Termine !", state="complete", expanded=False)
                        st.session_state.update({"batch_running": False, "batch_end_time": time.time()})
                        st.rerun()
                if st.session_state.get("batch_results"):
                    nb = len(st.session_state["batch_results"])
                    t_taken = st.session_state.get("batch_end_time", time.time()) - st.session_state.get("batch_start_time", time.time())
                    
                    total_h = sum(calculate_human_time(r["comparison"], r["source_results"]) for r in st.session_state["batch_results"])
                    total_a = round(t_taken / 60, 1)
                    saved = round(total_h - total_a, 1)
                    st.success(f"{nb} dossiers traites en {round(t_taken,1)}s - Economisé : {saved} min (base : {total_h} min humain au total)", unsafe_allow_html=True)
                    try:
                        fd, path = tempfile.mkstemp(suffix=".xlsx")
                        os.close(fd)
                        export_to_excel(st.session_state["batch_results"], path, "Lot")
                        with open(path, "rb") as f:
                            st.download_button("Telecharger audit Excel", f,
                                               file_name=f"Audit_Lot_{time.strftime('%Y%m%d_%H%M')}.xlsx",
                                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")
                    except Exception as e:
                        st.error(f"Export erreur : {e}")
                    apercu = [{"Societe": r["excel_row"]["raison_sociale"], "SIREN": r["excel_row"]["siren"],
                               "Verdict": r["comparison"]["verdict_global"], "Commentaire": r["comparison"]["commentaire"]}
                              for r in st.session_state["batch_results"]]
                    st.dataframe(pd.DataFrame(apercu), use_container_width=True, hide_index=True)
        except Exception as e:
            st.error(f"Erreur lecture fichier : {e}")
    st.markdown("</div>", unsafe_allow_html=True)


# ?????????????????????????????????????????????????????????????
#  ONGLET 3
# ?????????????????????????????????????????????????????????????
with tab3:
    st.markdown("<div class='card'>", unsafe_allow_html=True)
    st.subheader("Assistant IA - Dialogue sur les dossiers")
    has_single = "last_single_result" in st.session_state
    has_batch = bool(st.session_state.get("batch_results"))
    if not has_single and not has_batch:
        st.info("Effectuez d abord une recherche dans l onglet Recherche Unitaire ou Traitement en Lot.")
    else:
        choix = "Derniere recherche unitaire"
        if has_single and has_batch:
            choix = st.radio("Dossier a questionner :", ["Derniere recherche unitaire", "Dernier lot traite"], horizontal=True)
        if choix == "Dernier lot traite" and has_batch:
            st.session_state["chat_batch_result"] = st.session_state["batch_results"][-1]
            render_chat_interface("chat_batch_result", "_tab3")
        else:
            render_chat_interface("last_single_result", "_tab3")
    st.markdown("</div>", unsafe_allow_html=True)

st.markdown("<div class='footer'>Agent IA Audit - V06 | Evoriel 2026</div>", unsafe_allow_html=True)

