# ══════════════════════════════════════════════════════════════
#  Agent IA Audit V20 — Evoriel FRS
#  100% automatique : 6 sources en parallèle, zéro CAPTCHA
# ══════════════════════════════════════════════════════════════

import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import time, re, tempfile, json, os
from concurrent.futures import ThreadPoolExecutor, as_completed

from core.llm_helper import extract_from_free_text, generate_summary, chat_about_company
from core.comparator import compare_company
from core.normalizer import normalize_forme_juridique, normalize_statut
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

SOURCE_NAMES_CLEAN = ["Infogreffe", "Pappers", "INSEE", "INPI", "entreprises.gouv.fr", "data.gouv.fr"]

# ── Session state ───────────────────────────────────────────
if "validation_status" not in st.session_state:
    st.session_state.validation_status = {}

st.set_page_config(
    page_title="Agent Audit V20",
    page_icon="🏢",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── CSS ─────────────────────────────────────────────────────
st.markdown("""
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>
    * { font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif !important; }
    [data-testid="collapsedControl"] { display: none !important; }
    section[data-testid="stSidebar"] { display: none !important; }
    header[data-testid="stHeader"] { display: none; }

    .verdict-conforme { color: #00C896; font-weight: 700; }
    .verdict-corriger { color: #FFB347; font-weight: 700; }
    .verdict-inconnu  { color: #FF4B4B; font-weight: 700; }

    .card { background-color: #1A1F2E; padding: 1rem 1.25rem; border-radius: 10px; border: 1px solid #2D3748; margin-bottom: 0.75rem; }
    .card h3, .card h4 { margin-top: 0; margin-bottom: 0.4rem; }
    .fiche-card { background-color: #1A1F2E; border: 1px solid #2D3748; border-radius: 10px; padding: 0.8rem 1.25rem; margin: 0.5rem 0; }
    .resume-box { background-color: #1A1F2E; border: 1px solid #2D3748; border-radius: 10px; padding: 8px 14px; font-size: 13px; line-height: 1.5; margin-bottom: 0.6rem; }
    .metric-card { background: linear-gradient(135deg, #1A2744, #1e3a5f); padding: 0.6rem 1rem; border-radius: 10px; text-align: center; border-left: 4px solid #00C896; font-size: 13px; }
    .ia-badge { display: inline-flex; align-items: center; gap: 6px; background: linear-gradient(135deg, #2D3748, #4A5568); padding: 4px 14px; border-radius: 20px; font-size: 13px; color: #E2E8F0; border: 1px solid #5A67D8; margin-bottom: 0.4rem; }
    .source-status { display: inline-flex; align-items: center; gap: 4px; padding: 2px 10px; border-radius: 12px; font-size: 11px; font-weight: 600; }
    .source-ok { background: rgba(0,200,150,0.15); color: #00C896; }
    .source-err { background: rgba(255,75,75,0.15); color: #FF4B4B; }
    .source-warn { background: rgba(255,179,71,0.15); color: #FFB347; }

    .fiche-row { display: flex; align-items: flex-start; gap: 10px; margin: 4px 0; font-size: 13px; line-height: 1.5; }
    .fiche-icon { width: 22px; flex-shrink: 0; text-align: center; }
    .fiche-label { color: #A0AEC0; white-space: nowrap; }
    .fiche-val-ok { color: #00C896; font-weight: 600; }
    .fiche-val-warn { color: #FFB347; font-weight: 600; }
    .fiche-val-err { color: #FF4B4B; font-weight: 600; }
    .statut-val-actif { color: #00C896 !important; }
    .statut-val-ferme { color: #FF4B4B !important; }
    .fiche-detail { color: #CBD5E0; font-size: 12px; }
    .ecart-val { color: #FFB347; font-weight: 700; }

    .table-wrapper { max-height: 280px; overflow: auto; border-radius: 8px; border: 1px solid #2D3748; margin-bottom: 0.4rem; }
    .table-wrapper::-webkit-scrollbar { width: 5px; height: 5px; }
    .table-wrapper::-webkit-scrollbar-track { background: #1A202C; }
    .table-wrapper::-webkit-scrollbar-thumb { background: #4A5568; border-radius: 4px; }
    .cmp-table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 12px; color: #E2E8F0; background-color: #1A202C; table-layout: auto; }
    .cmp-table thead { position: sticky; top: 0; z-index: 10; }
    .cmp-table th { background-color: #2D3748; padding: 6px 8px; text-align: left; border-bottom: 2px solid #4A5568; font-weight: 600; font-size: 12px; white-space: nowrap; }
    .cmp-table td { padding: 5px 8px; border-bottom: 1px solid #1A1F2E; font-size: 12px; cursor: copy; word-break: break-word; transition: background 0.15s; }
    .cmp-table tr:hover td { background-color: #2A3342; }
    .cmp-table td.ok-val { color: #00C896; background-color: rgba(0,200,150,0.06); }
    .cmp-table td.err-val { color: #FFB347; background-color: rgba(255,179,71,0.06); }
    .cmp-table td.err-val-bold { color: #FF6B35; background-color: rgba(255,107,53,0.15); font-weight: 700; }
    .cmp-table td.na-val { color: #A0AEC0; }
    .cmp-table td.statut-actif { color: #00C896; font-weight: 600; }
    .cmp-table td.statut-ferme { color: #FF4B4B; font-weight: 600; }
    .cmp-table td.copied { background-color: rgba(99,179,237,0.15) !important; color: #63B3ED; font-weight: 600; }
    .cmp-table td.code-et { font-weight: 700; color: #E2E8F0; letter-spacing: 0.5px; }
    .source-excel td { background-color: rgba(43,108,176,0.15); font-weight: 600; border-left: 3px solid #63B3ED; }
    .nb-etabs span { font-weight: 600; }
    .nb-etabs .nb-actifs { color: #00C896; }
    .nb-etabs .nb-fermes { color: #FF4B4B; }
    .copy-toast { position: fixed; top: 14px; right: 14px; background: #2D3748; color: #63B3ED; padding: 7px 16px; border-radius: 6px; font-size: 12px; font-weight: 600; border: 1px solid #63B3ED; opacity: 0; pointer-events: none; z-index: 9999; transition: opacity 0.2s; }
    .url-link { color: #63B3ED; text-decoration: none; font-size: 12px; }
    .url-link:hover { text-decoration: underline; }

    .stDataFrame table { font-size: 12px !important; }
    .stDataFrame th { font-weight: 600 !important; }
    .stDataFrame thead tr th { position: sticky !important; top: 0 !important; z-index: 10 !important; background-color: #2D3748 !important; }

    .footer { text-align: center; color: #A0AEC0; font-size: 12px; padding: 12px 0 6px; border-top: 1px solid #2D3748; margin-top: 20px; }
    .block-container { padding-top: 0.8rem !important; padding-bottom: 0.8rem !important; }
    div.stButton button { font-size: 13px !important; background-color: #2D3748 !important; color: #F7FAFC !important; border: 1px solid #5A67D8 !important; }
    div.stButton button:hover { background-color: #4A5568 !important; border-color: #63B3ED !important; }
    div.stButton button p, div.stButton button span { color: #F7FAFC !important; }

    body, .stApp, .main, .block-container { color: #F7FAFC !important; }
    p, li, div, span, label, .stMarkdown { color: #F7FAFC; }
    input, textarea { color: #F7FAFC !important; background-color: #1A202C !important; }
    hr { border-color: #4A5568 !important; margin-top: 16px !important; margin-bottom: 16px !important; }
    .stProgress > div > div > div > div { background-color: #00C896 !important; }

    div[data-testid="stTabs"] button { color: #A0AEC0 !important; border-bottom: 2px solid transparent !important; }
    div[data-testid="stTabs"] button[aria-selected="true"] { color: #F7FAFC !important; border-bottom: 2px solid #63B3ED !important; }
    div[data-testid="stFileUploader"] { border: 1px dashed #4A5568 !important; border-radius: 8px !important; }

    .voice-btn { display: inline-flex; align-items: center; gap: 4px; background: #2D3748; border: 1px solid #4A5568; border-radius: 20px; padding: 5px 14px; font-size: 12px; color: #E2E8F0; cursor: pointer; transition: all 0.2s; }
    .voice-btn:hover { background: #4A5568; border-color: #5A67D8; }
    .voice-btn-listening { border-color: #FF4B4B; color: #FF4B4B; }
</style>
""", unsafe_allow_html=True)


# ══════════════════════════════════════════════════════════════
#  HELPERS
# ══════════════════════════════════════════════════════════════

import importlib
from connectors import base, pappers, insee, inpi, entreprises_gouv, data_gouv, infogreffe

# @st.cache_resource (Temporarily removed to force module reload)
def get_all_connectors():
    """Tous les connecteurs — 100% automatiques, zéro CAPTCHA."""
    importlib.reload(base)
    importlib.reload(pappers)
    importlib.reload(insee)
    importlib.reload(inpi)
    importlib.reload(entreprises_gouv)
    importlib.reload(data_gouv)
    importlib.reload(infogreffe)
    
    return [
        infogreffe.InfogreffeConnector(),
        pappers.PappersConnector(),
        insee.INSEEConnector(),
        inpi.INPIConnector(),
        entreprises_gouv.EntreprisesGouvConnector(),
        data_gouv.DataGouvConnector(),
    ]


def run_connector(c, siren, raison, timeout=15):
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
            raise TimeoutError(f"Timeout {timeout}s dépassé")
        res = result_holder[0]
        return res.__dict__ if hasattr(res, "__dict__") else res
    else:
        return c.fetch_company(siren, raison) if wants_raison else c.fetch_company(siren)


def _format_nb_etabs(s_data: dict) -> str:
    etabs = s_data.get("etablissements") or []
    nb_total = s_data.get("nb_etablissements")
    nb_ouverts = s_data.get("nb_etablissements_ouverts")
    
    if nb_total is not None:
        if nb_ouverts is not None:
            fermes = max(0, int(nb_total) - int(nb_ouverts))
            return f"{nb_ouverts}|{fermes}"
        elif etabs and int(nb_total) >= len(etabs):
            actifs = sum(1 for e in etabs if e and (e.get("statut") or "").lower() in ("actif", "ouvert"))
            return f"{actifs}|{max(0, int(nb_total) - actifs)}"
        else:
            return f"?|{nb_total}"
            
    if not etabs: return "0|0"
    actifs = sum(1 for e in etabs if e and (e.get("statut") or "").lower() in ("actif", "ouvert"))
    return f"{actifs}|{len(etabs) - actifs}"

def _fallback_url(src: str, siren: str) -> str:
    if not siren: return None
    s = str(siren).strip()
    urls = {
        "Pappers": f"https://www.pappers.fr/entreprise/{s}",
        "Infogreffe": f"https://www.infogreffe.fr/entreprise-societe/{s}",
        "INSEE": f"https://avis-situation-sirene.insee.fr/avisDesituation/pdf/avis?siren={s}",
        "INPI": f"https://data.inpi.fr/entreprises/{s}",
        "entreprises.gouv.fr": f"https://annuaire-entreprises.data.gouv.fr/entreprise/{s}",
        "data.gouv.fr": f"https://annuaire-entreprises.data.gouv.fr/entreprise/{s}",
    }
    return urls.get(src)


def process_company(excel_row: dict) -> dict:
    siren = excel_row.get("siren")
    raison = excel_row.get("raison_sociale")
    source_results = []
    connectors = get_all_connectors()
    with ThreadPoolExecutor(max_workers=6) as executor:
        future_to_conn = {executor.submit(run_connector, c, siren, raison, 15): c for c in connectors}
        for future in as_completed(future_to_conn):
            try:
                res = future.result()
                if isinstance(res, dict):
                    source_results.append(res)
            except Exception as e:
                c = future_to_conn[future]
                src = getattr(c, 'SOURCE_NAME', c.__class__.__name__.replace('Connector', ''))
                err = {"source": src, "erreur": str(e)}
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
    return adr.strip() or None

def _format_forme(value):
    if not value: return None
    norm = normalize_forme_juridique(value)
    return norm if norm else str(value).strip().upper()

def _nic(siret_str):
    if not siret_str: return None
    if isinstance(siret_str, float):
        s = str(int(siret_str)).replace(" ", "")
    else:
        s = str(siret_str).replace(" ", "").replace(",", ".")
        s = s.split(".")[0]
    if len(s) >= 14: return s[-5:]
    return s

def _get_nic(source_dict: dict, excel_siret: str = None) -> str | None:
    nic = _nic(source_dict.get("siret_siege"))
    if nic: return nic
    etabs = source_dict.get("etablissements") or []
    for e in etabs:
        nic = _nic(e.get("siret"))
        if nic: return nic
    return _nic(excel_siret)


def _sources_match_on_key(src_dict: dict, key: str, sources: list) -> bool:
    vals = []
    for s in sources:
        data = src_dict.get(s, {})
        v = data.get(key)
        if v: vals.append(str(v).strip().lower())
    if len(vals) < 2: return False
    from itertools import combinations
    from rapidfuzz import fuzz
    for a, b in combinations(vals, 2):
        if fuzz.token_sort_ratio(a, b) >= 85: return True
    return False


def calculate_human_time(comparison: dict, source_results: dict) -> float:
    base = 3.0
    fields = comparison.get("fields", {})
    rs = str(fields.get("raison_sociale", {}).get("valeur_excel") or "")
    adr = str(fields.get("adresse_siege", {}).get("valeur_excel") or "")
    if len(rs) > 25: base += 0.5
    if len(adr) > 40: base += 1.0
    ecarts_count = sum(1 for f in fields.values() if f.get("verdict") == "À CORRIGER")
    if ecarts_count > 0: base += ecarts_count * 1.5
    total_etabs = 0
    for r in source_results.values():
        etabs = r.get("etablissements") or []
        if len(etabs) > total_etabs: total_etabs = len(etabs)
    if total_etabs > 1: base += 1.0 + (total_etabs * 0.2)
    return round(base, 1)


def _highlight_ecart(e: str) -> str:
    return re.sub(r'«([^»]+)»', r'<strong class="ecart-val">«\1»</strong>', e)


# ══════════════════════════════════════════════════════════════
#  RENDER FUNCTIONS
# ══════════════════════════════════════════════════════════════

def render_comparison_table(df, ok_set: set = None, err_set: set = None):
    if ok_set is None: ok_set = set()
    if err_set is None: err_set = set()
    html = """<style>
    *{font-family:'Inter',-apple-system,BlinkMacSystemFont,sans-serif !important;}
    body{margin:0;padding:0;background:#1A202C;}
    .table-wrapper{max-height:280px;overflow:auto;border-radius:8px;border:1px solid #2D3748;}
    .table-wrapper::-webkit-scrollbar{width:5px;height:5px;}
    .table-wrapper::-webkit-scrollbar-track{background:#1A202C;}
    .table-wrapper::-webkit-scrollbar-thumb{background:#4A5568;border-radius:4px;}
    .cmp-table{width:100%;border-collapse:separate;border-spacing:0;font-size:12px;color:#E2E8F0;background-color:#1A202C;}
    .cmp-table thead{position:sticky;top:0;z-index:10;}
    .cmp-table th{background-color:#2D3748;padding:6px 8px;text-align:left;border-bottom:2px solid #4A5568;font-weight:600;white-space:nowrap;}
    .cmp-table td{padding:5px 8px;border-bottom:1px solid #1A1F2E;cursor:copy;word-break:break-word;}
    .cmp-table tr:hover td{background-color:#2A3342;}
    .cmp-table td.ok-val{color:#00C896;background-color:rgba(0,200,150,0.06);}
    .cmp-table td.err-val{color:#FFB347;background-color:rgba(255,179,71,0.06);}
    .cmp-table td.err-val-bold{color:#FF6B35;background-color:rgba(255,107,53,0.15);font-weight:700;}
    .cmp-table td.na-val{color:#A0AEC0;}
    .cmp-table td.statut-actif{color:#00C896;font-weight:600;}
    .cmp-table td.statut-ferme{color:#FF4B4B;font-weight:600;}
    .cmp-table td.copied{background-color:rgba(99,179,237,0.15)!important;color:#63B3ED;font-weight:600;}
    .cmp-table td.code-et{font-weight:700;letter-spacing:0.5px;}
    .source-excel td{background-color:rgba(43,108,176,0.15);font-weight:600;border-left:3px solid #63B3ED;}
    .nb-etabs span{font-weight:600;} .nb-etabs .nb-actifs{color:#00C896;} .nb-etabs .nb-fermes{color:#FF4B4B;}
    .copy-toast{position:fixed;top:14px;right:14px;background:#2D3748;color:#63B3ED;padding:7px 16px;border-radius:6px;font-size:12px;font-weight:600;border:1px solid #63B3ED;opacity:0;pointer-events:none;z-index:9999;transition:opacity 0.2s;}
    .url-link{color:#63B3ED;text-decoration:none;} .url-link:hover{text-decoration:underline;}
    </style>"""
    html += '<div id="toast-v20" class="copy-toast">Copié</div><div class="table-wrapper"><table class="cmp-table"><thead><tr>'
    for col in df.columns:
        html += f"<th>{col}</th>"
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
                if (idx, col) in ok_set: cls = "ok-val"
                elif (idx, col) in err_set: cls = "err-val-bold" if col == "Adresse" else "err-val"
            if not val or val in ("None", "nan"):
                html += "<td class='na-val'>-</td>"
            elif col == "Code Et." and val:
                html += f"<td class='code-et'>{val}</td>"
            elif col == "URL" and val and val not in ("None", ""):
                html += f"<td><a href='{val}' target='_blank' class='url-link'>Ouvrir ↗</a></td>"
            elif col == "Statut":
                sv = val.lower().strip()
                scl = "statut-actif" if sv == "actif" else ("statut-ferme" if sv in ("fermé", "cessé") else "")
                safe = val.replace("\\", "\\\\").replace("`", "'").replace('"', "'")
                js = f"navigator.clipboard.writeText('{safe}');this.classList.add('copied');setTimeout(()=>this.classList.remove('copied'),800);var t=document.getElementById('toast-v20');t.style.opacity=1;setTimeout(()=>t.style.opacity=0,1000);"
                html += f'<td class="{scl}" onclick="{js}" title="Copier">{val}</td>'
            elif col == "Nb Etbs" and "|" in val:
                parts = val.split("|", 1)
                safe = val.replace("\\", "\\\\").replace("`", "'").replace('"', "'")
                js = f"navigator.clipboard.writeText('{safe}');this.classList.add('copied');setTimeout(()=>this.classList.remove('copied'),800);var t=document.getElementById('toast-v20');t.style.opacity=1;setTimeout(()=>t.style.opacity=0,1000);"
                html += f'<td class="nb-etabs" onclick="{js}" title="Copier"><span class="nb-actifs">{parts[0]}</span> | <span class="nb-fermes">{parts[1] if len(parts) > 1 else "0"}</span></td>'
            else:
                safe = val.replace("\\", "\\\\").replace("`", "'").replace('"', "'")
                js = f"navigator.clipboard.writeText('{safe}');this.classList.add('copied');setTimeout(()=>this.classList.remove('copied'),800);var t=document.getElementById('toast-v20');t.style.opacity=1;setTimeout(()=>t.style.opacity=0,1000);"
                html += f'<td class="{cls}" onclick="{js}" title="Copier">{val}</td>'
        html += "</tr>"
    html += "</tbody></table></div>"
    html += "<p style='color:#A0AEC0;font-size:12px;margin:2px 0'>Cliquez sur une cellule pour copier</p>"
    components.html(html, height=min(100 + len(df) * 36, 360), scrolling=True)


def render_voice_interface(chat_key: str):
    """Voice dictation that sends transcribed text via query params to Streamlit."""
    ck = chat_key.replace("-", "_")

    voice_html = f"""
<style>
*{{font-family:'Inter',-apple-system,BlinkMacSystemFont,sans-serif !important;}}
body{{margin:0;padding:0;background:transparent;}}
.voice-container{{display:flex;align-items:center;gap:8px;margin:4px 0;flex-wrap:wrap;}}
.voice-btn{{display:inline-flex;align-items:center;gap:4px;background:#2D3748;border:1px solid #4A5568;border-radius:20px;padding:5px 14px;font-size:12px;color:#E2E8F0;cursor:pointer;transition:all 0.2s;white-space:nowrap;}}
.voice-btn:hover{{background:#4A5568;border-color:#5A67D8;}}
.voice-btn-listening{{border-color:#FF4B4B;color:#FF4B4B;animation:pulse 1.2s infinite;}}
@keyframes pulse{{0%,100%{{opacity:1;}}50%{{opacity:0.5;}}}}
.voice-status{{font-size:12px;color:#A0AEC0;}}
</style>
<div class="voice-container">
  <button id="vb_{ck}" onclick="tv_{ck}()" class="voice-btn">🎙 Dicter</button>
  <span id="vs_{ck}" class="voice-status">✓ Le texte dicté apparaîtra directement dans le champ</span>
</div>
<script>
var rec_{ck}=null,li_{ck}=false;
function tv_{ck}(){{
  var b=document.getElementById('vb_{ck}'),s=document.getElementById('vs_{ck}');
  if(!('webkitSpeechRecognition' in window)&&!('SpeechRecognition' in window)){{s.textContent='⚠ Chrome requis';return;}}
  if(li_{ck}){{rec_{ck}.stop();return;}}
  var SR=window.SpeechRecognition||window.webkitSpeechRecognition;
  rec_{ck}=new SR();rec_{ck}.lang='fr-FR';rec_{ck}.interimResults=false;rec_{ck}.continuous=false;
  rec_{ck}.onstart=function(){{li_{ck}=true;b.innerHTML='⏹ Arrêter';b.classList.add('voice-btn-listening');s.textContent='🔴 Écoute en cours...';s.style.color='#FF4B4B';}};
  rec_{ck}.onresult=function(e){{
    var t=e.results[0][0].transcript;
    s.textContent='✓ Transcrit ! Envoi en cours...';s.style.color='#00C896';
    b.innerHTML='🎙 Dicter';b.classList.remove('voice-btn-listening');
    // Send transcribed text to Streamlit via query params (triggers rerun)
    var url = new URL(window.parent.location.href);
    url.searchParams.set('voice_text', t);
    window.parent.history.pushState({{}}, '', url.toString());
    // Trigger Streamlit rerun by dispatching a popstate event
    window.parent.dispatchEvent(new window.parent.Event('popstate'));
    // Also try injecting directly into the chat_input textarea as a visual aid
    var doc = window.parent.document;
    var target = doc.querySelector('textarea[data-testid="stChatInputTextArea"]');
    if(!target){{
      var areas = doc.querySelectorAll('textarea');
      for(var i=areas.length-1;i>=0;i--){{
        var ph = areas[i].getAttribute('placeholder') || '';
        if(ph.indexOf('question')!==-1){{target=areas[i];break;}}
      }}
    }}
    if(target){{
      var nativeSetter = Object.getOwnPropertyDescriptor(window.parent.HTMLTextAreaElement.prototype, 'value').set;
      nativeSetter.call(target, t);
      target.dispatchEvent(new window.parent.Event('input', {{ bubbles: true }}));
      target.dispatchEvent(new window.parent.Event('change', {{ bubbles: true }}));
      target.focus();
      s.textContent='✓ Texte injecté — modifiez puis appuyez Entrée';
    }} else {{
      // Fallback: copy to clipboard
      navigator.clipboard.writeText(t);
      s.textContent='✓ Copié dans le presse-papier (Ctrl+V pour coller)';
    }}
  }};
  rec_{ck}.onerror=function(e){{s.textContent='Erreur: '+e.error;s.style.color='#FF4B4B';b.innerHTML='🎙 Dicter';b.classList.remove('voice-btn-listening');}};
  rec_{ck}.onend=function(){{li_{ck}=false;b.innerHTML='🎙 Dicter';b.classList.remove('voice-btn-listening');}};
  rec_{ck}.start();
}}
</script>"""
    components.html(voice_html, height=50)


def build_summary_fiche(comparison: dict, excel_row: dict = None) -> str:
    fields = comparison.get("fields", {})
    def field_info(key, label):
        f = fields.get(key, {})
        return {"label": label, "value": f.get("valeur_excel"), "verdict": f.get("verdict", "NON TROUVÉ"), "ecarts": f.get("ecarts", [])}
    rows = [
        field_info("raison_sociale", "Raison sociale"),
        field_info("forme_juridique", "Forme légale"),
        field_info("siren", "SIREN"),
        field_info("siret_siege", "Code établissement"),
        field_info("adresse_siege", "Adresse"),
        field_info("statut", "Statut"),
    ]
    parts = []
    for r in rows:
        v, label, val = r["verdict"], r["label"], r["value"] or "—"
        if label == "Code établissement":
            if excel_row and excel_row.get("nic"): val = excel_row["nic"]
            elif val != "—": val = _nic(val) or val
        if v == "CORRECTE":
            icon, val_class, extra = "✅", "fiche-val-ok", ""
        elif v == "À CORRIGER":
            icon, val_class = "❌", "fiche-val-warn"
            extra_parts = [_highlight_ecart(e) for e in r["ecarts"]]
            extra = f'<span class="fiche-detail"> — {"; ".join(extra_parts)}</span>' if extra_parts else ""
        else:
            icon, val_class, extra = "❌", "fiche-val-err", '<span class="fiche-detail"> — non trouvé</span>'
        statut_cls = ""
        if label == "Statut":
            sv = str(val).lower().strip()
            norm_sv = normalize_statut(sv) or sv
            val = norm_sv if norm_sv != "—" else "—"
            statut_cls = " statut-val-actif" if norm_sv == "actif" else (" statut-val-ferme" if norm_sv == "fermé" else "")
        parts.append(f'<div class="fiche-row"><span class="fiche-icon">{icon}</span><span class="fiche-label">{label} :</span><span class="{val_class}{statut_cls}">{val}</span>{extra}</div>')
    return '<div class="fiche-card">' + "\n".join(parts) + "</div>"


def display_result(res: dict, processing_time: float = 0):
    cmp = res["comparison"]
    verdict = cmp["verdict_global"]
    fields_cmp = cmp.get("fields", {})
    excel = res["excel_row"]  # ← FIXED: was used before definition in V19
    src_dict = res["source_results"]
    human_time = calculate_human_time(cmp, src_dict)
    color_map = {"CORRECTE": "verdict-conforme", "À CORRIGER": "verdict-corriger", "NON TROUVÉ": "verdict-inconnu"}
    color_class = color_map.get(verdict, "verdict-inconnu")
    emoji = {"CORRECTE": "✅", "À CORRIGER": "❌", "NON TROUVÉ": "❌"}.get(verdict, "❌")

    col_h1, col_h2 = st.columns([3, 1])
    with col_h1:
        st.markdown(f"### {emoji} Verdict : <span class='{color_class}'>{verdict}</span>", unsafe_allow_html=True)
    with col_h2:
        if processing_time > 0:
            agent_min = round(processing_time / 60, 1)
            saved = max(0, round(human_time - agent_min, 1))
            st.markdown(
                f"<div class='metric-card'>Temps estimé<br>"
                f"<b style='font-size:15px'>~ {human_time} min</b><br>"
                f"<span style='color:#00C896;font-size:13px'>Économisé : {saved} min</span><br>"
                f"<span style='color:#A0AEC0;font-size:12px'>IA : {agent_min} min</span></div>",
                unsafe_allow_html=True)

    # Source status indicators
    src_badges = []
    for src_name in SOURCE_NAMES_CLEAN:
        s = src_dict.get(src_name, {})
        err = s.get("erreur")
        if err:
            src_badges.append(f'<span class="source-status source-err">❌ {src_name}</span>')
        elif s.get("raison_sociale") or s.get("siren"):
            src_badges.append(f'<span class="source-status source-ok">✅ {src_name}</span>')
        else:
            src_badges.append(f'<span class="source-status source-warn">⚠️ {src_name}</span>')
    st.markdown('<div style="display:flex;gap:6px;flex-wrap:wrap;margin-bottom:8px">' + "".join(src_badges) + '</div>', unsafe_allow_html=True)

    st.markdown('<div class="resume-box">' + res["resume"] + '</div>', unsafe_allow_html=True)

    # ── Fiche de synthèse
    st.markdown("##### 📋 Fiche de synthèse")
    fiche_html = build_summary_fiche(cmp, excel)
    st.markdown(fiche_html, unsafe_allow_html=True)

    # ── Comparaison détaillée
    st.markdown("##### 📊 Comparaison détaillée")
    FIXED_COLS = ["Source", "Raison Sociale", "SIREN", "Code Et.", "Forme", "Adresse", "Statut", "Nb Etbs", "URL"]
    COMPARE_MAP = {
        "Raison Sociale": "raison_sociale", "SIREN": "siren", "Code Et.": "siret_siege",
        "Forme": "forme_juridique", "Adresse": "adresse_siege", "Statut": "statut",
    }
    def _norm_statut(v):
        return normalize_statut(v) or v

    table_data = [{"Source": "Excel", "Raison Sociale": excel.get("raison_sociale"), "SIREN": excel.get("siren"),
                   "Code Et.": excel.get("nic") or _nic(excel.get("siret")), "Forme": _format_forme(excel.get("forme_juridique")),
                   "Adresse": _clean_adresse(excel.get("adresse")), "Statut": _norm_statut(excel.get("statut")),
                   "Nb Etbs": "-", "URL": None}]
    for src in SOURCE_NAMES_CLEAN:
        s = src_dict.get(src, {})
        etabs = s.get("etablissements") or []
        url = s.get("url_source") or _fallback_url(src, s.get("siren") or excel.get("siren"))
        table_data.append({"Source": src, "Raison Sociale": s.get("raison_sociale"), "SIREN": s.get("siren"),
                            "Code Et.": _get_nic(s, excel.get("siret")), "Forme": _format_forme(s.get("forme_juridique")),
                            "Adresse": _clean_adresse(s.get("adresse_siege")), "Statut": _norm_statut(s.get("statut")),
                            "Nb Etbs": _format_nb_etabs(s), "URL": url})

    # Deduplicate data.gouv.fr and entreprises.gouv.fr if they are the same
    idx_data = next((i for i, r in enumerate(table_data) if r["Source"] == "data.gouv.fr"), -1)
    idx_ent = next((i for i, r in enumerate(table_data) if r["Source"] == "entreprises.gouv.fr"), -1)
    if idx_data != -1 and idx_ent != -1:
        if table_data[idx_data].get("SIREN") == table_data[idx_ent].get("SIREN") and table_data[idx_data].get("Nb Etbs") == table_data[idx_ent].get("Nb Etbs"):
            table_data[idx_data]["Source"] = "data.gouv / entreprises.gouv"
            table_data.pop(idx_ent)

    df = pd.DataFrame(table_data, columns=FIXED_COLS)
    ok_set, err_set = set(), set()
    for idx, row_data in enumerate(table_data):
        if row_data["Source"] == "Excel": continue
        for col_name, field_key in COMPARE_MAP.items():
            if field_key in fields_cmp:
                ecarts = fields_cmp[field_key].get("ecarts", [])
                # Handle combined sources name like "data.gouv / entreprises.gouv"
                src_parts = [s.strip() for s in row_data["Source"].split("/")]
                
                def is_err(ecart):
                    for part in src_parts:
                        if part in ("data.gouv", "entreprises.gouv"):
                            part = part + ".fr"
                        if ecart.startswith(part + " :"):
                            return True
                    return False
                    
                if any(is_err(e) for e in ecarts):
                    err_set.add((idx, col_name))
                elif fields_cmp[field_key].get("confirmations", 0) > 0 and row_data.get(col_name):
                    ok_set.add((idx, col_name))
    render_comparison_table(df, ok_set, err_set)

    # ── Établissements
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown("##### 🏢 Établissements")

    # ── Row 1: Statut + Type + Source
    col_f1, col_f2, col_f3 = st.columns([1, 1, 1])
    with col_f1:
        etab_statut_filter = st.radio("Statut", ["Tous", "Actifs", "Fermés"], horizontal=True, key="esf_v21")
    with col_f2:
        etab_type_filter = st.radio("Type", ["Tous", "Principales", "Secondaires"], horizontal=True, key="etf_v21")
    with col_f3:
        etab_source_filter = st.selectbox("Source", ["Toutes"] + SOURCE_NAMES_CLEAN, key="esrc_v21")

    # Build raw list then deduplicate by SIRET
    raw_etabs = []
    for src in SOURCE_NAMES_CLEAN:
        s_data = src_dict.get(src, {})
        for et in (s_data.get("etablissements") or []):
            if et is None:
                continue
            siret_full = str(et.get("siret") or "").replace(" ", "")
            st_val = (et.get("statut") or "").lower()
            is_active = st_val in ("actif", "ouvert")
            is_siege = et.get("est_siege") or (et.get("type") or "").lower() == "principal"
            raw_etabs.append({
                "siret": siret_full,
                "source": src,
                "adresse": et.get("adresse"),
                "est_siege": is_siege,
                "is_active": is_active,
                "statut_raw": st_val,
                "date_ouverture": et.get("date_ouverture"),
                "date_fermeture": et.get("date_fermeture") or "",
                "enseigne": et.get("enseigne"),
            })

    # Deduplicate by SIRET — merge sources, keep most complete data
    deduped = {}
    for e in raw_etabs:
        key = e["siret"] if len(e["siret"]) >= 14 else f"{e['source']}_{e.get('adresse', '')}"
        if key in deduped:
            existing = deduped[key]
            existing["sources"].add(e["source"])
            # Keep most complete data (prefer non-empty fields)
            if not existing.get("adresse") and e.get("adresse"):
                existing["adresse"] = e["adresse"]
            if not existing.get("date_ouverture") and e.get("date_ouverture"):
                existing["date_ouverture"] = e["date_ouverture"]
            if not existing.get("date_fermeture") and e.get("date_fermeture"):
                existing["date_fermeture"] = e["date_fermeture"]
            if not existing.get("enseigne") and e.get("enseigne"):
                existing["enseigne"] = e["enseigne"]
        else:
            deduped[key] = {**e, "sources": {e["source"]}}

    # Apply filters
    etabs_data = []
    for e in deduped.values():
        # Statut filter
        if etab_statut_filter == "Actifs" and not e["is_active"]:
            continue
        if etab_statut_filter == "Fermés" and e["is_active"]:
            continue

        # Type filter
        if etab_type_filter == "Principales" and not e["est_siege"]:
            continue
        if etab_type_filter == "Secondaires" and e["est_siege"]:
            continue

        # Source filter
        if etab_source_filter != "Toutes" and etab_source_filter not in e["sources"]:
            continue

        siret_full = e["siret"]
        etabs_data.append({
            "Type": "🏠 Siège" if e["est_siege"] else "📍 Second.",
            "SIREN": siret_full[:9] if len(siret_full) >= 14 else siret_full,
            "Code Et.": siret_full[-5:] if len(siret_full) >= 14 else "",
            "Adresse": e.get("adresse"),
            "Ouverture": e.get("date_ouverture") or "",
            "Fermeture": e.get("date_fermeture") or "",
            "Sources": ", ".join(sorted(e["sources"])),
            "_statut": "🟢" if e["is_active"] else "🔴",
        })

    import json
    try:
        with open("debug_etabs.json", "w", encoding="utf-8") as f:
            json.dump(etabs_data, f, ensure_ascii=False, indent=2)
    except Exception:
        pass

    if etabs_data:
        df_etab = pd.DataFrame(etabs_data)

        def color_rows(row):
            is_a = row.get("_statut") == "🟢"
            color = "#00C896" if is_a else "#FF4B4B"
            return [f"color: {color};"] * len(row)

        styled_df = df_etab.style.apply(color_rows, axis=1)
        st.dataframe(
            styled_df,
            use_container_width=True,
            hide_index=True,
            height=220,
            column_config={"_statut": None}
        )
        st.caption(f"📊 {len(etabs_data)} établissement(s) affiché(s) — dédupliqués par SIRET")
    else:
        st.info("Aucun établissement correspondant aux filtres.")


def render_chat_interface(result_key: str, tab_suffix: str = ""):
    if result_key not in st.session_state:
        st.info("Effectuez d'abord une recherche.")
        return
    current_res = st.session_state[result_key]
    current_id = current_res["excel_row"].get("siren") or current_res["excel_row"].get("raison_sociale") or "inconnu"
    chat_key = f"chat_{result_key}{tab_suffix}"
    if st.session_state.get(f"{chat_key}_id") != current_id:
        st.session_state[chat_key] = []
        st.session_state[f"{chat_key}_id"] = current_id

    # Check for voice text from query params (set by the JS voice component)
    voice_text_key = f"voice_pending_{chat_key}"
    try:
        qp = st.query_params
        voice_text = qp.get("voice_text", "")
        if voice_text:
            st.session_state[voice_text_key] = voice_text
            # Clear the query param to avoid re-processing on next rerun
            del qp["voice_text"]
    except Exception:
        pass

    # Display chat history
    for msg in st.session_state.get(chat_key, []):
        avatar = "👤" if msg["role"] == "user" else "🤖"
        st.chat_message(msg["role"], avatar=avatar).write(msg["content"])

    # Voice dictation button
    render_voice_interface(chat_key)

    # If we have pending voice text, show it in an editable text_area with Send button
    pending = st.session_state.get(voice_text_key, "")
    if pending:
        st.markdown("<span style='color:#00C896;font-size:12px;'>✓ Texte dicté — modifiez si besoin puis cliquez Envoyer</span>", unsafe_allow_html=True)
        col_txt, col_btn = st.columns([5, 1])
        with col_txt:
            edited_text = st.text_area(
                "Texte dicté",
                value=pending,
                key=f"{chat_key}_voice_edit",
                height=68,
                label_visibility="collapsed"
            )
        with col_btn:
            st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
            if st.button("➤ Envoyer", key=f"{chat_key}_voice_send", type="primary"):
                if edited_text.strip():
                    st.session_state.setdefault(chat_key, []).append({"role": "user", "content": edited_text.strip()})
                    with st.spinner("Réflexion de l'IA..."):
                        response = chat_about_company(edited_text.strip(), current_res, st.session_state[chat_key])
                    st.session_state[chat_key].append({"role": "assistant", "content": response})
                # Clear pending voice text
                st.session_state[voice_text_key] = ""
                st.rerun()

    # Standard chat input (for keyboard typing)
    if prompt := st.chat_input("Votre question...", key=f"{chat_key}_input"):
        st.chat_message("user", avatar="👤").write(prompt)
        st.session_state.setdefault(chat_key, []).append({"role": "user", "content": prompt})
        with st.spinner("Réflexion de l'IA..."):
            response = chat_about_company(prompt, current_res, st.session_state[chat_key])
        st.chat_message("assistant", avatar="🤖").write(response)
        st.session_state[chat_key].append({"role": "assistant", "content": response})


# ══════════════════════════════════════════════════════════════
#  INTERFACE PRINCIPALE
# ══════════════════════════════════════════════════════════════
st.markdown("""
<div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px;margin-bottom:4px">
    <h1 style="margin:0;font-size:24px">🏢 Agent IA V20 — Audit & Corroboration</h1>
</div>
<div class="ia-badge">🧠 6 sources automatiques · Scraping stealth · Zéro CAPTCHA</div>
""", unsafe_allow_html=True)

tab1, tab2, tab3 = st.tabs(["🔍 Recherche Unitaire", "📁 Traitement en Lot", "💬 Assistant IA"])

# ══════════════════════════════════════════════════════════════
#  ONGLET 1
# ══════════════════════════════════════════════════════════════
with tab1:
    st.markdown("<div class='card'>", unsafe_allow_html=True)
    col1, col2 = st.columns([2, 2])
    with col1:
        search_siren = st.text_input("SIREN (9 chiffres)", placeholder="ex: 775733835")
        search_raison = st.text_input("Raison sociale", placeholder="ex: TOTAL SE")
    with col2:
        free_text = st.text_area("Coller un extrait (Kbis, fiche...)", height=80, help="L'IA extraira SIREN, adresse, forme...")
    launch_btn = st.button("🔍 Vérifier", type="primary")
    st.markdown("</div>", unsafe_allow_html=True)

    if launch_btn:
        siren_raw = search_siren.strip().replace(" ", "") if search_siren else ""
        siret_auto = None
        if len(siren_raw) == 14 and siren_raw.isdigit():
            siret_auto = siren_raw
            search_siren = siren_raw[:9]
        excel_row = {"siren": search_siren.strip() if search_siren else None,
                     "raison_sociale": search_raison.strip() if search_raison else None}
        if siret_auto:
            excel_row["siret"] = siret_auto
            excel_row["nic"] = siret_auto[-5:]
        if free_text.strip():
            with st.spinner("Extraction IA..."):
                extracted = extract_from_free_text(free_text)
                for k in ("siren", "raison_sociale", "siret", "forme_juridique", "adresse", "statut"):
                    if extracted.get(k): excel_row[k] = extracted[k]
                if extracted.get("siret"):
                    excel_row["nic"] = _nic(extracted["siret"])
                if any(extracted.get(k) for k in ("siren", "raison_sociale", "siret")):
                    with st.expander("Données extraites"):
                        st.json({k: v for k, v in extracted.items() if k != "_llm_source" and v})
        if not excel_row.get("siren") and not excel_row.get("raison_sociale"):
            st.error("Saisissez un SIREN, une raison sociale, ou collez un texte.")
        else:
            with st.spinner("⚡ Interrogation de 6 sources automatiques..."):
                try:
                    t0 = time.time()
                    result = process_company(excel_row)
                    st.session_state["last_single_result"] = result
                    st.session_state["last_single_time"] = time.time() - t0
                except Exception as e:
                    st.error(f"Erreur : {e}")

    if "last_single_result" in st.session_state:
        st.markdown("<hr>", unsafe_allow_html=True)
        try:
            display_result(st.session_state["last_single_result"], st.session_state.get("last_single_time", 0))
        except Exception as e:
            st.error(f"Erreur affichage : {e}")
        col_dl, _ = st.columns([1, 3])
        with col_dl:
            if st.button("📥 Télécharger rapport Excel"):
                try:
                    fd, path = tempfile.mkstemp(suffix=".xlsx")
                    os.close(fd)
                    export_to_excel([st.session_state["last_single_result"]], path, "Unitaire")
                    with open(path, "rb") as f:
                        st.download_button("Télécharger", f, file_name="Rapport_Audit.xlsx",
                                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                except Exception as e:
                    st.error(f"Export : {e}")

        st.markdown("<hr>", unsafe_allow_html=True)
        st.markdown("##### 💬 Assistant - Dossier en cours")
        render_chat_interface("last_single_result", "_tab1")


# ══════════════════════════════════════════════════════════════
#  ONGLET 2
# ══════════════════════════════════════════════════════════════
with tab2:
    st.markdown("<div class='card'>", unsafe_allow_html=True)
    st.subheader("Analyse en masse")
    st.caption(f"Limite : {MAX_BATCH_SIZE} lignes.")
    uploaded_file = st.file_uploader("Fichier FRS (Excel)", type=["xlsx"])
    if uploaded_file is not None:
        try:
            df = pd.read_excel(uploaded_file, nrows=MAX_BATCH_SIZE + 10)
            if len(df) > MAX_BATCH_SIZE:
                st.warning(f"{len(df)} lignes — {MAX_BATCH_SIZE} traitées.")
                df = df.head(MAX_BATCH_SIZE)
            col_siren = next((c for c in df.columns if "siren" in c.lower()), None)
            col_rs = next((c for c in df.columns if "soci" in c.lower() or "raison" in c.lower()), None)
            col_nic = next((c for c in df.columns if any(k in c.lower() for k in ["nic", "code et", "etbs", "etablissement"])), None)
            if not col_siren and not col_rs:
                st.error("Colonne 'SIREN' ou 'Société' introuvable.")
            else:
                st.dataframe(df.head(5), hide_index=True)
                if "batch_results" not in st.session_state: st.session_state["batch_results"] = []
                if "batch_running" not in st.session_state: st.session_state["batch_running"] = False
                c1, c2 = st.columns([1, 4])
                with c1:
                    if st.button("🚀 Lancer", type="primary", disabled=st.session_state["batch_running"]):
                        st.session_state.update({"batch_running": True, "batch_results": [], "batch_start_time": time.time()})
                        st.rerun()
                with c2:
                    if st.session_state["batch_running"] and st.button("❌ Annuler"):
                        st.session_state["batch_running"] = False
                        st.rerun()
                if st.session_state["batch_running"]:
                    with st.status("Traitement...", expanded=True) as status:
                        pb = st.progress(0)
                        stxt = st.empty()
                        for idx, row in df.iterrows():
                            if not st.session_state.get("batch_running"): break
                            pb.progress(idx / len(df))
                            try:
                                sv = str(row[col_siren]).strip().rstrip(".0") if col_siren and pd.notna(row[col_siren]) else None
                                rv = str(row[col_rs]).strip() if col_rs and pd.notna(row[col_rs]) else None
                                stxt.write(f"{idx+1}/{len(df)} : {rv or sv}")
                                raw_nic = row[col_nic] if col_nic else None
                                if col_nic and pd.notna(raw_nic):
                                    nic_val = str(int(float(str(raw_nic).replace(",", ".")))).zfill(5)
                                else:
                                    nic_val = None
                                siret_val = (sv + nic_val) if sv and nic_val else None
                                er = {"raison_sociale": rv, "siren": sv, "siret": siret_val, "nic": nic_val,
                                      "adresse": str(row.get("Adresse","")) if "Adresse" in df.columns and pd.notna(row.get("Adresse")) else None,
                                      "forme_juridique": str(row.get("Forme légale","")) if "Forme légale" in df.columns else None}
                                if idx > 0: time.sleep(0.5)  # Shorter delay — sources are automatic now
                                st.session_state["batch_results"].append(process_company(er))
                            except Exception as e:
                                stxt.write(f"Erreur ligne {idx+1} : {e}")
                        pb.progress(1.0)
                        status.update(label="Terminé ✓", state="complete", expanded=False)
                        st.session_state.update({"batch_running": False, "batch_end_time": time.time()})
                        st.rerun()
                if st.session_state.get("batch_results"):
                    nb = len(st.session_state["batch_results"])
                    t_taken = st.session_state.get("batch_end_time", time.time()) - st.session_state.get("batch_start_time", time.time())
                    total_h = sum(calculate_human_time(r["comparison"], r["source_results"]) for r in st.session_state["batch_results"])
                    total_a = round(t_taken / 60, 1)
                    saved = round(total_h - total_a, 1)
                    st.success(f"{nb} dossiers en {round(t_taken,1)}s — Économisé : {saved} min (est. humain : {total_h} min)")
                    try:
                        fd, path = tempfile.mkstemp(suffix=".xlsx")
                        os.close(fd)
                        export_to_excel(st.session_state["batch_results"], path, "Lot")
                        with open(path, "rb") as f:
                            st.download_button("📥 Export Excel", f,
                                               file_name=f"Audit_Lot_{time.strftime('%Y%m%d_%H%M')}.xlsx",
                                               mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")
                    except Exception as e:
                        st.error(f"Export : {e}")
                    apercu = [{"Société": r["excel_row"]["raison_sociale"], "SIREN": r["excel_row"]["siren"],
                               "Verdict": r["comparison"]["verdict_global"]}
                              for r in st.session_state["batch_results"]]
                    st.dataframe(pd.DataFrame(apercu), use_container_width=True, hide_index=True)
        except Exception as e:
            st.error(f"Erreur : {e}")
    st.markdown("</div>", unsafe_allow_html=True)


# ══════════════════════════════════════════════════════════════
#  ONGLET 3
# ══════════════════════════════════════════════════════════════
with tab3:
    st.markdown("<div class='card'>", unsafe_allow_html=True)
    st.subheader("💬 Assistant IA")
    has_single = "last_single_result" in st.session_state
    has_batch = bool(st.session_state.get("batch_results"))
    if not has_single and not has_batch:
        st.info("Effectuez d'abord une recherche (onglet 1 ou 2).")
    else:
        choix = "Dernière recherche unitaire"
        if has_single and has_batch:
            choix = st.radio("Dossier :", ["Dernière unitaire", "Dernier lot"], horizontal=True)
        if choix == "Dernier lot" and has_batch:
            st.session_state["chat_batch_result"] = st.session_state["batch_results"][-1]
            render_chat_interface("chat_batch_result", "_tab3")
        else:
            render_chat_interface("last_single_result", "_tab3")
    st.markdown("</div>", unsafe_allow_html=True)

st.markdown("<div class='footer'>Agent IA Audit V20 — Evoriel 2026 · 100% automatique</div>", unsafe_allow_html=True)
