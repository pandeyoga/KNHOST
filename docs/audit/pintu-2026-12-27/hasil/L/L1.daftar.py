"""Penyebut lensa L1: semua cetakan, unduhan, pesan keluar, halaman publik, dan teks aturan berangka.

Cara jalan (dari akar repo): python docs/audit/pintu-2026-12-27/hasil/L/L1.daftar.py > docs/audit/pintu-2026-12-27/hasil/L/L1.daftar.json
Tujuh kelompok, enam pertama dibaca skrip dari kode:
  R = jenis cetak di DOC_REGISTRY (backend/services/pdf_resolvers.py)
  S = rute server yang membalas berkas/halaman (PDF, HTML, CSV, XLSX, ZPL), tanpa rute yang hanya mengembalikan lampiran unggahan
  D = dataset Pusat Export
  K = cetakan/unduhan yang dirakit di layar (printHTML, openPrint, window.print, buildCsv/exportConfig, .txt)
  P = pesan keluar ke orang luar atau WhatsApp/email/push, dan naskah yang disalin
  T = teks berisi angka aturan (hari, %, jam, kg, yard, "minimal/maksimal N") di backend dan layar yang BUKAN pesan "alasan minimal N huruf"
  H = halaman publik (ditulis tangan sesudah membaca App.js dan main router)
"""
import ast
import glob
import json
import re

items = []


def add(id_, jenis, nama, asal):
    items.append({"id": id_, "jenis": jenis, "nama": nama, "asal": asal})


# R
s = open("backend/services/pdf_resolvers.py").read()
blok = s[s.index("\nDOC_REGISTRY = {"):]
base = s[: s.index("\nDOC_REGISTRY = {")].count("\n") + 1
for m in re.finditer(r'^    "([a-z_]+)":\s*\{"label": "([^"]+)"', blok, re.M):
    add(f"R-{m.group(1)}", "cetak_registri", m.group(2), f"backend/services/pdf_resolvers.py:{base + blok[:m.start()].count(chr(10))}")

# S
pat = re.compile(r'@(\w+)\.(get|post|put|delete|patch)\(\s*["\']([^"\']*)["\']', re.S)
KELUAR = re.compile(r"StreamingResponse|FileResponse|HTMLResponse|application/pdf|text/csv|spreadsheetml|_xlsx_response\(|_csv_response\(|/zpl|designer_kpi_report_pdf|inspection_pdf|unduh_pdf|surat-jalan|labels/|Content-Disposition")
LAMPIRAN = re.compile(r"/(attachments|photo|photos|foto|files|lampiran|references|evidence|media|berkas|jejak)(/|$|\")|chat$|closing-pack$|statement-import|/perjalanan/|surat-jalan/\{(order|shipment)_id\}/(rancang|terbit|batal)|ai/feedback$|inventory/movement-report/(check|rows)")
for f in sorted(glob.glob("backend/routers/*.py")):
    t = open(f).read()
    ms = list(pat.finditer(t))
    pre = re.search(r'APIRouter\([^)]*prefix\s*=\s*["\']([^"\']+)', t)
    pre = pre.group(1) if pre else ""
    for i, m in enumerate(ms):
        body = t[m.start(): ms[i + 1].start() if i + 1 < len(ms) else len(t)]
        path = pre + m.group(3)
        if KELUAR.search(body) and not LAMPIRAN.search(path):
            ln = t[: m.start()].count("\n") + 1
            add(f"S-{f.split('/')[-1][:-3]}:{ln}", "rute_berkas", f"{m.group(2).upper()} {path}", f"{f}:{ln}")

# D
for f in ("backend/services/export_registry.py", "backend/services/export_registry_more.py", "backend/services/export_registry_wms.py"):
    for i, l in enumerate(open(f), 1):
        m = re.search(r'^\s*\{\*?\*?.*?"id": "([a-z_0-9]+)", "label": "([^"]+)"', l) or re.search(r'^\s*S\("([a-z_0-9]+)", "([^"]+)"', l)
        if m:
            add(f"D-{m.group(1)}", "dataset_ekspor", m.group(2), f"{f}:{i}")

# K
for f in sorted(glob.glob("frontend/src/**/*.js*", recursive=True)):
    if "__tests__" in f or "/components/ui/" in f:
        continue
    t = open(f).read()
    for i, l in enumerate(t.split("\n"), 1):
        l2 = l.split("//")[0] if "http" not in l else l
        if re.search(r"\b(printHTML|openPrint)\((?!title|html)|window\.print\(\)|\?\.print\(\)|export (async )?function reprint|exportConfig=\{|legacyCsv=\{|downloadCsv\(csvFilename|link\.download = `label_|export (async )?function print|export const print", l2) and "import " not in l:
            if f.endswith(("components/PaginationBar.jsx", "utils/csvExport.js", "rfid/printCandidateList.js", "rfid/printerLabels.js",
                           "documents/orderPrintDocs.js")):   # mesin pager & pembantu yang namanya kebetulan berawalan print
                continue
            if f.endswith(("utils/docPrint.js", "utils/rollLabels.js")) and not re.search(r"^export (async )?(function|const) (re)?print", l):
                continue   # satu baris per fungsi cetak, bukan per baris HTML-nya
            nm = re.search(r"function ((?:re)?print\w+)|const (print\w+)", l)
            add(f"K-{f.split('src/')[1]}:{i}", "cetak_unduh_layar", (nm and (nm.group(1) or nm.group(2))) or l.strip()[:90], f"{f}:{i}")

# P
for f in sorted(glob.glob("frontend/src/**/*.js*", recursive=True)):
    if "__tests__" in f:
        continue
    for i, l in enumerate(open(f), 1):
        if re.search(r"wa\.me/|mailto:|clipboard\.writeText\(|(?<!const )\b(waUrl|waLink|waShareLink|copyText|salinTeks|copyDocLink)\((?!phone\b|text\b|number\b)", l) and "import " not in l and "export function" not in l and not l.strip().startswith(("*", "//", "/**")):
            add(f"P-{f.split('src/')[1]}:{i}", "pesan_keluar", l.strip()[:110], f"{f}:{i}")
for f in sorted(glob.glob("backend/services/**/*.py", recursive=True)) + sorted(glob.glob("backend/routers/*.py")):
    t = open(f).read()
    for m in re.finditer(r"^\s*(?:res|send_res|out|r)?\s*=?\s*(?:return )?await [\w.]*\.?(send_message|send_document|send_template|send)\((?!sub|ro_id)", t, re.M):
        ln = t[: m.start()].count("\n") + 2
        if not re.search(r"services/(pembagian|wa/base|wa/fonnte)\.py$", f):   # kirim sela acara / penerus di dalam penyedia
            add(f"P-{f.split('backend/')[1]}:{ln}", "pesan_keluar", m.group(0).strip()[:110], f"{f}:{ln}")
    for m in re.finditer(r"^(?:async )?def (\w*(?:reminder_text|naskah|teks_ingat|digest_text|format_digest|wa_text|pesan_wa|build_text|compose_digest|compose_text)\w*)\(", t, re.M):
        ln = t[: m.start()].count("\n") + 1
        add(f"P-{f.split('backend/')[1]}:{ln}", "pesan_keluar", m.group(1), f"{f}:{ln}")

# T
ang = re.compile(r"(?<![\w.#&/-])(\d+(?:[.,]\d+)?)\s*(?:hari|persen|jam|menit|bulan|minggu|yard|meter|kg|kali|tahun)\b|(?<![\w.#&/-])(\d+(?:[.,]\d+)?)\s*%(?!\w)|(?:maksimal|minimal|paling lama|paling lambat|paling banyak|paling sedikit|batas|toleransi|tenggang|H[-+])\s*\d", re.I)
BUKAN = re.compile(r"\d+\)?\s*(huruf|karakter)|<!doctype|<style|\[\{'|^\s*%|100\s*%|0 sampai 100|0–100|1–100|minimal 1 |minimal 2 |misalnya|\bmis\.|contoh:", re.I)
for f in sorted(glob.glob("backend/**/*.py", recursive=True)):
    if re.search(r"/(tests?|tests_mem|scripts|tools|__pycache__)/|test_|_test\.py|seed|bootstrap|config_catalog|config_registry|ocr_|_ocr|ai_narrative|asisten_kerja", f):
        continue
    try:
        tree = ast.parse(open(f).read())
    except SyntaxError:
        continue
    doc = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
           and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    seen = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in doc and len(n.value) > 9 and ang.search(n.value) and not BUKAN.search(n.value):
            if n.lineno in seen:
                continue
            seen.add(n.lineno)
            add(f"T-{f.split('backend/')[1]}:{n.lineno}", "teks_aturan", " ".join(n.value.split())[:150], f"{f}:{n.lineno}")
for f in sorted(glob.glob("frontend/src/**/*.js*", recursive=True)):
    if "__tests__" in f or "/components/ui/" in f or "GuidedTour" in f:
        continue
    t = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), open(f).read(), flags=re.S)
    for i, l in enumerate(t.split("\n"), 1):
        l = re.sub(r"(^|\s)//.*", "", l)
        l = re.sub(r'className=("[^"]*"|\{`[^`]*`\}|\{[^}]*\})|style=\{\{.*?\}\}|rgba?\([^)]*\)|placeholder="[^"]*"|testId=("[^"]*"|\{`[^`]*`\})|data-testid=("[^"]*"|\{`[^`]*`\})', "", l)
        m = ang.search(l)
        if not m:
            continue
        ctx = l[max(0, m.start() - 90): m.end() + 70].strip()
        if BUKAN.search(ctx) or re.search(r"width|height|translate|calc\(|stopColor|barCategory|@keyframes|outerRadius|size-|h-\d|w-\d|cx=|gradient", ctx) or not re.search(r"[a-zA-Z]{4,}", ctx):
            continue
        add(f"T-{f.split('src/')[1]}:{i}", "teks_aturan", ctx[:150], f"{f}:{i}")

# H
for id_, nama, asal in (("H-katalog", "Halaman e-katalog untuk pelanggan /katalog/{token}", "backend/routers/ekatalog_publik.py:41"),
                        ("H-verify", "Halaman periksa tanda tangan /verify-document/{kode}", "backend/routers/esign.py:95"),
                        ("H-jejak", "QR Jejak Dokumen di setiap cetakan /jejak-dokumen/{jenis}/{id}", "backend/services/pdf_service.py:721")):
    add(id_, "halaman_publik", nama, asal)

ids = set()
for x in items:
    assert x["id"] not in ids, x["id"]
    ids.add(x["id"])
hit = {}
for x in items:
    hit[x["jenis"]] = hit.get(x["jenis"], 0) + 1
print(json.dumps({"cara": __doc__.strip(), "jumlah": len(items), "per_jenis": hit, "items": items}, ensure_ascii=False, indent=0))
