"""
Agent IA Audit Entreprises — V3 🚀
====================================
Améliorations V3 :
  - Stealth-browser (ULTRA_STEALTH_JS) anti-détection Playwright
  - curl_cffi (TLS Chrome 131) pour les appels API
  - Mode test intégré
  - Tous les correctifs V2 (adresse, formes juridiques, NoneType, etc.)
  - Navigation privée + fingerprint randomisé

Usage :
  streamlit run app_V3.py
  python app_V3.py --test SIREN   → test scraping en ligne de commande
"""

import streamlit as st
import streamlit.components.v1 as components
import pandas as pd
import time, os, re, sys, json, tempfile, random, asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from core.llm_helper import extract_from_free_text, generate_summary, chat_about_company
from core.comparator import compare_company
from core.normalizer import normalize_forme_juridique
from core.stealth_manager import patch_playwright_page, stealth_browser_context, StealthAPI
from export.excel_exporter import export_to_excel

from connectors.base import EMPTY_RESULT_TEMPLATE

try:
    from config import MAX_BATCH_SIZE, PRIVATE_BROWSING
except ImportError:
    MAX_BATCH_SIZE = 50
    PRIVATE_BROWSING = True

# ── Constantes ──────────────────────────────────────────────
SOURCES_ORDER = ["Infogreffe", "Pappers", "INSEE", "INPI", "entreprises.gouv.fr", "data.gouv.fr"]

# ── Page Streamlit ──────────────────────────────────────────
st.set_page_config(
    page_title="Agent Audit Entreprises V3",
    page_icon="🕵️",
    layout="wide",
    initial_sidebar_state="expanded",
)

with st.sidebar:
    st.image("https://cdn-icons-png.flaticon.com/512/3252/3252994.png", width=80)
    st.markdown("## Agent IA Audit V3")
    st.markdown("---")
    st.markdown("ℹ️ **Conception & Développement :**")
    st.markdown("© **Najd BEN THABET** — *Expert Comptable*")
    st.markdown("---")
    st.markdown("### 🧠 Moteur IA Actif")
    st.markdown("---")
    st.markdown("**🛡️ Protection anti-détection :**")
    st.markdown("- ULTRA_STEALTH_JS (stealth-browser)")
    st.markdown("- TLS impersonation (curl_cffi)")
    st.markdown("- Navigation privée + fingerprint")
    st.markdown("---")
    st.caption("Version 3.0 — Stealth scraping & Anti-bot")

st.markdown("""
<style>
    .verdict-conforme { color: #00C896; font-weight: bold; }
    .verdict-corriger { color: #FFB347; font-weight: bold; }
    .verdict-inconnu  { color: #FF4B4B; font-weight: bold; }
    .card { background-color: #1A1F2E; padding: 1.5rem; border-radius: 0.5rem; border: 1px solid #2D3748; margin-bottom: 1rem; }
    .metric-card { background-color: #2D3748; padding: 1rem; border-radius: 0.5rem; text-align: center; border-left: 5px solid #00C896; }
    .stDataFrame td[data-testid="stTableCell"] { cursor: copy !important; }
    .badge-stealth { background-color: #2D3748; color: #63B3ED; padding: 2px 8px; border-radius: 4px; font-size: 11px; }
</style>
""", unsafe_allow_html=True)


# ── Connecteurs Stealth ─────────────────────────────────────
class StealthInfogreffeConnector:
    SOURCE_NAME = "Infogreffe"

    def empty_result(self, url=None, erreur=None):
        r = EMPTY_RESULT_TEMPLATE.copy()
        r["source"] = self.SOURCE_NAME; r["url_source"] = url
        r["date_extraction"] = datetime.now().isoformat(); r["erreur"] = erreur
        return r

    def fetch_company(self, siren, raison_sociale=None):
        siren = self._fmt_siren(siren)
        if not siren:
            return self.empty_result(erreur="SIREN requis")
        try:
            return _run_async(self._scrape(siren))
        except Exception as e:
            return self.empty_result(erreur=str(e))

    def _fmt_siren(self, s):
        if not s: return None
        s = str(s).strip().replace(" ","")
        return s if len(s)==9 and s.isdigit() else None

    async def _scrape(self, siren):
        from playwright.async_api import async_playwright
        url = f"https://www.infogreffe.fr/entreprise/{siren}"
        await asyncio.sleep(random.uniform(3, 8))
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True, args=["--no-sandbox","--disable-blink-features=AutomationControlled","--incognito"])
            context = await stealth_browser_context(browser)
            page = await context.new_page()
            await patch_playwright_page(page, private=PRIVATE_BROWSING)
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await asyncio.sleep(2)
                content = await page.content()
            except Exception as e:
                await browser.close(); return self.empty_result(url=url, erreur=str(e))
            await browser.close()
            return self._parse_html(content, siren, url)

    def _parse_html(self, content, siren, url):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(content, "lxml")
        text = soup.get_text(" ", strip=True)
        raison = None
        for sel in ["h1", ".denomination", ".company-name"]:
            el = soup.select_one(sel)
            if el and len(el.get_text(strip=True))>2:
                raison = el.get_text(strip=True); break
        if not raison:
            match = re.search(r'(infogreffe|entreprise)\s+(.*?)(?:-|\||siret)', text[:500], re.I)
            if match: raison = match.group(2).strip()
        statut = "actif" if re.search(r'en activit|active|immatricul', text, re.I) else None
        if re.search(r'radi.e|ferm.e|dissolution', text, re.I): statut = "cessé"
        forme = None
        for lab in ["forme juridique", "statut juridique", "nature juridique"]:
            m = re.search(lab + r'\s*:?\s*([^\n]{2,60})', text[:2000], re.I)
            if m: forme = m.group(1).strip(); break
        adresse = None
        cp = re.search(r'\b(\d{5})\b', text)
        if cp:
            idx = text[:cp.start()].rfind(",")
            adresse = text[max(0,idx-80):cp.end()+30].strip().upper() if idx>0 else text[max(0,cp.start()-100):cp.end()+30].strip().upper()
        return {
            "raison_sociale": raison, "siren": siren, "siret_siege": None,
            "forme_juridique": forme, "adresse_siege": adresse, "statut": statut,
            "date_creation": None, "date_fermeture": None,
            "capital_social": None, "code_ape": None, "etablissements": [],
            "source": self.SOURCE_NAME, "url_source": url,
            "date_extraction": datetime.now().isoformat(), "erreur": None,
        }


class StealthPappersConnector:
    SOURCE_NAME = "Pappers"

    def empty_result(self, url=None, erreur=None):
        r = EMPTY_RESULT_TEMPLATE.copy()
        r["source"] = self.SOURCE_NAME; r["url_source"] = url
        r["date_extraction"] = datetime.now().isoformat(); r["erreur"] = erreur
        return r

    def fetch_company(self, siren, raison_sociale=None):
        siren = self._fmt_siren(siren)
        if not siren:
            return self.empty_result(erreur="SIREN requis")
        try:
            return _run_async(self._scrape(siren))
        except Exception as e:
            return self.empty_result(erreur=str(e))

    def _fmt_siren(self, s):
        if not s: return None
        s = str(s).strip().replace(" ","")
        return s if len(s)==9 and s.isdigit() else None

    async def _scrape(self, siren):
        from playwright.async_api import async_playwright
        url = f"https://www.pappers.fr/entreprise/{siren}"
        await asyncio.sleep(random.uniform(3, 8))
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True, args=["--no-sandbox","--disable-blink-features=AutomationControlled","--incognito"])
            context = await stealth_browser_context(browser)
            page = await context.new_page()
            await patch_playwright_page(page, private=PRIVATE_BROWSING)
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=30000)
                await asyncio.sleep(2)
                content = await page.content()
            except Exception as e:
                await browser.close(); return self.empty_result(url=url, erreur=str(e))
            await browser.close()
            return self._parse_html(content, siren, url)

    def _parse_html(self, content, siren, url):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(content, "lxml")
        text = soup.get_text(" ", strip=True)
        raison = None
        h1 = soup.find("h1")
        if h1: raison = h1.get_text(strip=True) or None
        statut = "actif" if re.search(r'en activit|immatricul', text, re.I) else None
        if re.search(r'radi.e|ferm.e|dissolution', text, re.I): statut = "cessé"
        forme = None
        for lab in ["forme juridique", "statut juridique", "nature juridique"]:
            m = re.search(lab + r'\s*:?\s*([^\n]{2,60})', text[:2000], re.I)
            if m: forme = m.group(1).strip(); break
        adresse = None
        adr_match = re.search(r'(\d{1,5}\s+[A-Z][A-Za-z\s\.]+?)\s+(\d{5})\s+([A-Z][A-Za-z\s\-]+)', text[:3000])
        if adr_match:
            adresse = f"{adr_match.group(1)}, {adr_match.group(2)} {adr_match.group(3)}".upper()
        etablissements = []
        siret_pat = re.compile(r'\b(\d{14})\b')
        for table in soup.find_all("table"):
            for row in table.find_all("tr")[1:]:
                cols = row.find_all(["td","th"])
                rt = " ".join(c.get_text(strip=True) for c in cols)
                sm = siret_pat.search(rt)
                if sm:
                    st_etab = "cessé" if re.search(r"ferm|radi|clos", rt, re.I) else "actif"
                    is_siege = bool(re.search(r"si[eè]ge|principal", rt, re.I))
                    etablissements.append({
                        "siret": sm.group(1),
                        "adresse": cols[1].get_text(strip=True) if len(cols)>1 else None,
                        "est_siege": is_siege,
                        "type": "Principal" if is_siege else "Secondaire",
                        "statut": st_etab, "date_fermeture": None, "enseigne": None,
                    })
        return {
            "raison_sociale": raison, "siren": siren,
            "siret_siege": etablissements[0]["siret"] if etablissements else None,
            "forme_juridique": forme, "adresse_siege": adresse, "statut": statut,
            "date_creation": None, "date_fermeture": None,
            "capital_social": None, "code_ape": None, "etablissements": etablissements,
            "source": self.SOURCE_NAME, "url_source": url,
            "date_extraction": datetime.now().isoformat(), "erreur": None,
        }


class StealthINSEESireneConnector:
    SOURCE_NAME = "INSEE"

    def empty_result(self, url=None, erreur=None):
        r = EMPTY_RESULT_TEMPLATE.copy()
        r["source"] = self.SOURCE_NAME; r["url_source"] = url
        r["date_extraction"] = datetime.now().isoformat(); r["erreur"] = erreur
        return r

    def fetch_company(self, siren, raison_sociale=None):
        siren = self._fmt_siren(siren)
        query = siren or raison_sociale
        if not query:
            return self.empty_result(erreur="SIREN et raison sociale absents")
        url = f"https://annonces-profit.flex.workers.dev/search?q={query}"
        try:
            # curl_cffi TLS impersonation
            from curl_cffi import requests as curl_req
            resp = curl_req.get(f"https://recherche-entreprises.api.gouv.fr/search",
                                params={"q": query, "per_page": 1},
                                impersonate="chrome131", timeout=12,
                                headers={"User-Agent": "Mozilla/5.0"})
            data = resp.json()
        except ImportError:
            import requests
            resp = requests.get(f"https://recherche-entreprises.api.gouv.fr/search",
                               params={"q": query, "per_page": 1}, timeout=12)
            data = resp.json()
        except Exception as e:
            return self.empty_result(erreur=str(e))
        results = data.get("results", [])
        if not results:
            return self.empty_result(url=url, erreur="Non trouvé")
        r = results[0]; siege = r.get("siege", {}) or {}
        etablissements = []
        for etab in r.get("matching_etablissements",[]) + r.get("autres_etablissements_ouverts",[]):
            etablissements.append({
                "siret": etab.get("siret"),
                "adresse": etab.get("adresse") or etab.get("geo_adresse"),
                "est_siege": etab.get("est_siege", False),
                "statut": "actif" if etab.get("etat_administratif")=="A" else "cessé",
                "date_fermeture": etab.get("date_fermeture"), "enseigne": None,
            })
        statut = "actif" if r.get("etat_administratif")=="A" else ("cessé" if r.get("etat_administratif")=="C" else None)
        siren_retour = r.get("siren") or siren
        return {
            "raison_sociale": r.get("nom_complet") or r.get("denomination") or None,
            "siren": siren_retour,
            "siret_siege": siege.get("siret") or None,
            "forme_juridique": r.get("nature_juridique") or r.get("libelle_nature_juridique_entreprise") or None,
            "adresse_siege": siege.get("adresse") or siege.get("geo_adresse") or None,
            "statut": statut, "date_creation": r.get("date_creation") or None,
            "date_fermeture": r.get("date_cessation_activite") or None,
            "capital_social": None, "code_ape": r.get("activite_principale") or None,
            "etablissements": etablissements,
            "source": self.SOURCE_NAME,
            "url_source": f"https://avis-situation-sirene.insee.fr/avisDesituation/pdf/avis?siren={siren_retour}" if siren_retour else None,
            "date_extraction": datetime.now().isoformat(), "erreur": None,
        }

    def _fmt_siren(self, s):
        if not s: return None
        s = str(s).strip().replace(" ","")
        return s if len(s)==9 and s.isdigit() else None


def _run_async(coro):
    """Execute une coroutine depuis un contexte synchrone (compatible avec boucle existante)."""
    try:
        loop = asyncio.get_running_loop()
        if loop.is_running():
            import threading
            result = []
            def run_in_thread():
                new_loop = asyncio.new_event_loop()
                asyncio.set_event_loop(new_loop)
                result.append(new_loop.run_until_complete(coro))
                new_loop.close()
            t = threading.Thread(target=run_in_thread, daemon=True)
            t.start()
            t.join()
            return result[0] if result else None
    except RuntimeError:
        pass
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(coro)
    finally:
        loop.close()

def get_stealth_connectors():
    return [
        StealthInfogreffeConnector(),
        StealthPappersConnector(),
        StealthINSEESireneConnector(),
    ]


# ── Helpers d'affichage (V2 amélioré) ───────────────────────
def _clean_adresse(adr):
    if not adr: return None
    adr = str(adr).strip()
    adr = re.sub(r'\s*SIRET\s*:?\s*[\d\s]{11,}\s*$', '', adr, flags=re.I)
    adr = re.sub(r'\s*[\d\s]{11,}\s*$', '', adr)
    adr = re.sub(r'SIRET\s*:?\s*[\d\s]{11,}', '', adr, flags=re.I)
    return adr.strip() or None

def _format_forme(value):
    if not value: return None
    norm = normalize_forme_juridique(value)
    return norm if norm else str(value).strip().upper()

def render_interactive_table(df, error_cells=None):
    if error_cells is None: error_cells = {}
    html = """
    <style>
        .table-wrapper { max-height: 600px; overflow-y: auto; border-radius: 8px; border: 1px solid #2D3748; margin-bottom: 1rem; }
        .table-wrapper::-webkit-scrollbar { width: 8px; }
        .table-wrapper::-webkit-scrollbar-track { background: #1A202C; }
        .table-wrapper::-webkit-scrollbar-thumb { background: #4A5568; border-radius: 4px; }
        .custom-table { width: 100%; border-collapse: separate; border-spacing: 0; font-family: 'Inter', sans-serif; color: #E2E8F0; background-color: #1A202C; }
        .custom-table thead { position: sticky; top: 0; z-index: 10; }
        .custom-table th { background-color: #2D3748; padding: 12px; text-align: left; border-bottom: 2px solid #4A5568; font-weight: 600; white-space: nowrap; }
        .custom-table td { padding: 10px 12px; border-bottom: 1px solid #2D3748; cursor: copy; transition: all 0.2s; }
        .custom-table tr:hover td { background-color: #2A3342; }
        .custom-table td.copied { border: 2px solid #00C896 !important; background-color: rgba(0, 200, 150, 0.1) !important; color: #00C896; font-weight: bold; }
        .custom-table td.error-cell { border: 2px solid #FF4B4B !important; background-color: rgba(255, 75, 75, 0.1) !important; }
        .source-excel td { background-color: rgba(43, 108, 176, 0.2) !important; font-weight: bold; }
        .copy-toast { position: fixed; top: 20px; right: 20px; background: #00C896; color: white; padding: 10px 20px; border-radius: 5px; font-weight: bold; opacity: 0; transition: opacity 0.3s; pointer-events: none; z-index: 9999; }
    </style>
    <div id="toast" class="copy-toast">Copie !</div>
    <div class="table-wrapper"><table class="custom-table"><thead><tr>"""
    for col in df.columns:
        html += f"<th>{col}</th>"
    html += "</tr></thead><tbody>"
    for idx, row in df.iterrows():
        is_excel = (row.get("Source") == "Excel")
        html += f"<tr class='{'source-excel' if is_excel else ''}'>"
        for col in df.columns:
            val = str(row[col]) if pd.notna(row[col]) and row[col] is not None else ""
            cls = "error-cell " if (idx, col) in error_cells else ""
            if col == "URL" and val:
                html += f"<td><a href='{val}' target='_blank' style='color:#63B3ED;'>Ouvrir</a></td>"
            elif not val:
                html += f"<td class='{cls.strip()}'>-</td>"
            else:
                onclick = f"navigator.clipboard.writeText(`{val.replace('`','\\`')}`);this.classList.add('copied');setTimeout(()=>this.classList.remove('copied'),1000);document.getElementById('toast').style.opacity=1;setTimeout(()=>document.getElementById('toast').style.opacity=0,1500)"
                html += f"<td class='{cls.strip()}' onclick=\"{onclick}\">{val}</td>"
        html += "</tr>"
    html += "</tbody></table></div><p style='color:#A0AEC0;font-size:13px;'>Cliquez sur une cellule pour copier</p>"
    components.html(html, height=150+min(len(df),10)*45, scrolling=True)

def display_result(res, processing_time=0):
    cmp = res["comparison"]; verdict = cmp["verdict_global"]
    fields_cmp = cmp.get("fields", {})
    vmap = {"CORRECTE":("verdict-conforme","\u2705"),"\u00c0 CORRIGER":("verdict-corriger","\u26a0\ufe0f"),"NON TROUV\u00c9":("verdict-inconnu","\u2753")}
    color, emoji = vmap.get(verdict, ("verdict-inconnu","\u2753"))
    col_h1, col_h2 = st.columns([3,1])
    with col_h1:
        st.markdown(f"### {emoji} Verdict : <span class='{color}'>{verdict}</span>", unsafe_allow_html=True)
    with col_h2:
        if processing_time > 0:
            tg = round(20.0 - (processing_time/60), 1)
            st.markdown(f"<div class='metric-card'>Temps gagne<br><b>~ {tg} min</b></div>", unsafe_allow_html=True)
    st.info(f"**Resume Agent :** {res['resume']}")
    st.markdown("#### Comparaison detaillee")
    excel = res["excel_row"]
    table_data = []
    COLS = ["Source","Raison Sociale","SIREN","SIRET Siege","Forme","Adresse","Statut","Nb Etablissements","URL"]
    CMP_FIELDS = {"Raison Sociale":"raison_sociale","SIREN":"siren","SIRET Siege":"siret_siege","Forme":"forme_juridique","Adresse":"adresse_siege","Statut":"statut"}
    table_data.append({"Source":"\U0001f4c4 Excel","Raison Sociale":excel.get("raison_sociale"),"SIREN":excel.get("siren"),"SIRET Siege":excel.get("siret"),"Forme":_format_forme(excel.get("forme_juridique")),"Adresse":_clean_adresse(excel.get("adresse")),"Statut":excel.get("statut"),"Nb Etablissements":None,"URL":None})
    src_dict = res["source_results"]
    for src in SOURCES_ORDER:
        sd = src_dict.get(src, {})
        etabs = sd.get("etablissements") or []
        table_data.append({"Source":src,"Raison Sociale":sd.get("raison_sociale"),"SIREN":sd.get("siren"),"SIRET Siege":sd.get("siret_siege"),"Forme":_format_forme(sd.get("forme_juridique")),"Adresse":_clean_adresse(sd.get("adresse_siege")),"Statut":sd.get("statut"),"Nb Etablissements":len(etabs) if etabs else 0,"URL":sd.get("url_source")})
    df = pd.DataFrame(table_data, columns=COLS)
    error_cells = {}
    for idx, rd in enumerate(table_data):
        source = rd["Source"]
        if "Excel" in source: continue
        for cn, fk in CMP_FIELDS.items():
            if fk in fields_cmp:
                for ec in fields_cmp[fk].get("ecarts",[]):
                    if ec.startswith(source+" :"): error_cells[(idx, cn)] = True
    render_interactive_table(df, error_cells)
    st.markdown("<br>#### Etablissements detectes", unsafe_allow_html=True)
    col_f1, col_f2, col_f3 = st.columns(3)
    with col_f1: f_statut = st.radio("Statut :",["Tous","Actifs","Fermes"], horizontal=True, index=0, key="v3_etab_statut")
    with col_f2: f_type = st.radio("Type :",["Tous","Principal","Secondaire"], horizontal=True, index=0, key="v3_etab_type")
    with col_f3: f_src = st.selectbox("Source :", ["Toutes"]+SOURCES_ORDER)
    etabs_data = []
    for src in SOURCES_ORDER:
        sd = src_dict.get(src, {})
        for et in (sd.get("etablissements") or []):
            if et is None: continue
            sv = (et.get("statut") or "").lower()
            is_siege = et.get("est_siege") or (et.get("type") or "").lower() == "principal"
            ts = "Principal" if is_siege else "Secondaire"
            if f_statut=="Actifs" and sv!="actif": continue
            if f_statut=="Fermes" and sv!="cesse": continue
            if f_type!="Tous" and ts!=f_type: continue
            if f_src!="Toutes" and src!=f_src: continue
            etabs_data.append({"Source":src,"SIRET":et.get("siret"),"Adresse":et.get("adresse"),"Etablissement":ts,"Statut":"\U0001f7e2 Actif" if sv=="actif" else "\U0001f534 Ferme","Date Fermeture":et.get("date_fermeture") or "","_is_siege":is_siege})
    if etabs_data:
        df_e = pd.DataFrame(etabs_data)
        sdf = df_e.drop(columns=["_is_siege"]).style.apply(lambda r: ["font-weight:bold;background-color:rgba(255,255,255,0.05)"]*len(r) if r["_is_siege"] else [""]*len(r) if "_is_siege" in r.index else [""]*len(r), axis=1)
        st.dataframe(sdf, use_container_width=True, hide_index=True)
    else:
        st.info("Aucun etablissement")


# ── Moteur de recherche ─────────────────────────────────────
def process_company(excel_row):
    siren = excel_row.get("siren"); raison = excel_row.get("raison_sociale")
    connectors = get_stealth_connectors()
    source_results = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        futures = {ex.submit(c.fetch_company, siren, raison):c for c in connectors}
        for f in as_completed(futures):
            try: source_results.append(f.result())
            except Exception as e: source_results.append(futures[f].empty_result(erreur=str(e)))
    comparison = compare_company(excel_row, source_results)
    resume_llm = generate_summary(comparison, raison or siren or "Inconnue")
    return {"excel_row":excel_row,"source_results":{r["source"]:r for r in source_results},"comparison":comparison,"resume":resume_llm}


# ── Interface Streamlit ─────────────────────────────────────
st.title("Agent IA V3 — Audit & Corroboration Stealth")
st.markdown("Verification automatique avec **anti-detection embarque** (ULTRA_STEALTH_JS + curl_cffi TLS)")

tab1, tab2 = st.tabs(["Recherche Unitaire", "Traitement en Lot (Excel)"])

with tab1:
    st.markdown("<div class='card'>", unsafe_allow_html=True)
    st.subheader("Verification d'une entreprise")
    col1, col2 = st.columns(2)
    with col1:
        search_siren = st.text_input("N SIREN (9 chiffres)")
        search_raison = st.text_input("Raison Sociale")
    with col2:
        st.write("Ou coller un texte libre (Kbis) :")
        free_text = st.text_area("Texte libre", height=100)
    if st.button("Lancer la verification unitaire", type="primary"):
        excel_row = {"siren":search_siren.strip() if search_siren else None,"raison_sociale":search_raison.strip() if search_raison else None}
        if free_text.strip():
            with st.spinner("Interpretation IA..."):
                ext = extract_from_free_text(free_text)
                if ext.get("siren"): excel_row["siren"]=ext["siren"]
                if ext.get("raison_sociale"): excel_row["raison_sociale"]=ext["raison_sociale"]
                if ext.get("siret"): excel_row["siret"]=ext["siret"]
                if ext.get("forme_juridique"): excel_row["forme_juridique"]=ext["forme_juridique"]
                if ext.get("adresse"): excel_row["adresse"]=ext["adresse"]
                if ext.get("statut"): excel_row["statut"]=ext["statut"]
        if not excel_row.get("siren") and not excel_row.get("raison_sociale"):
            st.error("Saisissez un SIREN ou une Raison Sociale")
        else:
            with st.spinner("Scraping stealth 3 sources..."):
                start = time.time()
                result = process_company(excel_row)
                elapsed = time.time() - start
                st.session_state["v3_last_result"] = result
                st.session_state["v3_last_time"] = elapsed
    st.markdown("</div>", unsafe_allow_html=True)
    if "v3_last_result" in st.session_state:
        st.markdown("<hr>", unsafe_allow_html=True)
        display_result(st.session_state["v3_last_result"], st.session_state.get("v3_last_time",0))
        if st.button("Telecharger rapport Excel"):
            fd, path = tempfile.mkstemp(suffix=".xlsx"); os.close(fd)
            export_to_excel([st.session_state["v3_last_result"]], path, "V3")
            with open(path,"rb") as f:
                st.download_button("Telecharger", f, file_name="Rapport_V3.xlsx")
        if prompt := st.chat_input("Posez une question sur ce dossier..."):
            st.chat_message("user").write(prompt)
            with st.spinner("..."):
                resp = chat_about_company(prompt, st.session_state["v3_last_result"], st.session_state.get("v3_chat",[]))
            st.chat_message("assistant").write(resp)

with tab2:
    st.markdown("<div class='card'>", unsafe_allow_html=True)
    st.subheader("Analyse en masse")
    st.write(f"Limite : **{MAX_BATCH_SIZE} lignes**")
    uploaded = st.file_uploader("Fichier FRS (Excel)", type=["xlsx"])
    if uploaded is not None:
        try:
            df = pd.read_excel(uploaded, nrows=MAX_BATCH_SIZE+10)
            if len(df)>MAX_BATCH_SIZE:
                st.warning(f"{len(df)} lignes -> {MAX_BATCH_SIZE} traitees"); df=df.head(MAX_BATCH_SIZE)
            col_siren = next((c for c in df.columns if "siren" in c.lower()), None)
            col_rs = next((c for c in df.columns if "soci" in c.lower() or "raison" in c.lower()), None)
            if not col_siren and not col_rs:
                st.error("Colonne SIREN ou Societe introuvable")
            else:
                st.dataframe(df.head(5), hide_index=True)
                if st.button("Lancer le lot", type="primary"):
                    results = []; start = time.time()
                    with st.status("Traitement...", expanded=True) as status:
                        bar = st.progress(0)
                        for idx, row in df.iterrows():
                            sv = str(row.get(col_siren,"")).strip() if col_siren else None
                            if sv and sv.endswith('.0'): sv=sv[:-2]
                            rv = str(row.get(col_rs,"")).strip() if col_rs else None
                            bar.progress((idx)/len(df))
                            er = {"raison_sociale":rv,"siren":sv,"siret":None,"adresse":None,"statut":None,"forme_juridique":None}
                            res = process_company(er)
                            results.append(res)
                        bar.progress(1.0); status.update(label="Termine !", state="complete")
                    elapsed = time.time()-start
                    st.success(f"{len(results)} entreprises en {round(elapsed,1)}s. Temps economise ~{round(len(results)*20-elapsed/60,1)} min")
                    fd, path = tempfile.mkstemp(suffix=".xlsx"); os.close(fd)
                    export_to_excel(results, path, "V3 Lot")
                    with open(path,"rb") as f:
                        st.download_button("Telecharger", f, file_name=f"Audit_V3_Lot.xlsx")
        except Exception as e:
            st.error(f"Erreur : {e}")
    st.markdown("</div>", unsafe_allow_html=True)

st.markdown("---")
st.markdown("<div style='text-align:center;color:gray;'><small>Najd BEN THABET - Agent IA V3</small></div>", unsafe_allow_html=True)


# ── Mode CLI test ───────────────────────────────────────────
if __name__ == "__main__" and "--test" in sys.argv:
    import asyncio
    test_siren = sys.argv[sys.argv.index("--test")+1] if len(sys.argv) > sys.argv.index("--test")+1 else "612042051"
    print(f"Test V3 avec SIREN: {test_siren}")
    print("="*60)

    async def test_scrape():
        from playwright.async_api import async_playwright
        print("1. Test ULTRA_STEALTH_JS...")
        from stealth_browser.stealth import ULTRA_STEALTH_JS
        print(f"   OK - {len(ULTRA_STEALTH_JS)} bytes")
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True, args=["--no-sandbox","--incognito"])
            context = await stealth_browser_context(browser)
            page = await context.new_page()
            await patch_playwright_page(page)
            await page.goto(f"https://www.pappers.fr/entreprise/{test_siren}", wait_until="domcontentloaded", timeout=30000)
            await asyncio.sleep(2)
            title = await page.title()
            text = await page.evaluate("() => document.body.innerText")
            blocked = "captcha" in text.lower() or "turnstile" in text.lower()
            has_data = test_siren in text or "DRIEUX" in text or "COMBALUZIER" in text
            print(f"   Title: {title}")
            print(f"   Bloque: {blocked}")
            print(f"   Donnees trouvees: {has_data}")
            await browser.close()

        print("\n2. Test curl_cffi TLS impersonation...")
        from curl_cffi import requests as curl_req
        resp = curl_req.get(
            f"https://recherche-entreprises.api.gouv.fr/search",
            params={"q": test_siren, "per_page": 1},
            impersonate="chrome131",
        )
        data = resp.json()
        results = data.get("results", [])
        if results:
            r = results[0]
            print(f"   Raison: {r.get('nom_complet')}")
            print(f"   SIREN: {r.get('siren')}")
            print(f"   Statut: {r.get('etat_administratif')}")
        else:
            print("   Aucun resultat")

        print("\n3. Test connecteur StealthInfogreffe...")
        conn = StealthInfogreffeConnector()
        res = conn.fetch_company(test_siren)
        print(f"   Raison: {res.get('raison_sociale')}")
        print(f"   Forme: {res.get('forme_juridique')}")
        print(f"   Statut: {res.get('statut')}")
        print(f"   Erreur: {res.get('erreur')}")

        print("\n4. Test connecteur StealthPappers...")
        conn2 = StealthPappersConnector()
        res2 = conn2.fetch_company(test_siren)
        print(f"   Raison: {res2.get('raison_sociale')}")
        print(f"   Forme: {res2.get('forme_juridique')}")
        print(f"   Etablissements: {len(res2.get('etablissements') or [])}")
        print(f"   Erreur: {res2.get('erreur')}")

        print("\n5. Test connecteur INSEE (curl_cffi)...")
        conn3 = StealthINSEESireneConnector()
        res3 = conn3.fetch_company(test_siren)
        print(f"   Raison: {res3.get('raison_sociale')}")
        print(f"   Forme: {_format_forme(res3.get('forme_juridique'))}")
        print(f"   Etablissements: {len(res3.get('etablissements') or [])}")

        print("\n=== TEST TERMINE ===")

    asyncio.run(test_scrape())
