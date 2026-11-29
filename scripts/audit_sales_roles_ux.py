#!/usr/bin/env python3
"""AUDIT **PERAN** — menu yang TERLIHAT vs data yang BOLEH DIBACA (semua peran).

Menutup item yang diparkir di `plan.md` §8: *"analisis akses & UI/UX sales vs
admin-sales"* — dan diperluas 2026-08-15 ke SELURUH peran karena kelas cacatnya
ternyata tidak eksklusif milik dua peran itu (bukti: `finance` tidak boleh membaca
`/ar/aging` padahal Aging Piutang adalah menunya sendiri; `warehouse` tidak boleh
membaca `/suppliers` padahal ia yang membuat RFQ & Permintaan Pembelian).

DUA KELAS CACAT YANG DIJAGA
===========================
1. **LAYAR/PANEL MATI** — menunya muncul, diklik, lalu datanya `403`.
   · *layar mati*  : SEMUA endpoint layar itu 403 → layar tak ada gunanya.
   · *panel mati*  : SEBAGIAN endpoint 403 → layar terbuka, satu panel/dropdown
     kosong tanpa penjelasan. Sampai 2026-08-15 kelas ini hanya "peringatan kuning"
     dan itulah sebabnya 11 kasus nyata bisa hidup berbulan-bulan, termasuk yang
     paling mahal: `finance` membuka **Kasus Keuangan** dan SELURUH referensinya
     (playbook, alasan, kebijakan, pelanggan, rekening) kosong hanya karena satu
     `GET /suppliers` 403 ikut di dalam `Promise.all` yang sama. Sekarang MEMERAH.
2. **IZIN YATIM** — izin tulis diberikan di matriks tetapi tak ada satu pun layar
   yang bisa dijangkau peran itu yang memanggil endpoint bersangkutan. Wewenangnya
   ada di kertas, tidak ada di layar. Dilaporkan sebagai INDIKASI (tidak memerah):
   sebagian jalur sah lahir dari aksi berparameter/modal yang tak bisa dipetakan
   statis, jadi keputusan cabut-izin/buka-pintu tetap milik pemilik.

Gate `check_nav_map.py` memeriksa navigasi terhadap dirinya sendiri; gate isolasi
memeriksa kebocoran antar badan usaha. **Tidak ada** yang memeriksa "menu ini
benar-benar bisa dipakai oleh peran yang melihatnya" — itulah lubang yang diisi
berkas ini.

CARA KERJA (semuanya dari kode & HTTP nyata, tanpa daftar tebakan)
------------------------------------------------------------------
1. Menu yang terlihat per peran → `navStructure.js` + overlay `ROLE_NAV` lewat
   `check_nav_map.reachable_ids()` (SSOT yang sama dengan sidebar & deep-link),
   ditambah tab hub dari `config/hubTabs.js`.
2. Layar → berkas komponen → `AppViewRouter.jsx`.
3. Endpoint yang dipakai layar itu → `axios.get(...)` di berkas layar **dan**
   komponen lokal yang ia impor (transitif, 2 tingkat).
4. Endpoint diketuk sungguhan dengan token tiap peran (`X-Entity-Id: ent_ksc`).
   `403` = ditolak izin. `404/400/409` = izin LOLOS (dokumennya saja tak ada).
5. Izin yatim → peta `(modul, aksi) → endpoint` dibaca STATIK dari
   `backend/routers/*.py` (`require_permission` / `require_any_permission`), lalu
   dicocokkan dengan seluruh panggilan axios (semua metode) di layar peran itu.

Usage:
    python scripts/audit_sales_roles_ux.py             # ringkas (semua peran)
    python scripts/audit_sales_roles_ux.py -v          # + daftar endpoint & izin yatim
    python scripts/audit_sales_roles_ux.py --roles sales,sales_admin
    python scripts/audit_sales_roles_ux.py --json      # untuk pipa/CI
    python scripts/audit_sales_roles_ux.py --self-test  # bukti-merah (tanpa backend)
"""
import argparse
import json
import os
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "frontend/src"
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "backend"))

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / "backend/.env")
except Exception:  # noqa: BLE001
    pass

import httpx  # noqa: E402
import check_nav_map as nav  # noqa: E402

sys.path.insert(0, str(ROOT / "scripts" / "guardrails"))
from _common import run_with_restore  # noqa: E402

BASE = os.environ.get("POC_BASE", "http://localhost:8001")
PWD = "demo12345"
ENT = "ent_ksc"
G, R, Y, B, DIM, X = ("\033[92m", "\033[91m", "\033[93m", "\033[1m", "\033[2m",
                      "\033[0m")

#: G2-C2 (SW-01) — peran yang disapu = SEMUA peran bawaan matriks (`DEFAULT_PERMISSIONS`, 13), bukan daftar tulisan
#: tangan (dulu 7 peran: md, md_quality, qc, sample_admin, warehouse_admin, driver tidak pernah tersapu padahal gate
#: menulis "SEMUA peran"). Akun: dikenal → akun seed berperan itu (`GET /api/users`) → akun SEMENTARA (dibuat di sini,
#: dibersihkan `run_with_restore`; hanya data acuan dev — keputusan pemilik M47). `admin` tetap KONTROL (izin `*`).
from sapuan_peran_lib import AKUN_DIKENAL as AKUN  # noqa: E402
from sapuan_peran_pagar import PAGAR_DI_KODE, TERGATED_DI_KODE  # noqa: E402,F401
import sapuan_peran_lib as lib  # noqa: E402

#: Layar yang MEMANG hanya pengumuman/placeholder (tidak punya data sendiri) —
#: tidak dihitung sebagai layar mati. Ditulis eksplisit supaya pengecualiannya
#: terbaca, bukan disembunyikan di logika.
TANPA_DATA_SENDIRI = {
    "home", "hr-my-profile", "profile", "coming-soon",
}

#: Endpoint yang **memang** 403 untuk peran tertentu TETAPI tidak pernah dipanggil olehnya karena pemanggilnya sudah
#: dipagari di kode. G2-C2 (SW-03) — kini DATA per izin pagar di `scripts/sapuan_peran_pagar.py` (`PAGAR_DI_KODE`):
#: 403 dimaafkan hanya bila peran yang disapu TIDAK memegang pagar itu; baris basi (berkas/cuplikan pagar hilang)
#: memerah lewat `--periksa-pagar` dan `--self-test`. `TERGATED_DI_KODE` = bentuk lama (layar, path) → alasan, untuk
#: `gated_reason`/`classify` (uji lama).
def gated_reason(view, path, gated=None):
    """Alasan pagar-di-kode untuk (layar, path) — mendukung kunci `("*", path)`."""
    g = TERGATED_DI_KODE if gated is None else gated
    return g.get((view, path)) or g.get(("*", path))


# ─── 1. Menu terlihat per peran (SIDEBAR + TAB HUB) ──────────────────────────
HUB_TABS_RE = re.compile(r'"([\w-]+)"\s*:\s*\[(.*?)\]\s*,?\s*\n\s*(?="|\})',
                         re.S)
TAB_RE = re.compile(r'\{\s*view:\s*"([\w-]+)"[^}]*?roles:\s*\[([^\]]*)\]', re.S)


def parse_hub_tabs():
    """`{hubId: [(view, roles[])]}` dari `config/hubTabs.js` (SSOT tab hub)."""
    txt = (SRC / "config/hubTabs.js").read_text(encoding="utf-8")
    out = {}
    for hub, body in HUB_TABS_RE.findall(txt):
        tabs = [(v, [r.strip().strip('"') for r in roles.split(",") if r.strip()])
                for v, roles in TAB_RE.findall(body)]
        if tabs:
            out[hub] = tabs
    return out


def visible_views(role, entries, role_nav, hub_tabs):
    """Layar yang BENAR-BENAR bisa dibuka peran ini.

    Bukan sekadar id menu: satu menu hub mendarat di **tab pertama yang boleh**
    (`withHubView` di `navigationConfig.js`), dan tab-tab lainnya juga layar
    tersendiri. Versi pertama audit ini hanya memakai id menu, sehingga
    (a) menuduh `approval-inbox` mati padahal sales mendarat di tab
    "Persetujuan Harga", dan (b) melewatkan tab `hr-visits` yang benar-benar 403.
    """
    reach = nav.reachable_ids(entries, role, role_nav)
    rule = role_nav.get(role) or {"inherit": None, "add": [], "remove": []}

    def tab_allowed(view, roles):
        if view in rule["remove"]:
            return False
        if role in roles:
            return True
        if view in rule["add"]:
            return True
        return bool(rule["inherit"] and rule["inherit"] in roles)

    views = set()
    for vid in reach:
        tabs = hub_tabs.get(vid)
        if tabs:
            allowed = [v for v, roles in tabs if tab_allowed(v, roles)]
            views.update(allowed)          # semua tab yang boleh = layar terbuka
            if not allowed:
                views.add(vid)             # hub tanpa tab → layar itu sendiri
        else:
            views.add(vid)
    # Tab hub yang ditambahkan EKSPLISIT lewat ROLE_NAV.add walau hubnya tak ter-reach
    for hub, tabs in hub_tabs.items():
        for v, roles in tabs:
            if v in rule["add"] and tab_allowed(v, roles):
                views.add(v)
    return views


def menu_per_role(roles=None):
    entries = nav.parse_nav_config()
    role_nav = nav.parse_role_nav()
    hub_tabs = parse_hub_tabs()
    return ({role: visible_views(role, entries, role_nav, hub_tabs)
             for role in (roles or AKUN)}, entries)


# ─── 2. Layar → berkas komponen ──────────────────────────────────────────────
def view_to_file():
    router = (SRC / "AppViewRouter.jsx").read_text(encoding="utf-8")
    # Fase 3 · P1 — daftar view lazy dipindah ke appViewImports.js (folder sama, path impor sama).
    lazy_file = SRC / "appViewImports.js"
    lazy_src = router + "\n" + (lazy_file.read_text(encoding="utf-8") if lazy_file.exists() else "")
    lazy_map = {}
    for m in re.finditer(r'const\s+(\w+)\s*=\s*lazy\(\(\)\s*=>\s*import\("([^"]+)"',
                         lazy_src):
        lazy_map[m.group(1)] = m.group(2)
    direct = {}
    for m in re.finditer(r'import\s+(\w+)\s+from\s+"(\.[^"]+)"', router):
        direct[m.group(1)] = m.group(2)

    out = defaultdict(set)
    # G2-C2 (SW-04) — SEMUA komponen di cabang `activeView === "x"` (sampai cabang berikutnya), bukan hanya komponen
    # pertama di baris yang sama: dulu cabang berbaris banyak (`{activeView === "finance-desk" && (` ↵ `<FinanceDesk`)
    # tidak terpetakan sama sekali (layar itu tidak pernah disapu), dan komponen yang dirender lewat prop
    # (`legacyView={<AdminView …/>}` di md-products) tidak ikut diketuk.
    cabang = list(re.finditer(r'activeView\s*===\s*"([\w-]+)"', router))
    for i, m in enumerate(cabang):
        akhir = cabang[i + 1].start() if i + 1 < len(cabang) else len(router)
        potong = router[m.end():min(akhir, m.end() + 1200)]
        for comp in re.findall(r"<([A-Z]\w+)", potong):
            rel = lazy_map.get(comp) or direct.get(comp)
            if not rel:
                continue
            p = (SRC / rel.lstrip("./")).with_suffix("")
            for suffix in (".jsx", ".js"):
                f = Path(str(p) + suffix)
                if f.exists():
                    out[m.group(1)].add(f)
                    break
    return out


# ─── 3. Endpoint yang dipakai satu layar ─────────────────────────────────────
GET_RE = re.compile(r"axios\.get\(\s*`\$\{API\}(/[^`]*)`")
#: semua metode (untuk analisis IZIN YATIM — bukan untuk pengetukan)
ANY_CALL_RE = re.compile(r"axios\.(get|post|patch|put|delete)\(\s*`\$\{API\}(/[^`]*)`")
#: URL API apa pun (window.open / href / helper) — dipakai deteksi "ada pintunya"
API_URL_RE = re.compile(r"\$\{API\}(/[^`\"'\s)]*)")
IMPORT_RE = re.compile(r'^\s*(?:import\s[^"\']*from\s*|import\s*)["\'](\.[^"\']+)["\']',
                       re.M)


def _resolve(base: Path, rel: str):
    p = (base.parent / rel).resolve()
    for cand in (p, Path(str(p) + ".jsx"), Path(str(p) + ".js"),
                 p / "index.jsx", p / "index.js"):
        if cand.is_file():
            return cand
    return None


def closure(files, depth=None):
    """Berkas layar + komponen lokal yang IA IMPOR (bukan seluruh folder).

    G2-C2 (SW-05) — TRANSITIF PENUH (dulu 2 tingkat: rantai panel meja `RoleDesk → DeskQueueCard → DeskRowDetail →
    deskPanels → DeskDocPanel → useDocStack → registri → bodies/*` tidak pernah tersapu), tanpa berkas infrastruktur
    (`sapuan_peran_lib.INFRASTRUKTUR`: komponen UI dasar, konfigurasi, konteks, pembungkus API, utilitas).

    Memakai seluruh folder membuat audit menuduh layar mati karena berkas SEBELAHNYA (mis. "Kategori Beban" yang hanya
    untuk admin) — tuduhan palsu persis yang harus dihindari kalau laporan ini mau dipercaya.
    """
    return lib.penutupan(files, SRC, depth=depth)


def paths_for_files(files, all_methods=False, depth=None):
    """Endpoint yang dipanggil berkas-berkas ini.

    `all_methods=False` → hanya GET berpath literal (bisa diketuk buta).
    `all_methods=True`  → semua metode, path berparameter dinormalkan ke `*`
                          (dipakai analisis IZIN YATIM, bukan pengetukan).
    """
    found = set()
    for f in sorted(closure(files, depth=depth)):
        # `components/ui/*` = infrastruktur, bukan data layar.
        if "/components/ui/" in str(f):
            continue
        try:
            txt = f.read_text(encoding="utf-8")
        except Exception:  # noqa: BLE001
            continue
        if all_methods:
            for m in ANY_CALL_RE.finditer(txt):
                found.add((m.group(1).upper(), norm_path(m.group(2))))
        else:
            for m in GET_RE.finditer(txt):
                raw = m.group(1)
                # butuh id nyata → templat berparameter (SW-04). G2-C2: hanya PATH yang dinilai — `?order_id=${id}` di
                # kueri tidak membuat path literal tak bisa diketuk (dulu path seperti itu tidak pernah disapu).
                if "${" in raw.split("?")[0]:
                    continue
                found.add(raw.split("?")[0].rstrip("/") or "/")
    return found


def norm_path(raw):
    """`/orders/${id}/lines?x=1` → `/orders/*/lines` ; `{order_id}` → `*`.

    Placeholder BERDAMPINGAN (`` `${API}/purchase-requisitions/${pr.id}${path}` ``,
    pola "aksi dinamis" yang dipakai tombol Ajukan/Batalkan) menghasilkan `**` =
    penanda "sisa path apa pun". Tanpa penanda ini pintu yang JELAS ADA di layar
    (`act("/submit")`) dilaporkan sebagai izin tanpa pintu.
    """
    p = raw.split("?")[0]
    p = re.sub(r"(?:\$\{[^}]*\}){2,}", "**", p)     # dua placeholder berdampingan
    p = re.sub(r"\$\{[^}]*\}", "*", p)
    p = re.sub(r"\{[^}]*\}", "*", p)
    p = re.sub(r"/+", "/", p)
    return p.rstrip("/") or "/"


# ─── 4. Ketuk endpoint sebagai tiap peran (async: CLI memakai server nyata, `tests_mem` memakai aplikasi tiruan) ──
def templates_for_files(files, depth=None):
    """G2-C2 (SW-04) — GET berparameter di penutupan impor layar → templat ber-`*` (diketuk dengan id contoh)."""
    return lib.templat_get(sorted(closure(files, depth=depth)))


#: G2-C2 (SW-05) — kedalaman impor yang DINILAI merah. Penutupan penuh dihitung dan 403 di kedalaman lebih dari ini
#: dilaporkan sebagai INDIKASI (kuning): di sana kebanyakan pemanggil adalah dialog aksi yang dipagari izin di layar,
#: dan pagarnya belum terdaftar di `sapuan_peran_pagar.py` — tanpa pemisahan ini sapuan berubah dari "hijau palsu" ke
#: "merah palsu". Baris pagar yang ditambahkan untuk dialog dalam membuat indikasinya hilang.
KEDALAMAN_DINILAI = 2


async def masuk(klien, email, sandi=PWD):
    """Login → (kepala HTTP, jawaban login)."""
    r = await klien.post("/api/auth/login", json={"email": email, "password": sandi})
    r.raise_for_status()
    body = r.json()
    tok = body.get("token") or body.get("session_token") or (body.get("session") or {}).get("token")
    return {"Authorization": f"Bearer {tok}", "X-Entity-Id": ENT}, body


async def probe(klien, kepala, cache, path, contoh=None):
    """Kode jawaban GET `/api{path}` (tersinggah). `contoh` (SW-04) — id contoh dari jawaban daftar dicatat."""
    if path in cache:
        return cache[path]
    try:
        r = await klien.get(f"/api{path}", headers=kepala)
        code = r.status_code
        if contoh is not None and code == 200:
            try:
                lib.kumpulkan_contoh(path, r.json(), contoh)
            except Exception:  # noqa: BLE001 — bukan JSON
                pass
    except Exception:  # noqa: BLE001
        code = -1
    cache[path] = code
    return code


def classify(codes, view="?", gated=None):
    """(ditolak_tanpa_penjelasan, tergated, verdict) untuk SATU layar.

    `verdict`: `"mati"` bila SEMUA endpointnya 403 dan ada yang tak berpenjelasan ·
    `"panel"` bila hanya SEBAGIAN (layar terbuka, satu panel/dropdown kosong tanpa
    penjelasan — SEJAK 2026-08-15 ini pun temuan) · `"ok"` bila tak ada 403 tanpa
    penjelasan. Fungsi murni supaya bisa diuji-merah tanpa backend (`--self-test`).
    """
    ditolak = [p for p, c in codes.items() if c == 403 and not gated_reason(view, p, gated)]
    tergated = [p for p, c in codes.items() if c == 403 and gated_reason(view, p, gated)]
    if ditolak and len(ditolak) + len(tergated) == len(codes):
        return ditolak, tergated, "mati"
    if ditolak:
        return ditolak, tergated, "panel"
    return ditolak, tergated, "ok"


# ─── 5. IZIN YATIM: (modul, aksi) → endpoint (statik dari router) ─────────────
DEC_RE = re.compile(r'@router\.(get|post|patch|put|delete)\(\s*["\']([^"\']+)["\']')
PREFIX_RE = re.compile(r'APIRouter\(\s*prefix\s*=\s*["\']([^"\']*)["\']')
PERM_RE = re.compile(r'require_permission\(\s*request\s*,\s*["\'](\w+)["\']\s*,\s*["\'](\w+)["\']')
ANYPERM_RE = re.compile(r'require_any_permission\(\s*request\s*,\s*\[(.*?)\]', re.S)
PAIR_RE = re.compile(r'\(\s*["\'](\w+)["\']\s*,\s*["\'](\w+)["\']\s*\)')


def perm_to_endpoints():
    """`{(modul, aksi): {(METHOD, path_norm), …}}` dibaca dari backend/routers/*.py.

    PREFIX ROUTER IKUT DIBACA. Tanpa ini `routers/pdf.py` yang ber-`prefix="/api/pdf"`
    menghasilkan path `/render/*/*` sementara layar memanggil `/pdf/render/...` →
    izin `document.print` selalu terlihat "yatim". Tuduhan palsu seperti itu yang
    membuat laporan audit berhenti dipercaya.
    """
    out = defaultdict(set)
    for fp in sorted((ROOT / "backend" / "routers").glob("*.py")):
        raw = fp.read_text(encoding="utf-8")
        lines = raw.splitlines()
        pm = PREFIX_RE.search(raw)
        prefix = (pm.group(1) if pm else "/api")
        if prefix.startswith("/api"):
            prefix = prefix[4:]              # path relatif seperti dipakai layar
        decs = [(i, m.group(1).upper(), m.group(2)) for i, ln in enumerate(lines)
                for m in [DEC_RE.search(ln)] if m]
        for idx, (i, method, path) in enumerate(decs):
            end = decs[idx + 1][0] if idx + 1 < len(decs) else len(lines)
            text = "\n".join(lines[i:end])
            key = (method, norm_path(prefix + path))
            for mod, act in PERM_RE.findall(text):
                out[(mod, act)].add(key)
            for blob in ANYPERM_RE.findall(text):
                for mod, act in PAIR_RE.findall(blob):
                    out[(mod, act)].add(key)
            for meja in lib.PINTU_RE.findall(text):   # G2-C2 — pintu meja dari tabel antrean → izin
                from services import desk_queue_access as _dqa
                for mod, act in _dqa.pintu(meja):
                    out[(mod, act)].add(key)
    return out


def path_match(ep_path, call_path):
    """Cocokkan path endpoint & path panggilan layar.

    `*`  = satu segmen apa pun. `**` = sisa path apa pun (aksi dinamis di layar).
    Perlu dua arah: layar sering menyusun aksi secara dinamis
    (`` `${API}/approval-requests/${id}/${action}` `` → `/approval-requests/*/*`;
    `` `${API}/purchase-requisitions/${pr.id}${path}` `` → `/purchase-requisitions/**`),
    sedangkan endpoint-nya `/purchase-requisitions/*/submit`. Perbandingan string
    biasa menyatakan keduanya berbeda dan tombol "Ajukan" yang jelas ada di layar
    akan dilaporkan sebagai izin tanpa pintu.
    """
    a, b = ep_path.strip("/").split("/"), call_path.strip("/").split("/")
    for i, (x, y) in enumerate(zip(a, b)):
        if x == "**" or y == "**":
            return True                        # sisa path bebas → cocok
        if not (x == y or x == "*" or y == "*"):
            return False
    return len(a) == len(b)


def has_door(eps, calls):
    """True bila ADA panggilan di layar yang menuju salah satu endpoint izin ini."""
    for method, ep in eps:
        for cm, cp in calls:
            if (cm in ("ANY", method) or method == "ANY") and path_match(ep, cp):
                return True
    return False


def orphan_permissions(role_perms, all_calls, p2e):
    """Izin TULIS yang tak punya SATU PUN pintu di seluruh layar aplikasi.

    KENAPA CAKUPANNYA SELURUH FRONTEND, BUKAN LAYAR PERAN ITU SAJA
    --------------------------------------------------------------
    Versi pertama memakai closure impor layar peran tersebut. Hasilnya 58 "izin
    yatim" untuk `admin` — termasuk `user.create` padahal tombol "Akun baru" jelas
    ada di layar Badan Usaha & Akses. Sebabnya: aksi tulis di aplikasi ini banyak
    yang dialirkan sebagai **prop** dari kulit aplikasi (`App.js` + `hooks/*`),
    sehingga `axios.post()`-nya berada di berkas yang bukan bagian dari closure impor
    komponen layarnya. Laporan yang salah-tuduh 58 kali akan diabaikan orang, dan
    penjaga yang diabaikan sama saja dengan tidak ada.
    Karena itu pertanyaannya dipersempit menjadi yang bisa dijawab BUKTI:
    *"apakah ada pintu untuk izin ini DI MANA PUN di layar?"* Bila tidak ada satu pun
    panggilan axios di seluruh `frontend/src` yang menuju endpoint pemegang izin itu,
    maka wewenangnya memang hanya ada di kertas. Tetap INDIKASI (bukan merah): bisa
    jadi jalurnya memang disengaja lewat alat internal/otomatis.
    """
    yatim = []
    for module, actions in sorted((role_perms or {}).items()):
        for action in sorted(a for a in actions if a not in ("view", "*")):
            eps = p2e.get((module, action))
            if not eps:
                continue                      # tak ada endpoint pakai izin ini → bukan urusan layar
            if not has_door(eps, all_calls):
                yatim.append((f"{module}.{action}", sorted(f"{m} {p}" for m, p in eps)[:3]))
    return yatim


def all_frontend_calls():
    """Semua pintu di layar: panggilan axios **dan** URL `${API}/…` lain.

    Sebagian pintu bukan `axios.<verb>()` — dokumen dicetak lewat `window.open()`
    atau `href={`${API}/…`}`. Untuk pertanyaan "apakah ada pintunya", URL apa pun
    yang menunjuk API dihitung sebagai pintu (metode `ANY`).
    """
    found = set()
    for f in sorted(SRC.rglob("*.js")) + sorted(SRC.rglob("*.jsx")):
        if "/components/ui/" in str(f):
            continue
        try:
            txt = f.read_text(encoding="utf-8")
        except Exception:  # noqa: BLE001
            continue
        for m in ANY_CALL_RE.finditer(txt):
            found.add((m.group(1).upper(), norm_path(m.group(2))))
        for m in API_URL_RE.finditer(txt):
            found.add(("ANY", norm_path(m.group(1))))
    return found


# ─── BUKTI-MERAH ─────────────────────────────────────────────────────────────
def self_test():
    """Audit ini harus BISA menuduh — dan tidak salah-tuduh. Tanpa backend."""
    kasus = [
        ("layar mati (semua 403 tanpa penjelasan)",
         "vendor-bills", {"/vendor-bills": 403, "/vendor-bills/summary": 403}, {}, "mati"),
        ("panel mati: SATU panel 403 → TEMUAN (dulu hanya kuning)",
         "orders", {"/sales-orders": 200, "/tax-invoices": 403}, {}, "panel"),
        ("403 yang sudah dipagari di kode BUKAN temuan",
         "orders", {"/sales-orders": 200, "/shipments": 403},
         {("orders", "/shipments"): "dipagari can()"}, "ok"),
        ("pagar khusus layar TIDAK memaafkan layar lain",
         "rfq", {"/rfq": 200, "/suppliers": 403},
         {("contra-bons", "/suppliers"): "wizard dipagari canWrite"}, "panel"),
        ("pagar `('*', path)` berlaku di layar mana pun (modul API bersama)",
         "orders", {"/sales-orders": 200, "/finance/desk": 403},
         {("*", "/finance/desk"): "modul API dua meja kerja"}, "ok"),
        ("semua 403 tetapi SEMUANYA berpenjelasan → bukan layar mati",
         "orders", {"/shipments": 403},
         {("orders", "/shipments"): "dipagari can()"}, "ok"),
        ("layar sehat",
         "orders", {"/sales-orders": 200, "/customers": 200}, {}, "ok"),
    ]
    gagal = 0
    print(f"{B}== SELF-TEST audit peran (gate harus bisa MEMERAH) =={X}")
    for nama, view, codes, gated, harap in kasus:
        _, _, got = classify(codes, view, gated)
        ok_ = got == harap
        gagal += 0 if ok_ else 1
        tag = f"{G}PASS{X}" if ok_ else f"{R}FAIL{X}"
        print(f"  [{tag}] {nama}  (harap={harap} dapat={got})")

    # Izin yatim: harus menuduh izin tanpa pintu & MEMBIARKAN izin yang punya pintu.
    p2e = {("interco", "create"): {("POST", "/interco-transactions")},
           ("order", "confirm"): {("POST", "/sales-orders/*/confirm")}}
    y1 = orphan_permissions({"interco": ["view", "create"]}, set(), p2e)
    y2 = orphan_permissions({"interco": ["view", "create"]},
                            {("POST", "/interco-transactions")}, p2e)
    for nama, got, harap in (("izin tulis tanpa pintu → terdeteksi yatim", len(y1), 1),
                             ("izin tulis dengan pintu → BUKAN yatim", len(y2), 0)):
        ok_ = got == harap
        gagal += 0 if ok_ else 1
        print(f"  [{G + 'PASS' + X if ok_ else R + 'FAIL' + X}] {nama}  "
              f"(harap={harap} dapat={got})")

    gagal += self_test_g2c2()
    if gagal:
        print(f"{R}{B}  SELF-TEST MERAH — logika penilaian audit tidak bisa dipercaya.{X}")
    else:
        print(f"{G}  HIJAU — audit terbukti menuduh layar/panel mati DAN tidak salah-tuduh.{X}")
    return gagal


def self_test_g2c2():
    """G2-C2 — bukti-merah aturan baru (SW-01…SW-05, SW-08). Tanpa backend."""
    gagal = 0

    def cek(nama, ok_):
        nonlocal gagal
        gagal += 0 if ok_ else 1
        print(f"  [{G + 'PASS' + X if ok_ else R + 'FAIL' + X}] {nama}")

    tabel = {("orders", "/shipments"): lib.Pagar("features/orders/OrderDetailPanel.jsx", "x", "dipagari can(wms.view)",
                                                 lib.salah_satu(("wms", "view")))}
    _, _, v1 = lib.nilai_layar({"/sales-orders": 200, "/shipments": 403}, "orders", {"order": ["view"]}, tabel)
    _, _, v2 = lib.nilai_layar({"/sales-orders": 200, "/shipments": 403}, "orders", {"wms": ["view"]}, tabel)
    cek("SW-03 403 dimaafkan bila pagar TERTUTUP bagi peran itu", v1 == "ok")
    cek("SW-03 403 MERAH bila peran memegang pagar (kode memanggil, server menolak)", v2 == "panel")
    usang = lib.periksa_pagar_usang({("x", "/y"): lib.Pagar("features/tidak/ada.jsx", "apa", "basi")}, SRC)
    cek("SW-03 baris maaf yang berkasnya hilang → usang", len(usang) == 1)
    cek("SW-03 tabel pagar sekarang tanpa baris usang", lib.periksa_pagar_usang(PAGAR_DI_KODE, SRC) == [])
    rencana = lib.rencana_akun(["qc", "sales"], [{"email": "sales@kainnusantara.id", "role": "sales"}])
    cek("SW-01 peran tanpa akun seed → akun sementara", rencana["qc"]["sumber"] == "sementara"
        and rencana["sales"]["sumber"] == "dikenal")
    cek("SW-01 semua peran bawaan matriks (13) masuk rencana", len(lib.peran_bawaan()) >= 13)
    cek("SW-04 templat berparameter diisi id contoh", lib.isi_contoh("/sales-orders/*/lines", {"/sales-orders": ["so1"]})
        == "/sales-orders/so1/lines" and lib.isi_contoh("/x/*", {}) is None)
    rd = SRC / "features/desks/RoleDesk.jsx"
    cek("SW-05 penutupan transitif mencapai isi pratinjau (bodies/*)",
        any("/preview/bodies/" in str(f) for f in closure([rd])))
    modul = [{"id": "a", "levels_available": ["none", "view", "manage"]}, {"id": "b", "levels_available": ["none", "view"]}]
    peran = lib.bangkitkan_peran(modul, seed=7, n_acak=2)
    cek("SW-08 pembangkit deterministik per benih", peran == lib.bangkitkan_peran(modul, seed=7, n_acak=2)
        and {p["jenis"] for p in peran} >= {"satu_modul", "semua_kecuali_satu", "acak", "tanpa_acuan", "manajer_kosong"})
    return gagal


def periksa_pagar():
    """`--periksa-pagar` (statis) — baris maaf basi: berkas/cuplikan pagar hilang, atau path tidak lagi dipanggil
    layar itu (penutupan impor penuh: GET literal + templat)."""
    v2f = view_to_file()
    dipanggil = {}
    for view, files in v2f.items():
        dipanggil[view] = set(paths_for_files(files)) | set(templates_for_files(files))
    masalah = lib.periksa_pagar_usang(PAGAR_DI_KODE, SRC, dipanggil)
    print(f"{B}== Pagar sapuan peran: {len(PAGAR_DI_KODE)} baris, {len(masalah)} basi =={X}")
    for (view, path), m in masalah:
        print(f"  {R}✗{X} ({view}, {path}) — {m}")
    return 1 if masalah else 0


def ekspor_peta(tujuan):
    """`--ekspor-peta PATH` (statis, SW-06) — peta endpoint → izin untuk uji jest berbasis sifat."""
    peta = lib.peta_endpoint_izin()
    lib.tulis_peta(Path(tujuan), peta)
    print(f"peta endpoint → izin: {len(peta)} endpoint → {tujuan}")
    return 0


def paths_for_files_depth(files, depth):
    found = set()
    for f in sorted(lib.penutupan(files, SRC, depth=depth)):
        try:
            txt = f.read_text(encoding="utf-8")
        except Exception:  # noqa: BLE001
            continue
        for m in GET_RE.finditer(txt):
            raw = m.group(1)
            if "${" not in raw:
                found.add(raw.split("?")[0].rstrip("/") or "/")
    return found


def statik_per_layar():
    """`--statik` — per layar (tanpa server): GET literal penutupan 2 tingkat vs penuh, dan templat berparameter
    (bukti dampak SW-04/SW-05 untuk laporan)."""
    v2f = view_to_file()
    tot = {"lit2": 0, "litp": 0, "tmp": 0}
    for _view, files in sorted(v2f.items()):
        tot["lit2"] += len(paths_for_files_depth(files, 2))
        tot["litp"] += len(paths_for_files(files))
        tot["tmp"] += len(templates_for_files(files))
    print(f"{len(v2f)} layar · GET literal (2 tingkat) {tot['lit2']} → (penuh) {tot['litp']} · templat berparameter "
          f"{tot['tmp']}")
    return 0


# ─── 6. Pengemudi (async) ───────────────────────────────────────────────────────
def _daftar(j, *kunci):
    if isinstance(j, list):
        return j
    for k in kunci:
        if isinstance((j or {}).get(k), list):
            return j[k]
    return []


async def menu_akun(klien, kepala, peran_server, nav_statis):
    """(id peran, izin, layar terlihat) akun ini — SW-02: dari `/auth/me` + `/api/roles`, ditiru seperti layar."""
    me = (await klien.get("/api/auth/me", headers=kepala)).json()
    rid = me.get("role") or ""
    entries = lib.parse_nav((SRC / "config/navStructure.js").read_text(encoding="utf-8"))
    hubs = lib.parse_hub_tabs((SRC / "config/hubTabs.js").read_text(encoding="utf-8"))
    k = lib.KonteksMenu(role=rid, me=me, peran_server=peran_server, role_nav_statis=nav_statis, entries=entries,
                        hub_tabs=hubs)
    return rid, me.get("permissions") or {}, lib.menu_dari_server(k)


async def sapu_akun(klien, kepala, perms, views, v2f, tabel=None):
    """Sapu satu akun: tiap layar terlihat → GET literal (catat id contoh) → GET berparameter berisi contoh.

    Kedalaman impor ≤ `KEDALAMAN_DINILAI` dinilai merah (layar/panel mati); lebih dalam (penutupan penuh, SW-05) →
    `panel_dalam` (indikasi). Path berparameter tanpa id contoh → `tak_teruji` (tidak dihitung hijau maupun merah)."""
    tabel = PAGAR_DI_KODE if tabel is None else tabel
    cache, contoh = {}, {}
    mati, panel, dalam, tanpa_endpoint, dijelaskan, tak_teruji = [], [], [], [], [], []
    for view in sorted(views):
        files = v2f.get(view)
        if not files or view in TANPA_DATA_SENDIRI:
            continue
        lit_d = set(paths_for_files(files, depth=KEDALAMAN_DINILAI))
        tmp_d = set(templates_for_files(files, depth=KEDALAMAN_DINILAI))
        lit = sorted(set(paths_for_files(files)) | lit_d)
        tmpl = sorted(set(templates_for_files(files)) | tmp_d)
        if not lit and not tmpl:
            tanpa_endpoint.append(view)
            continue
        codes = {p: await probe(klien, kepala, cache, p, contoh) for p in lit}
        for t in tmpl:
            isi = lib.isi_contoh(t, contoh)
            if isi is None:
                codes[t] = -2
                tak_teruji.append((view, t))
            else:
                codes[t] = await probe(klien, kepala, cache, isi)
        dinilai = {p: c for p, c in codes.items() if p in lit_d or p in tmp_d}
        ditolak, maaf, verdict = lib.nilai_layar(dinilai, view, perms, tabel)
        if verdict == "mati":
            mati.append((view, ditolak))
        elif verdict == "panel":
            panel.append((view, ditolak))
        lain = {p: c for p, c in codes.items() if p not in dinilai}
        tolak_dalam, maaf_dalam, _ = lib.nilai_layar(lain, view, perms, tabel)
        if tolak_dalam:
            dalam.append((view, tolak_dalam))
        if maaf or maaf_dalam:
            dijelaskan.append((view, maaf + maaf_dalam))
    return {"menu": sorted(views), "layar_mati": mati, "panel_mati": panel, "panel_dalam": dalam,
            "tergated_di_kode": dijelaskan, "tanpa_endpoint_terdeteksi": tanpa_endpoint, "tak_teruji": tak_teruji}


async def akun_sementara(klien, kepala_admin, rid, label=""):
    """Akun sementara berperan `rid` (M47: hanya data acuan dev; dibersihkan `run_with_restore`)."""
    import secrets
    nonce = secrets.token_hex(3)
    email = f"sapuan.{rid}.{nonce}@uji.id".lower()
    sandi = "Sapuan-" + secrets.token_urlsafe(12)
    r = await klien.post("/api/users", headers=kepala_admin, json={
        "name": f"Sapuan {label or rid}", "email": email, "role": rid, "password": sandi,
        "home_entity_id": ENT, "allowed_entity_ids": [ENT]})
    if r.status_code != 200:
        raise RuntimeError(f"akun sementara {rid}: {r.status_code} {r.text[:160]}")
    kepala, _ = await masuk(klien, email, sandi)
    return email, kepala


async def peran_sintetis(klien, kepala_admin, seed, n_acak):
    """SW-08 — buat peran kustom sintetis lewat `POST /api/access/roles` (+ sifat lewat PATCH) → [(label, id)]."""
    mods = _daftar((await klien.get("/api/access/modules", headers=kepala_admin)).json(), "modules")
    out = []
    for spek in lib.bangkitkan_peran(mods, seed=seed, n_acak=n_acak):
        r = await klien.post("/api/access/roles", headers=kepala_admin, json={
            "label": f"{spek['label']} #{seed}", "base_role": spek["base_role"], "levels": spek["levels"],
            "description": "peran sapuan sintetis G2-C2 (dibersihkan)"})
        if r.status_code != 200:
            raise RuntimeError(f"peran sintetis {spek['label']}: {r.status_code} {r.text[:160]}")
        rid = (r.json().get("role") or r.json())["id"]
        if spek["traits"]:
            await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin, json={"traits": spek["traits"]})
        out.append((spek["label"], rid))
    return out


async def jalankan(klien, roles=None, sintetis=False, seed=0, n_acak=6, verbose=False, as_json=False, cetak=print,
                   kepala_admin=None):
    """Sapuan utuh. → (kode keluar, hasil). `klien` = httpx.AsyncClient (server nyata atau aplikasi tiruan)."""
    if kepala_admin is None:
        kepala_admin, _ = await masuk(klien, AKUN["admin"])
    roles = roles if roles is not None else lib.peran_bawaan()
    pengguna = _daftar((await klien.get("/api/users", headers=kepala_admin)).json(), "users", "items")
    rencana = lib.rencana_akun(roles, pengguna)
    akun = []   # (label, email, kepala)
    for rid in roles:
        r = rencana[rid]
        try:
            if r["sumber"] == "sementara":
                email, kepala = await akun_sementara(klien, kepala_admin, rid)
                email += " (sementara)"
            else:
                email = r["email"]
                kepala, _ = await masuk(klien, email)
        except Exception as exc:  # noqa: BLE001 — peran yang tak bisa disapu = MERAH, bukan dilewati diam-diam
            cetak(f"{R}Peran {rid} tidak bisa disapu: {exc}{X}")
            return 2, {}
        akun.append((rid, email, kepala))
    if sintetis:
        for label, rid in await peran_sintetis(klien, kepala_admin, seed, n_acak):
            email, kepala = await akun_sementara(klien, kepala_admin, rid, label)
            akun.append((label, email + " (sintetis)", kepala))
    peran_server = {e["id"]: e for e in _daftar((await klien.get("/api/roles", headers=kepala_admin)).json(), "roles")}
    nav_statis = nav.parse_role_nav()
    v2f = view_to_file()
    p2e = perm_to_endpoints()
    fe_calls = all_frontend_calls()
    hasil = {}
    for label, email, kepala in akun:
        rid, perms, views = await menu_akun(klien, kepala, peran_server, nav_statis)
        h = await sapu_akun(klien, kepala, perms, views, v2f)
        h.update({"akun": email, "peran": rid, "izin_yatim": orphan_permissions(perms, fe_calls, p2e)})
        hasil[label] = h
    temuan = cetak_laporan(hasil, verbose, cetak)
    if as_json:
        cetak(json.dumps(hasil, indent=1, default=str))
    return (1 if temuan else 0), hasil


def cetak_laporan(hasil, verbose=False, cetak=print):
    temuan = 0
    for label, h in hasil.items():
        cetak(f"\n{B}▶ {label}{X}  ({h['akun']})")
        cetak(f"  menu terlihat: {len(h['menu'])} · layar dengan endpoint terdeteksi: "
              f"{len(h['menu']) - len(h['tanpa_endpoint_terdeteksi'])} · path berparameter tak teruji: "
              f"{len(h['tak_teruji'])}")
        for judul, kunci in (("LAYAR MATI (menu terlihat tetapi SEMUA datanya 403)", "layar_mati"),
                             ("PANEL MATI (layar terbuka, panel/dropdown 403 tanpa penjelasan)", "panel_mati")):
            if h[kunci]:
                temuan += len(h[kunci])
                cetak(f"  {R}{judul}: {len(h[kunci])}{X}")
                for view, paths in h[kunci]:
                    cetak(f"    {R}✗{X} {view:28s} → " + ", ".join(paths[:4]))
        if not h["layar_mati"] and not h["panel_mati"]:
            cetak(f"  {G}✓ tidak ada layar/panel mati{X}")
        if verbose and h["tergated_di_kode"]:
            cetak(f"  {DIM}403 yang pagarnya tertutup bagi peran ini (bukan temuan): {len(h['tergated_di_kode'])} layar{X}")
        if h.get("panel_dalam"):
            cetak(f"  {Y}403 di impor lebih dalam dari {KEDALAMAN_DINILAI} tingkat (indikasi; pagari atau daftarkan "
                  f"pagarnya): {len(h['panel_dalam'])} layar{X}")
            if verbose:
                for view, paths in h["panel_dalam"]:
                    cetak(f"    {Y}○{X} {view:28s} → " + ", ".join(paths[:6]))
        if verbose and h["tak_teruji"]:
            cetak(f"  {DIM}tak teruji (tanpa id contoh): " + ", ".join(f"{v}:{t}" for v, t in h["tak_teruji"][:8]) + X)
        if h["izin_yatim"]:
            cetak(f"  {Y}izin tulis tanpa pintu di layar (indikasi): {len(h['izin_yatim'])}{X}")
    cetak(f"\n{B}{'=' * 78}{X}")
    if temuan:
        cetak(f"  {R}{B}{temuan} LAYAR/PANEL MATI ditemukan — beri izin bacanya, pagari pemanggilnya di kode (lalu "
              f"daftarkan pagarnya di sapuan_peran_pagar.py), ATAU cabut menunya.{X}")
    else:
        cetak(f"  {G}{B}HIJAU — setiap menu yang terlihat bisa dipakai perannya.{X}")
    cetak(f"{B}{'=' * 78}{X}")
    return temuan


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--roles", default="", help="daftar peran dipisah koma (baku: SEMUA peran bawaan matriks)")
    ap.add_argument("--self-test", action="store_true", help="bukti-merah logika penilaian (tanpa backend)")
    ap.add_argument("--periksa-pagar", action="store_true", help="SW-03: baris maaf basi (statis, tanpa backend)")
    ap.add_argument("--ekspor-peta", default="", help="SW-06: tulis peta endpoint → izin (JSON) ke PATH (statis)")
    ap.add_argument("--statik", action="store_true", help="SW-04/05: hitung endpoint per layar (statis)")
    ap.add_argument("--sintetis", action="store_true", help="SW-08: + peran kustom sintetis (HANYA data acuan dev)")
    ap.add_argument("--seed", type=int, default=0, help="benih pembangkit peran sintetis (dicatat di laporan)")
    ap.add_argument("--n-acak", type=int, default=6, help="jumlah peran sintetis acak")
    args = ap.parse_args()

    if args.self_test:
        return 1 if self_test() else 0
    if args.periksa_pagar:
        return periksa_pagar()
    if args.ekspor_peta:
        return ekspor_peta(args.ekspor_peta)
    if args.statik:
        return statik_per_layar()

    semua_peran = lib.peran_bawaan()
    roles = [r.strip() for r in args.roles.split(",") if r.strip()] or semua_peran
    bad = [r for r in roles if r not in semua_peran]
    if bad:
        print(f"{R}Peran tak dikenal: {bad}. Pilihan: {semua_peran}{X}")
        return 2
    print(f"{B}{'=' * 78}\n  AUDIT PERAN — menu terlihat (dari server) vs data yang boleh dibaca"
          f"\n  {BASE}  ·  peran: {', '.join(roles)}" + (f"  ·  + sintetis benih {args.seed}" if args.sintetis else "")
          + f"\n{'=' * 78}{X}")
    import asyncio

    async def _jalan():
        async with httpx.AsyncClient(base_url=BASE, timeout=60.0) as klien:
            kode, _ = await jalankan(klien, roles, sintetis=args.sintetis, seed=args.seed, n_acak=args.n_acak,
                                     verbose=args.verbose, as_json=args.json)
            return kode
    return asyncio.run(_jalan())


STATIS = ("--self-test", "--periksa-pagar", "--statik", "--ekspor-peta")

if __name__ == "__main__":
    # Audit ini MENGETUK HTTP nyata (login tiap peran + ratusan GET; `--sintetis` + akun & peran sementara), jadi ia
    # MENGUBAH data: tiap `POST /auth/login` menulis satu baris `audit_logs`. Aturan repo untuk gate runtime: snapshot DB
    # sebelum uji & pulihkan di `finally` (scripts/guardrails/_common.py). Mode statis tidak menyentuh DB.
    if any(a.split("=")[0] in STATIS for a in sys.argv[1:]):
        sys.exit(main())
    sys.exit(run_with_restore(main))
