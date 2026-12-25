#!/usr/bin/env python3
"""INV-AUTH-01 — Setiap endpoint router WAJIB menegakkan autentikasi.

Kelas bug yang dicegah (Sesi #076):
  * AUTH-DOC-PREVIEW (P0): GET /documents/preview/{id} → dokumen bisnis penuh TANPA login.
  * AUTH-MASTER-LEAK (P1): GET /products, /uoms, /warehouses, /pos/best-sellers TANPA login.

Aturan (STATIK, tidak butuh backend):
  Tiap `@router.<method>("<path>")` di backend/routers/*.py harus — baik langsung di badannya,
  ATAU via helper lokal (`_xxx(request)`) yang di dalamnya menegakkan auth — memanggil ENFORCER:
    - KERAS : require_permission | require_any_permission | require_role   (login + otorisasi)
              | core.context | core.kind_context   (konteks kerja handheld — HANYA di `routers/handheld.py`)
    - LUNAK : current_user | entity_ctx              (minimal login) — sah HANYA bila TIDAK
              ditelan try/except (menelan = 401 di-swallow → bocor, spt list_products).
  Delegasi ke helper lokal ditelusuri transitif (mis. /hr/kpi/me → _my_kpi → _emp_for_user →
  current_user). Endpoint benar-benar publik/ber-auth-khusus (device_token) didaftar EKSPLISIT
  di PUBLIC_ALLOWLIST + alasan.

Melanggar → MERAH: sebut file, `METHOD /path`, dan alasan.

CATATAN 2026-08-15 (kenapa `require_any_permission` ada di daftar KERAS)
-----------------------------------------------------------------------
Gate ini pernah MEMERAH untuk `GET /sales-return-policies/{policy_id}` padahal
endpoint itu **menegakkan auth dengan benar** lewat `require_any_permission(...)`
(lihat `backend/dependencies.py` — memanggil `current_user()` lalu menolak 403 bila
tak satu pun izin terpenuhi). Penyebabnya: daftar KERAS di sini hanya mengenal
`require_permission`/`require_role`, dan `"require_permission("` **bukan** substring
dari `"require_any_permission("`.

Akibat kelas cacat ini dua arah dan keduanya buruk:
  1. **Tuduhan palsu** (yang terjadi) — gate merah pada kode yang benar. Gate yang
     salah-tuduh akan dimatikan orang, lalu penjaganya hilang seluruhnya.
  2. **Diam-diam meloloskan** — dulu endpoint yang HANYA memakai
     `require_any_permission` bisa lolos *karena alasan yang salah* (kebetulan juga
     memanggil `entity_ctx`, enforcer LUNAK). Begitu `entity_ctx` dihapus saat
     refactor, endpoint benar-benar tanpa auth pun tetap dinilai LUNAK-lolos.

Supaya perbaikan ini tak pernah "membutakan" penjaga lagi, ditambahkan `--self-test`
(bukti-merah): kasus sintetis membuktikan penjaga masih MENUDUH endpoint tanpa auth
dan tetap menerima enforcer keras.

CATATAN 2026-12-08 (DS-T4 — konteks handheld di daftar KERAS)
-------------------------------------------------------------
Rute kerja handheld memanggil `core.context(request)` / `core.kind_context(request, kind)`
(`from services import handheld_core as core`). Keduanya menegakkan kunci perangkat
(`X-Device-Key`, 401 bila kosong/tak dikenal) DAN sesi operator (`current_user`, 401) di modul
lain — pemindai statik ini tidak menelusuri lintas modul, sehingga 22 rute handheld dulu
dituduh palsu. Hanya bentuk panggilan persis itu yang diterima: `core.device_from` (kunci
perangkat saja) atau alias lain tetap MERAH (`--self-test`).
Ulasan akhir data seketika: pengenalan itu dibatasi ke berkas `routers/handheld.py` — router lain yang
kebetulan memberi alias `core` pada modul lain tetap MERAH (`--self-test`).

CATATAN 2026-12-25 (G2-D — pembantu di modul lain ditelusuri SATU tingkat)
--------------------------------------------------------------------------
Tujuh rute dituduh palsu karena izinnya diperiksa di pembantu yang diimpor (`_ai_user`, `_do_transition`), di fungsi rute
lain pada berkas yang sama (`get_result`), atau lewat kunci perangkat (`core.device_from`). Kini panggilan yang MEMBAWA
`request` diikuti ke isi fungsinya: fungsi di berkas yang sama, atau yang diimpor (`from m import f`, `m.f`). Yang sah hanya
fungsi yang ISINYA SENDIRI menegakkan auth: enforcer di atas, pembantu ber-auth di modul itu, atau menolak 401 sendiri.
Pembantu yang meneruskan lagi ke modul ketiga, yang tidak menerima `request`, atau yang panggilannya ditelan try/except
tetap MERAH (`--self-test`). Tidak ada daftar nama yang dikecualikan.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(__file__))
from _common import BACKEND, Guard, G, R, B, X  # noqa: E402

# `require_any_permission` = "salah satu dari" (dependencies.py) — tetap memanggil
# current_user() + menolak 403; setara keras dengan require_permission.
HARD = ("require_permission", "require_any_permission", "require_role")
# `core.context` / `core.kind_context` (konteks handheld) = kunci perangkat + sesi operator (401 bila tidak sah) +
# izin jenis tugas; ditegakkan di `services/handheld_core.py` yang tidak ditelusuri pemindai ini. Diterima HANYA di
# `routers/handheld.py` (di sana `core` = `services.handheld_core`); router lain dengan alias `core` tetap dituduh.
HARD_HANDHELD = ("core.context", "core.kind_context")
BERKAS_HANDHELD = "handheld.py"
SOFT = ("current_user", "entity_ctx")

PUBLIC_ALLOWLIST = {
    "POST /auth/login",             # gerbang login — wajib publik.
    "POST /auth/logout",            # idempotent: hapus sesi milik token yang dibawa; tak bisa disalahgunakan.
    "POST /hr/attendance/ingest",   # agen jembatan on-prem ZKTeco — auth via device_token (bukan sesi), cek eksplisit.
    "GET /verify/{code}",           # e-sign verifikasi publik (QR/halaman /verify-document) — by design tanpa login; hanya baca status by kode acak.
    # G8-A — e-katalog untuk pelanggan (tanpa akun, tautan bertoken acak): hanya membaca potret isi yang disusun untuk umum
    # (`services/ekatalog_barang.susun`), berbatas laju, tidak diindeks; uji isi jawaban `tests_mem/test_GB_G8A_publik.py`.
    "GET /katalog/{token}",
    "GET /katalog/{token}/foto/{kunci}",
    "POST /katalog/{token}/jejak",  # jejak dibuka: penanda acak pengunjung + kunci barang katalog itu saja.
    # PR-T8 — jalur ABSOLUT (bukan dekorator router): `server.py` `@app.get("/api/")` = tanda hidup API, tanpa data.
    # Pemindai statik ini hanya membaca routers/*.py sehingga entri ini tidak memengaruhinya; dibaca penjaga matriks
    # berjalan (`backend/tests_mem/sapuan_izin.py`, M0).
    "GET /api/",
    # Middleware RFID (gate/handheld/printer) — auth via header X-Device-Key
    # (`rfid_ingest_service.authenticate` → 401 bila kosong/tak dikenal), bukan sesi.
    "POST /rfid/ingest",
    "POST /rfid/heartbeat",
    "GET /rfid/device-jobs/pending",
    "POST /rfid/device-jobs/{job_id}/ack",
    # Connector printer label CP30EN (PREP-F, kontrak kn-printer-1) — auth via X-Device-Key
    # (`routers/rfid_printers._device` → `rfid_ingest_service.authenticate`: 401 kosong/tak dikenal, 403 nonaktif).
    "GET /rfid/printer-agent/config",
    "POST /rfid/printer-agent/telemetry",
    "POST /rfid/device-jobs/claim",
    "GET /rfid/device-jobs/{job_id}/attempts/{attempt_id}",
    "POST /rfid/device-jobs/{job_id}/attempts/{attempt_id}/renew",
    "POST /rfid/device-jobs/{job_id}/attempts/{attempt_id}/start",
    "POST /rfid/device-jobs/{job_id}/attempts/{attempt_id}/results",
    # Reader U300 V2 (PREP-D1, patch Kubus) — auth via X-Device-Key (`routers/rfid_v2._device` →
    # `rfid_ingest_service.authenticate`: 401 AUTH_REQUIRED/AUTH_INVALID, 403 ADMIN_DISABLED), bukan sesi.
    "GET /rfid/v2/device/config",
    "POST /rfid/v2/events",
    "POST /rfid/v2/device/telemetry",
    "GET /rfid/v2/device/gate-state",
    "POST /rfid/v2/passages/{passage_id}/close",
}

DEC_RE = re.compile(r'@router\.(get|post|patch|put|delete)\(\s*["\']([^"\']+)["\']')
DEF_RE = re.compile(r'^\s*(?:async\s+)?def\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(')


def _indent(s):
    return len(s) - len(s.lstrip())


def _blocks(lines):
    """Yield (name, start, body_lines) untuk tiap fungsi def di file (endpoint & helper)."""
    idxs = [(i, m.group(1)) for i, ln in enumerate(lines) for m in [DEF_RE.match(ln)] if m]
    for k, (i, name) in enumerate(idxs):
        end = idxs[k + 1][0] if k + 1 < len(idxs) else len(lines)
        yield name, i, lines[i:end]


def swallowed(body, enforcer):
    """True bila panggilan enforcer berada dalam blok try: ... except ...: (401 ditelan)."""
    for j, ln in enumerate(body):
        if enforcer + "(" not in ln:
            continue
        ind = _indent(ln)
        try_ind = None
        for k in range(j - 1, -1, -1):
            s = body[k].strip()
            kind = _indent(body[k])
            if s == "try:" and kind < ind:
                try_ind = kind
                break
            if s.startswith("def ") and kind < ind:
                break
        if try_ind is None:
            continue
        for k in range(j + 1, len(body)):
            s = body[k].lstrip()
            kind = _indent(body[k])
            if kind == try_ind and s.startswith("except"):
                return True
            if s and kind < try_ind:
                break
    return False


def _hard_hit(text, fname=""):
    """Enforcer KERAS yang benar-benar dipanggil di `text` (konteks handheld hanya di `routers/handheld.py`).

    Dicocokkan dengan batas kata supaya `require_permission` tidak "menelan"
    `require_any_permission` (dan sebaliknya) — pencocokan substring naif itulah
    akar tuduhan palsu 2026-08-15. Nama di-escape: titik pada `core.context` harus titik
    sungguhan, bukan "karakter apa pun".
    """
    nama = HARD + (HARD_HANDHELD if fname == BERKAS_HANDHELD else ())
    return [h for h in nama if re.search(r'\b' + re.escape(h) + r'\s*\(', text)]


def _direct_enforced(text, body, fname=""):
    """True bila body ini langsung menegakkan auth (hard, atau soft tak-ditelan)."""
    if _hard_hit(text, fname):
        return True
    soft_hit = [s for s in SOFT if (s + "(") in text]
    if soft_hit and all(not swallowed(body, s) for s in soft_hit):
        return True
    return False


def _auth_helpers(blocks, fname=""):
    """Set helper lokal (_xxx) yang menegakkan auth — transitif."""
    helper_body = {name: ("\n".join(b), b) for name, _, b in blocks if name.startswith("_")}
    auth = set()
    # pass langsung
    for name, (text, body) in helper_body.items():
        if _direct_enforced(text, body, fname):
            auth.add(name)
    # pass transitif (helper memanggil helper auth)
    changed = True
    while changed:
        changed = False
        for name, (text, _) in helper_body.items():
            if name in auth:
                continue
            if any((h + "(") in text for h in auth):
                auth.add(name)
                changed = True
    return auth


TOLAK_401 = re.compile(r"\braise\s+[\w.]+\(\s*(?:status_code\s*=\s*)?401\b")
IMPOR = re.compile(r"^[ \t]*from\s+([\w.]+)\s+import\s+(\([^)]*\)|[^\n#]+)", re.M)


def baca_modul(nama):
    """Isi modul backend bernama titik (`services.handheld_core`), atau None bila bukan modul repo ini."""
    fp = BACKEND.joinpath(*nama.split(".")).with_suffix(".py")
    return fp.read_text() if fp.is_file() else None


def _impor(text):
    """{nama di berkas: (modul, nama asli)} dari semua `from … import …`, termasuk yang di dalam fungsi."""
    out = {}
    for m in IMPOR.finditer(text):
        for bagian in m.group(2).strip("()").split(","):
            kata = bagian.split("#")[0].split()
            if kata:
                out[kata[-1]] = (m.group(1), kata[0])
    return out


def _isi_ber_auth(blocks, nama, fname=""):
    """Fungsi `nama` di modul ini menegakkan auth di isinya sendiri (langsung atau lewat pembantu `_x` modul itu)?"""
    pembantu = _auth_helpers(blocks, fname)
    for n, _, body in blocks:
        text = "\n".join(body)
        if n == nama and (_direct_enforced(text, body, fname) or TOLAK_401.search(text)
                          or any(re.search(r"(?<![\w.])" + h + r"\s*\(", text) for h in pembantu - {nama})):
            return True
    return False


def _argumen(text, awal):
    """Isi kurung panggilan yang dibuka tepat sebelum `awal` (kurung bersarang ikut)."""
    dalam = 1
    for i in range(awal, len(text)):
        dalam += {"(": 1, ")": -1}.get(text[i], 0)
        if not dalam:
            return text[awal:i]
    return ""


def _lewat_pembantu(text, body, blocks, impor, modul, fname=""):
    """Panggilan ber-`request` di badan rute yang fungsinya menegakkan auth (satu tingkat, lihat catatan G2-D)."""
    for m in re.finditer(r"(?<![\w.])((?:(\w+)\.)?(\w+))\(", text):
        (utuh, alias, nama), arg = m.groups(), _argumen(text, m.end())
        if re.search(r"\bdef\s+$", text[:m.start()]) or not re.search(r"\brequest\b(?!\s*:)", arg) or swallowed(body, utuh):
            continue
        if alias:
            asal = impor.get(alias)
            isi = modul(".".join(asal)) if asal else None
        elif nama in impor:
            isi, nama = modul(impor[nama][0]), impor[nama][1]
        else:
            if _isi_ber_auth(blocks, nama, fname):
                return True
            continue
        if isi and _isi_ber_auth(list(_blocks(isi.splitlines())), nama):
            return True
    return False


def scan_source(fname, lines, g, modul=baca_modul):
    """Nilai SATU sumber router. Dipisah dari main() supaya bisa diuji-merah (`modul` = pembaca isi modul lain)."""
    blocks = list(_blocks(lines))
    helpers = _auth_helpers(blocks, fname)
    impor = _impor("\n".join(lines))
    decs = [(i, m.group(1).upper(), m.group(2)) for i, ln in enumerate(lines)
            for m in [DEC_RE.search(ln)] if m]
    for idx, (i, method, path) in enumerate(decs):
        end = decs[idx + 1][0] if idx + 1 < len(decs) else len(lines)
        body = lines[i:end]
        text = "\n".join(body)
        key = f"{method} {path}"
        if key in PUBLIC_ALLOWLIST:
            continue
        g.bump()
        if _direct_enforced(text, body, fname):
            continue
        if any((h + "(") in text for h in helpers):  # delegasi ke helper auth
            continue
        if _lewat_pembantu(text, body, blocks, impor, modul, fname):
            continue
        soft_hit = [s for s in SOFT if (s + "(") in text]
        if soft_hit:
            g.add(f"{fname}: `{key}` memakai {soft_hit} TAPI ditelan try/except → "
                  f"401 di-swallow (dapat diakses TANPA login). Angkat auth ke luar try / pakai require_permission.")
        else:
            g.add(f"{fname}: `{key}` TIDAK menegakkan auth "
                  f"(require_permission/require_any_permission/require_role/current_user/entity_ctx) → "
                  f"dapat diakses TANPA login. Tambah enforcer atau daftarkan di PUBLIC_ALLOWLIST bila memang publik.")


# ─── BUKTI-MERAH ─────────────────────────────────────────────────────────────
def _case(src, fname="fake.py"):
    g = Guard("INV-AUTH-01", "self-test")
    g.violations, g.checks = [], 0
    scan_source(fname, src.strip("\n").splitlines(), g, MODUL_UJI.get)
    return len(g.violations)


#: Modul tiruan untuk kasus "pembantu di modul lain".
MODUL_UJI = {
    "routers.lain": '''
async def _izin(request):
    return await require_permission(request, "design", "manage")

async def _pakai(gid, request):
    actor = await _izin(request)
    return actor

async def _tanpa(gid, request):
    return await db.x.find_one({"id": gid})

async def _dua_tingkat(gid, request):
    return await jauh.periksa(request)
''',
    "services.perangkat": '''
async def device_from(request):
    key = request.headers.get("X-Device-Key")
    if not key:
        raise err(401, "DEVICE_KEY_REQUIRED", "wajib")
    return key

async def config(request):
    return {}
''',
    "services.jauh": '''
async def periksa(request):
    return await current_user(request)
''',
}


def self_test():
    """Penjaga ini harus MENUDUH endpoint tanpa auth & MENERIMA enforcer keras (3 izin + 2 konteks handheld)."""
    kasus = [
        ("endpoint tanpa enforcer apa pun → MERAH", '''
@router.get("/bocor")
async def bocor(request: Request):
    return await db.things.find().to_list(50)
''', 1),
        ("require_permission → hijau", '''
@router.get("/aman")
async def aman(request: Request):
    await require_permission(request, "order", "view")
    return []
''', 0),
        ("require_any_permission → hijau (akar tuduhan palsu 2026-08-15)", '''
@router.get("/sales-return-policies/{policy_id}")
async def detail(policy_id: str, request: Request):
    await require_any_permission(request, [("settings", "view"), ("sales_return", "view")])
    return {}
''', 0),
        ("require_role → hijau", '''
@router.post("/khusus-admin")
async def khusus(request: Request):
    await require_role(request, ["admin"])
    return {}
''', 0),
        ("current_user ditelan try/except → MERAH", '''
@router.get("/senyap")
async def senyap(request: Request):
    try:
        await current_user(request)
    except Exception:
        pass
    return []
''', 1),
        ("current_user di luar try → hijau", '''
@router.get("/lunak")
async def lunak(request: Request):
    await current_user(request)
    return []
''', 0),
        ("delegasi ke helper lokal ber-auth → hijau", '''
async def _ctx(request: Request):
    return await require_permission(request, "order", "view")


@router.get("/via-helper")
async def via_helper(request: Request):
    actor = await _ctx(request)
    return [actor]
''', 0),
        ("PUBLIC_ALLOWLIST dihormati → hijau", '''
@router.post("/auth/login")
async def login(payload: dict):
    return {"token": "x"}
''', 0),
        ("konteks handheld core.context → hijau", '''
@router.get("/me")
async def me(request: Request):
    return await core.me(await core.context(request))
''', 0, "handheld.py"),
        ("konteks handheld core.kind_context → hijau", '''
@router.post("/batches")
async def batch(payload: BatchIn, request: Request):
    ctx = await core.kind_context(request, payload.kind)
    return await sync.submit(ctx, payload)
''', 0, "handheld.py"),
        ("handler handheld tanpa konteks (kunci perangkat saja / alias lain) → MERAH", '''
@router.get("/tanpa-konteks")
async def tanpa_konteks(request: Request):
    dev = await core.device_from(request)
    return await hh_core.context_info(dev, other_core.context(request))
''', 1, "handheld.py"),
        ("router LAIN dengan alias `core` (core.context / core.kind_context) → MERAH", '''
@router.get("/bukan-handheld")
async def bukan_handheld(request: Request):
    return await core.me(await core.context(request))


@router.post("/bukan-handheld/batches")
async def bukan_handheld_batch(payload: BatchIn, request: Request):
    return await sync.submit(await core.kind_context(request, payload.kind), payload)
''', 2, "lain.py"),
        ("pembantu ber-auth yang diimpor → hijau", '''
from routers.lain import _pakai

@router.post("/d/{gid}/submit")
async def submit(gid: str, request: Request):
    return await _pakai(gid, request)
''', 0),
        ("pembantu yang diimpor TIDAK menegakkan auth → MERAH", '''
from routers.lain import _tanpa

@router.post("/d/{gid}/bocor")
async def bocor2(gid: str, request: Request):
    return await _tanpa(gid, request)
''', 1),
        ("pembantu yang meneruskan ke modul ketiga → MERAH (satu tingkat saja)", '''
from routers.lain import _dua_tingkat

@router.post("/d/{gid}/dua")
async def dua(gid: str, request: Request):
    return await _dua_tingkat(gid, request)
''', 1),
        ("pembantu ber-auth ditelan try/except → MERAH", '''
from routers.lain import _pakai

@router.post("/d/{gid}/telan")
async def telan(gid: str, request: Request):
    try:
        await _pakai(gid, request)
    except Exception:
        pass
    return {}
''', 1),
        ("kunci perangkat ditolak 401 di layanannya → hijau", '''
from services import perangkat as pr

@router.get("/device/config")
async def cfg(request: Request):
    return await pr.device_from(request)
''', 0),
        ("layanan lain di modul yang sama tanpa auth → MERAH", '''
from services import perangkat as pr

@router.get("/device/lain")
async def cfg2(request: Request):
    return await pr.config(request)
''', 1),
        ("memakai fungsi rute lain yang ber-auth → hijau", '''
@router.get("/hasil/{rid}")
async def get_result(rid: str, request: Request):
    await require_permission(request, "ai", "view")
    return {}

@router.get("/hasil/{rid}/export")
async def export_result(rid: str, request: Request):
    return await get_result(rid.strip(), request)
''', 0),
        ("nama sama milik objek lain, atau tanpa `request` → MERAH", '''
@router.get("/hasil/{rid}")
async def get_result(rid: str, request: Request):
    await require_permission(request, "ai", "view")
    return {}

@router.get("/a/{rid}")
async def a(rid: str, request: Request):
    return await mesin.get_result(rid, request)

@router.get("/b/{rid}")
async def b(rid: str):
    return await get_result(rid)
''', 2),
    ]
    gagal = 0
    print(f"{B}== SELF-TEST INV-AUTH-01 (penjaga auth harus bisa MEMERAH) =={X}")
    for nama, src, harap, *berkas in kasus:
        got = _case(src, *berkas)
        ok_ = got == harap
        gagal += 0 if ok_ else 1
        print(f"  [{G + 'PASS' + X if ok_ else R + 'FAIL' + X}] {nama}  "
              f"(harap={harap} pelanggaran, dapat={got})")
    if gagal:
        print(f"{R}{B}  SELF-TEST MERAH — penjaga auth tidak bisa dipercaya.{X}")
    else:
        print(f"{G}  HIJAU — penjaga terbukti menuduh endpoint tanpa auth "
              f"dan menerima enforcer keras (termasuk konteks handheld).{X}")
    return gagal


def main() -> int:
    g = Guard("INV-AUTH-01", "Tiap endpoint router menegakkan auth (kecuali PUBLIC_ALLOWLIST)")
    for fp in sorted((BACKEND / "routers").glob("*.py")):
        if fp.name == "__init__.py":
            continue
        scan_source(fp.name, fp.read_text().splitlines(), g)
    return g.finish()


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(1 if self_test() else 0)
    sys.exit(main())
