# ── Auto-install Dépendances ────────────────────────────────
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

st.set_page_config(
    page_title="Agent Audit V10",
    page_icon="🏢",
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
    .verdict-conforme { color: #00C896; font-weight: 700; }
    .verdict-corriger { color: #FFB347; font-weight: 700; }
    .verdict-inconnu  { color: #FF4B4B; font-weight: 700; }
    .card { background-color: #1A1F2E; padding: 1rem 1.25rem; border-radius: 10px; border: 1px solid #2D3748; margin-bottom: 0.75rem; }
    .card h3, .card h4 { margin-top: 0; margin-bottom: 0.5rem; }
    .metric-card { background: linear-gradient(135deg, #1A2744, #1e3a5f); padding: 0.6rem 1rem; border-radius: 10px; text-align: center; border-left: 4px solid #00C896; font-size: 12px; }
    .ia-badge { display: inline-flex; align-items: center; gap: 6px; background: linear-gradient(135deg, #2D3748, #4A5568); padding: 4px 12px; border-radius: 20px; font-size: 11px; color: #E2E8F0; border: 1px solid #5A67D8; margin-bottom: 0.4rem; }
    .fiche-card { background: #141824; border: 1px solid #2D3748; border-radius: 10px; padding: 0.8rem 1.25rem; margin: 0.6rem 0; }
    .fiche-row { display: flex; align-items: flex-start; gap: 10px; margin: 3px 0; font-size: 13px; line-height: 1.5; }
    .fiche-icon { width: 22px; flex-shrink: 0; text-align: center; }
    .fiche-label { color: #718096; white-space: nowrap; }
    .fiche-val-ok { color: #00C896; font-weight: 500; }
    .fiche-val-warn { color: #FFB347; font-weight: 500; }
    .fiche-val-err { color: #FF4B4B; font-weight: 500; }
    .fiche-detail { color: #A0AEC0; font-size: 12px; }
    .fiche-sep { border: none; border-top: 1px solid #1A1F2E; margin: 6px 0; }
    .table-wrapper { max-height: 280px; overflow: auto; border-radius: 8px; border: 1px solid #2D3748; margin-bottom: 0.4rem; }
    .table-wrapper::-webkit-scrollbar { width: 5px; height: 5px; }
    .table-wrapper::-webkit-scrollbar-track { background: #1A202C; }
    .table-wrapper::-webkit-scrollbar-thumb { background: #4A5568; border-radius: 4px; }
    .cmp-table { width: 100%; border-collapse: separate; border-spacing: 0; font-size: 11.5px; color: #E2E8F0; background-color: #1A202C; table-layout: auto; }
    .cmp-table thead { position: sticky; top: 0; z-index: 10; }
    .cmp-table th { background-color: #2D3748; padding: 6px 7px; text-align: left; border-bottom: 2px solid #4A5568; font-weight: 600; font-size: 11px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .cmp-table td { padding: 5px 7px; border-bottom: 1px solid #1A1F2E; font-size: 11.5px; cursor: copy; word-break: break-word; overflow: hidden; transition: background 0.15s; }
    .cmp-table tr:hover td { background-color: #2A3342; }
    .cmp-table td.ok-val { color: #00C896; }
    .cmp-table td.err-val { color: #FFB347; }
    .cmp-table td.na-val { color: #4A5568; }
    .cmp-table td.copied { background-color: rgba(99,179,237,0.12) !important; color: #63B3ED; font-weight: 600; }
    .source-excel td { background-color: rgba(43,108,176,0.12); font-weight: 600; }
    .copy-toast { position: fixed; top: 14px; right: 14px; background: #2D3748; color: #63B3ED; padding: 6px 14px; border-radius: 6px; font-size: 11px; font-weight: 600; border: 1px solid #63B3ED; opacity: 0; pointer-events: none; z-index: 9999; transition: opacity 0.2s; }
    .resume-box { background: #141824; border: 1px solid #2D3748; border-radius: 8px; padding: 8px 12px; font-size: 12.5px; line-height: 1.5; margin-bottom: 0.6rem; }
    .stDataFrame table { font-size: 11px !important; font-weight: 400 !important; }
    .stDataFrame th { font-weight: 600 !important; }
    .stDataFrame thead tr th { position: sticky !important; top: 0 !important; z-index: 10 !important; background-color: #2D3748 !important; }
    .footer { text-align: center; color: #4A5568; font-size: 11px; padding: 12px 0 6px; border-top: 1px solid #2D3748; margin-top: 20px; }
    .block-container { padding-top: 1rem !important; padding-bottom: 1rem !important; }
    .row-widget.stRadio > div { gap: 4px; }
    .row-widget.stRadio label { font-size: 12px !important; }
    div[data-testid="stTextInput"] label { font-size: 12px !important; }
    div[data-testid="stTextArea"] label { font-size: 12px !important; }
    div.stButton button { font-size: 12px !important; }
    .st-emotion-cache-16idsys p { font-size: 13px !important; }
    /* etablissements table compact */
    .stDataFrame td, .stDataFrame th { padding: 3px 6px !important; font-size: 11px !important; }
</style>
""", unsafe_allow_html=True)


@st.cache_resource
def get_connectors():
    captcha_key = os.environ.get("CAPTCHA_API_KEY", "")
    base = [INSEEConnector(), INPIConnector(), EntreprisesGouvConnector(), DataGouvConnector()]
    if captcha_key:
        base = [InfogreffeConnector(captcha_api_key=captcha_key, headless=True),
                PappersConnector(captcha_api_key=captcha_key, headless=True)] + base
    return base


def render_comparison_table(df, ok_set: set = None, err_set: set = None):
    if ok_set is None: ok_set = set()
    if err_set is None: err_set = set()

    html = """<style>.statut-actif{color:#00C896;font-weight:600;}.statut-ferme{color:#FF4B4B;font-weight:600;}</style>"""
    html += '<div id="toast-v10" class="copy-toast">Copié</div><div class="table-wrapper"><table class="cmp-table"><thead><tr>'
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
                if (idx, col) in ok_set:
                    cls = "ok-val"
                elif (idx, col) in err_set:
                    cls = "err-val"
            if not val or val in ("None", "nan"):
                html += f"<td class='na-val'>-</td>"
            elif col == "URL" and val and val not in ("None", ""):
                html += f"<td><a href='{val}' target='_blank' style='color:#63B3ED;font-size:11px'>↗</a></td>"
            elif col == "Statut":
                sv = val.lower().strip()
                scl = ""
                if sv == "actif":
                    scl = " class='statut-actif'"
                elif sv in ("fermé", "cessé"):
                    scl = " class='statut-ferme'"
                safe_val = val.replace("\\", "\\\\").replace("`", "'").replace('"', "'")
                js = (f"navigator.clipboard.writeText('{safe_val}');"
                      "this.classList.add('copied');"
                      "setTimeout(()=>this.classList.remove('copied'),800);"
                      "var t=document.getElementById('toast-v10');"
                      "t.style.opacity=1;setTimeout(()=>t.style.opacity=0,1000);")
                html += f'<td{scl} onclick="{js}" title="Copier">{val}</td>'
            elif col == "Nb Etbs" and "|" in val:
                parts = val.split("|", 1)
                actif_s = parts[0] if parts[0] else "0"
                ferme_s = parts[1] if len(parts) > 1 else "0"
                safe_val = val.replace("\\", "\\\\").replace("`", "'").replace('"', "'")
                js = (f"navigator.clipboard.writeText('{safe_val}');"
                      "this.classList.add('copied');"
                      "setTimeout(()=>this.classList.remove('copied'),800);"
                      "var t=document.getElementById('toast-v10');"
                      "t.style.opacity=1;setTimeout(()=>t.style.opacity=0,1000);")
                html += (f'<td style="font-weight:600" onclick="{js}" title="Copier">'
                         f'<span style="color:#00C896">{actif_s}</span>'
                         f' | '
                         f'<span style="color:#FF4B4B">{ferme_s}</span>'
                         f'</td>')
            else:
                safe_val = val.replace("\\", "\\\\").replace("`", "'").replace('"', "'")
                js = (f"navigator.clipboard.writeText('{safe_val}');"
                      "this.classList.add('copied');"
                      "setTimeout(()=>this.classList.remove('copied'),800);"
                      "var t=document.getElementById('toast-v10');"
                      "t.style.opacity=1;setTimeout(()=>t.style.opacity=0,1000);")
                html += f'<td class="{cls}" onclick="{js}" title="Copier">{val}</td>'
        html += "</tr>"
    html += "</tbody></table></div>"
    html += "<p style='color:#4A5568;font-size:10px;margin:2px 0'>Cliquer une cellule pour copier</p>"
    components.html(html, height=min(90 + len(df) * 32, 340), scrolling=True)


def render_voice_interface(chat_key: str):
    ck = chat_key.replace("-", "_")
    voice_html = f"""
<div style="margin:4px 0;display:flex;align-items:center;gap:8px;">
<button id="vb_{ck}" onclick="tv_{ck}()"
  style="display:inline-flex;align-items:center;gap:4px;background:#2D3748;border:1px solid #4A5568;
  border-radius:20px;padding:4px 12px;font-size:11px;color:#E2E8F0;cursor:pointer;">
🎙 Question vocale
</button>
<span id="vs_{ck}" style="font-size:10px;color:#718096;"></span>
</div>
<script>
var rec_{ck}=null,li_{ck}=false;
function tv_{ck}(){{
  var b=document.getElementById('vb_{ck}'),s=document.getElementById('vs_{ck}');
  if(!('webkitSpeechRecognition' in window)){{s.textContent='Chrome requis';return;}}
  if(li_{ck}){{rec_{ck}.stop();return;}}
  rec_{ck}=new webkitSpeechRecognition();rec_{ck}.lang='fr-FR';rec_{ck}.interimResults=false;
  rec_{ck}.onstart=function(){{li_{ck}=true;b.innerHTML='⏹ Arrêter';s.textContent='Écoute...';s.style.color='#FF4B4B';}};
  rec_{ck}.onresult=function(e){{
    var t=e.results[0][0].transcript;s.textContent=t;s.style.color='#00C896';
    var inp=parent.document.querySelectorAll('textarea[data-testid="stChatInputTextArea"]');
    if(inp.length>0){{
      var i=inp[inp.length-1];
      Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype,'value').set.call(i,t);
      i.dispatchEvent(new Event('input',{{bubbles:true}}));
      i.dispatchEvent(new KeyboardEvent('keydown',{{key:'Enter',bubbles:true}}));
    }}
  }};
  rec_{ck}.onerror=function(e){{s.textContent='Erreur: '+e.error;s.style.color='#FF4B4B';}};
  rec_{ck}.onend=function(){{li_{ck}=false;b.innerHTML='🎙 Question vocale';}};
  rec_{ck}.start();
}}
</script>"""
    components.html(voice_html, height=48)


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
            raise TimeoutError(f"Timeout {timeout}s dépassé")
        res = result_holder[0]
        return res.__dict__ if hasattr(res, "__dict__") else res
    else:
        return c.fetch_company(siren, raison) if wants_raison else c.fetch_company(siren)


def _count_etabs(etabs: list) -> str:
    if not etabs: return "0|0"
    actifs = sum(1 for e in etabs if e and (e.get("statut") or "").lower() in ("actif", "ouvert"))
    return f"{actifs}|{len(etabs) - actifs}"

def _fallback_url(src: str, siren: str) -> str:
    if not siren: return None
    s = str(siren).strip()
    if src == "Pappers":
        return f"https://www.pappers.fr/entreprise/{s}"
    if src == "Infogreffe":
        return f"https://www.infogreffe.fr/recherche-entreprise-dirigeant/resultats-de-recherche?recherche=Entreprises&sirenOrSiret={s}"
    if src == "INSEE":
        return f"https://avis-situation-sirene.insee.fr/avisDesituation/pdf/avis?siren={s}"
    if src == "INPI":
        return f"https://data.inpi.fr/entreprises/{s}"
    if src in ("entreprises.gouv.fr", "data.gouv.fr"):
        return f"https://annuaire-entreprises.data.gouv.fr/entreprise/{s}"
    return None


def process_company(excel_row: dict) -> dict:
    siren = excel_row.get("siren")
    raison = excel_row.get("raison_sociale")
    source_results = []
    connectors = get_connectors()
    with ThreadPoolExecutor(max_workers=4) as executor:
        future_to_conn = {executor.submit(run_connector, c, siren, raison, 6): c for c in connectors}
        for future in as_completed(future_to_conn):
            try:
                res = future.result()
                if isinstance(res, dict):
                    source_results.append(res)
            except Exception as e:
                c = future_to_conn[future]
                src = getattr(c, 'SOURCE_NAME', getattr(c, 'source', getattr(c, 'source_name', c.__class__.__name__.replace('Connector', ''))))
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
    adr = re.sub(r'\s*[\d\s]{11,}\s*$', '', adr)
    return adr.strip() or None


def _format_forme(value):
    if not value: return None
    norm = normalize_forme_juridique(value)
    return norm if norm else str(value).strip().upper()


def _nic(siret_str):
    s = str(siret_str or "").replace(" ", "")
    return s[-5:] if len(s) >= 14 else s


def _field_verdict(comparison: dict, field_key: str) -> str:
    f = comparison.get("fields", {}).get(field_key, {})
    return f.get("verdict", "NON TROUVÉ")


def _field_ecarts(comparison: dict, field_key: str) -> list:
    return comparison.get("fields", {}).get(field_key, {}).get("ecarts", [])


def _field_confirmations(comparison: dict, field_key: str) -> int:
    return comparison.get("fields", {}).get(field_key, {}).get("confirmations", 0)


def _sources_match_on_key(src_dict: dict, key: str, sources: list) -> bool:
    """Vérifie si 2+ sources ont la même valeur pour un champ clé."""
    vals = []
    for s in sources:
        data = src_dict.get(s, {})
        v = data.get(key)
        if v:
            vals.append(str(v).strip().lower())
    if len(vals) < 2:
        return False
    from itertools import combinations
    from rapidfuzz import fuzz
    for a, b in combinations(vals, 2):
        if fuzz.token_sort_ratio(a, b) >= 85:
            return True
    return False


def calculate_human_time(comparison: dict, source_results: dict) -> float:
    """Temps humain estimé, dynamique selon la complexité du dossier."""
    base = 3.0
    fields = comparison.get("fields", {})
    rs = str(fields.get("raison_sociale", {}).get("valeur_excel") or "")
    adr = str(fields.get("adresse_siege", {}).get("valeur_excel") or "")

    if len(rs) > 25: base += 0.5
    if len(adr) > 40: base += 1.0

    ecarts_count = sum(1 for f in fields.values() if f.get("verdict") == "À CORRIGER")
    if ecarts_count > 0:
        base += ecarts_count * 1.5

    total_etabs = 0
    actif_count = 0
    ferme_count = 0
    for r in source_results.values():
        etabs = r.get("etablissements") or []
        if len(etabs) > total_etabs:
            total_etabs = len(etabs)
        for e in etabs:
            st = (e.get("statut") or "").lower()
            if st in ("actif", "ouvert"):
                actif_count += 1
            else:
                ferme_count += 1

    if total_etabs > 1:
        base += 1.0 + (total_etabs * 0.2)
    if actif_count > 0 and ferme_count > 0:
        base += 1.0

    top_sources = [s for s in SOURCE_NAMES_CLEAN[:2] if s in source_results]
    if len(top_sources) >= 2:
        rs_match = _sources_match_on_key(source_results, "raison_sociale", top_sources)
        si_match = _sources_match_on_key(source_results, "siren", top_sources)
        if rs_match and si_match:
            base = max(base - 0.5, 2.0)

    return round(base, 1)


def build_summary_fiche(comparison: dict, excel_row: dict, source_results: dict) -> str:
    fields = comparison.get("fields", {})

    def field_info(key, label):
        f = fields.get(key, {})
        v = f.get("valeur_excel")
        verdict = f.get("verdict", "NON TROUVÉ")
        ecarts = f.get("ecarts", [])
        confs = f.get("confirmations", 0)
        return {"label": label, "value": v, "verdict": verdict, "ecarts": ecarts, "confs": confs}

    rows = [
        field_info("raison_sociale", "Raison sociale"),
        field_info("forme_juridique", "Forme légale"),
        field_info("siren", "SIREN"),
        field_info("adresse_siege", "Adresse"),
        field_info("statut", "Statut"),
    ]

    parts = []
    for r in rows:
        v = r["verdict"]
        label = r["label"]
        val = r["value"] or "—"
        if v == "CORRECTE":
            icon = "✅"
            val_class = "fiche-val-ok"
            extra = ""
            if label == "Statut":
                val_display = normalize_statut(val)
                val_class = val_display == "Actif" and "fiche-val-ok" or "fiche-val-err"
                val = val_display
                if val_display == "Actif":
                    icon = "✅"
                elif val_display == "Fermé":
                    icon = "❌"
                    val_class = "fiche-val-err"
        elif v == "À CORRIGER":
            icon = "❌"
            val_class = "fiche-val-warn"
            extra_parts = []
            for e in r["ecarts"]:
                extra_parts.append(e)
            extra = f'<span class="fiche-detail"> — {"; ".join(extra_parts)}</span>' if extra_parts else ""
            if label == "Statut":
                val_display = normalize_statut(val)
                val_class = val_display == "Actif" and "fiche-val-ok" or "fiche-val-err"
                val = val_display
                if val_display == "Actif":
                    icon = "✅"
                elif val_display == "Fermé":
                    icon = "❌"
                    val_class = "fiche-val-err"
        else:
            icon = "❌"
            val_class = "fiche-val-err"
            extra = '<span class="fiche-detail"> — non trouvé</span>'

        parts.append(
            f'<div class="fiche-row">'
            f'<span class="fiche-icon">{icon}</span>'
            f'<span class="fiche-label">{label} :</span>'
            f'<span class="{val_class}">{val}</span>'
            f'{extra}'
            f'</div>'
        )

    html = '<div class="fiche-card">' + "\n".join(parts) + "</div>"
    return html


def display_result(res: dict, processing_time: float = 0):
    cmp = res["comparison"]
    verdict = cmp["verdict_global"]
    fields_cmp = cmp.get("fields", {})
    human_time = calculate_human_time(cmp, res["source_results"])
    color_map = {"CORRECTE": "verdict-conforme", "À CORRIGER": "verdict-corriger", "NON TROUVÉ": "verdict-inconnu"}
    emoji_map = {"CORRECTE": "✅", "À CORRIGER": "❌", "NON TROUVÉ": "❌"}
    color_class = color_map.get(verdict, "verdict-inconnu")
    emoji = emoji_map.get(verdict, "❌")

    col_h1, col_h2 = st.columns([3, 1])
    with col_h1:
        st.markdown(f"### {emoji} Verdict : <span class='{color_class}'>{verdict}</span>", unsafe_allow_html=True)
    with col_h2:
        if processing_time > 0:
            agent_min = round(processing_time / 60, 1)
            saved = max(0, round(human_time - agent_min, 1))
            st.markdown(
                f"<div class='metric-card'>Temps estimé<br>"
                f"<b style='font-size:14px'>~ {human_time} min</b><br>"
                f"<span style='color:#00C896;font-size:12px'>Économisé : {saved} min</span><br>"
                f"<span style='color:#718096;font-size:9px'>IA : {agent_min} min</span></div>",
                unsafe_allow_html=True)

    st.markdown("<div class='resume-box'>" + res["resume"] + "</div>", unsafe_allow_html=True)

    # ── Fiche de synthèse (AVANT le tableau) ───────────────
    st.markdown("#### 📋 Fiche de synthèse")
    fiche_html = build_summary_fiche(cmp, res["excel_row"], res["source_results"])
    st.markdown(fiche_html, unsafe_allow_html=True)

    # ── Comparaison détaillée ─────────────────────────────
    st.markdown("#### 📊 Comparaison détaillée")
    FIXED_COLS = ["Source", "Raison Sociale", "SIREN", "Etbs", "Forme", "Adresse", "Statut", "Nb Etbs", "URL"]
    COMPARE_MAP = {
        "Raison Sociale": "raison_sociale", "SIREN": "siren", "Etbs": "siret_siege",
        "Forme": "forme_juridique", "Adresse": "adresse_siege", "Statut": "statut",
    }
    excel = res["excel_row"]
    src_dict = res["source_results"]

    table_data = [{"Source": "Excel", "Raison Sociale": excel.get("raison_sociale"), "SIREN": excel.get("siren"),
                   "Etbs": _nic(excel.get("siret")), "Forme": _format_forme(excel.get("forme_juridique")),
                   "Adresse": _clean_adresse(excel.get("adresse")), "Statut": normalize_statut(excel.get("statut")),
                   "Nb Etbs": "-", "URL": None}]

    for src in SOURCE_NAMES_CLEAN:
        s = src_dict.get(src, {})
        etabs = s.get("etablissements") or []
        url = s.get("url_source") or _fallback_url(src, s.get("siren") or excel.get("siren"))
        table_data.append({"Source": src, "Raison Sociale": s.get("raison_sociale"), "SIREN": s.get("siren"),
                            "Etbs": _nic(s.get("siret_siege")), "Forme": _format_forme(s.get("forme_juridique")),
                            "Adresse": _clean_adresse(s.get("adresse_siege")), "Statut": normalize_statut(s.get("statut")),
                            "Nb Etbs": _count_etabs(etabs), "URL": url})

    df = pd.DataFrame(table_data, columns=FIXED_COLS)
    ok_set, err_set = set(), set()
    for idx, row_data in enumerate(table_data):
        if row_data["Source"] == "Excel": continue
        for col_name, field_key in COMPARE_MAP.items():
            if field_key in fields_cmp:
                ecarts = fields_cmp[field_key].get("ecarts", [])
                if any(e.startswith(row_data["Source"] + " :") for e in ecarts):
                    err_set.add((idx, col_name))
                elif fields_cmp[field_key].get("confirmations", 0) > 0 and row_data.get(col_name):
                    ok_set.add((idx, col_name))
    render_comparison_table(df, ok_set, err_set)

    # ── Établissements ────────────────────────────────────
    st.markdown("<br>", unsafe_allow_html=True)
    st.markdown("#### 🏢 Établissements")
    col_f1, col_f2 = st.columns([1, 1])
    with col_f1:
        etab_statut_filter = st.radio("Statut", ["Tous", "Actifs", "Fermés"], horizontal=True, key="esf_v10")
    with col_f2:
        etab_source_filter = st.selectbox("Source", ["Toutes"] + SOURCE_NAMES_CLEAN, key="esrc_v10")

    etabs_data = []
    for src in SOURCE_NAMES_CLEAN:
        s_data = src_dict.get(src, {})
        for et in (s_data.get("etablissements") or []):
            if et is None: continue
            st_val = (et.get("statut") or "").lower()
            is_active = st_val in ("actif", "ouvert")
            is_siege = et.get("est_siege") or (et.get("type") or "").lower() == "principal"
            if etab_statut_filter == "Actifs" and not is_active: continue
            if etab_statut_filter == "Fermés" and is_active: continue
            if etab_source_filter != "Toutes" and src != etab_source_filter: continue
            siret_full = str(et.get("siret") or "").replace(" ", "")
            etabs_data.append({"Source": src,
                "SIREN": siret_full[:9] if len(siret_full) >= 14 else siret_full,
                "Etbs": siret_full[-5:] if len(siret_full) >= 14 else "",
                "Adresse": et.get("adresse"),
                "Siège": "✓" if is_siege else "",
                "": "🟢" if is_active else "🔴",
                "Fermeture": et.get("date_fermeture") or ""})
    if etabs_data:
        df_etab = pd.DataFrame(etabs_data)
        def color_rows(row):
            is_a = row.get("") == "🟢"
            color = "#00C896" if is_a else "#FF4B4B"
            return [f"color: {color};"] * len(row)
        st.dataframe(df_etab.style.apply(color_rows, axis=1), use_container_width=True, hide_index=True, height=180)
    else:
        st.info("Aucun établissement correspondant.")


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
    for msg in st.session_state.get(chat_key, []):
        avatar = "👤" if msg["role"] == "user" else "🤖"
        st.chat_message(msg["role"], avatar=avatar).write(msg["content"])
    render_voice_interface(chat_key)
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
<div style="display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:6px;margin-bottom:2px">
    <h1 style="margin:0;font-size:20px">🏢 Agent IA V10 - Audit & Corroboration</h1>
</div>
<div class="ia-badge">🧠 4-6 sources · Analyse sémantique · Temps adaptatif</div>
""", unsafe_allow_html=True)

tab1, tab2, tab3 = st.tabs(["🔍 Recherche Unitaire", "📁 Traitement en Lot", "💬 Assistant IA"])

# ══════════════════════════════════════════════════════════════
#  ONGLET 1 : Recherche Unitaire
# ══════════════════════════════════════════════════════════════
with tab1:
    st.markdown("<div class='card'>", unsafe_allow_html=True)
    col1, col2 = st.columns([2, 2])
    with col1:
        search_siren = st.text_input("SIREN (9 chiffres)", placeholder="ex: 775733835")
        search_raison = st.text_input("Raison sociale", placeholder="ex: TOTAL SE")
    with col2:
        free_text = st.text_area("Coller un extrait (Kbis, fiche...)", height=80,
                                 help="L'IA extraira SIREN, adresse, forme...")
    launch_btn = st.button("🔍 Vérifier", type="primary")
    st.markdown("</div>", unsafe_allow_html=True)

    if launch_btn:
        excel_row = {"siren": search_siren.strip() if search_siren else None,
                     "raison_sociale": search_raison.strip() if search_raison else None}
        if free_text.strip():
            with st.spinner("Extraction IA..."):
                extracted = extract_from_free_text(free_text)
                for k in ("siren", "raison_sociale", "siret", "forme_juridique", "adresse", "statut"):
                    if extracted.get(k): excel_row[k] = extracted[k]
                if any(extracted.get(k) for k in ("siren", "raison_sociale", "siret")):
                    with st.expander("Données extraites"):
                        st.json({k: v for k, v in extracted.items() if k != "_llm_source" and v})
        if not excel_row.get("siren") and not excel_row.get("raison_sociale"):
            st.error("Saisissez un SIREN, une raison sociale, ou collez un texte.")
        else:
            with st.spinner("Interrogation des sources..."):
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
#  ONGLET 2 : Traitement en Lot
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
                                er = {"raison_sociale": rv, "siren": sv, "siret": None,
                                      "adresse": str(row.get("Adresse","")) if "Adresse" in df.columns and pd.notna(row.get("Adresse")) else None,
                                      "forme_juridique": str(row.get("Forme légale","")) if "Forme légale" in df.columns else None}
                                if idx > 0: time.sleep(1.0)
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
#  ONGLET 3 : Assistant IA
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

st.markdown("<div class='footer'>Agent IA Audit V10 — Evoriel 2026</div>", unsafe_allow_html=True)
