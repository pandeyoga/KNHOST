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

CATATAN 2026-12-25 (G2-D — jalan kode, bukan pencarian kata; pembantu di modul lain ditelusuri SATU tingkat)
------------------------------------------------------------------------------------------------------------
Penegak harus dilewati di SETIAP jalan yang selesai: panggilan di satu cabang `if`, di kode mati (`if False`, sesudah
`return`), di sisi kanan `and`/`or`, atau ditelan try/except tidak dihitung. Penolakan 401 yang ditulis sendiri dihitung hanya
bila syaratnya kunci yang dibawa permintaan (`request.headers` / `cookies`) dan kunci kosong ikut ditolak.

Tujuh rute dituduh palsu karena izinnya diperiksa di pembantu yang diimpor (`_ai_user`, `_do_transition`), di fungsi rute
lain pada berkas yang sama (`get_result`), atau lewat kunci perangkat (`core.device_from`). Kini panggilan yang MEMBAWA
`request` diikuti ke isi fungsinya: fungsi di berkas yang sama, atau yang diimpor (`from m import f`, `m.f`). Yang sah hanya
fungsi yang ISINYA SENDIRI menegakkan auth: enforcer di atas, pembantu ber-auth di modul itu, atau menolak 401 sendiri.
Pembantu yang meneruskan lagi ke modul ketiga, yang tidak menerima `request`, atau yang panggilannya ditelan try/except
tetap MERAH (`--self-test`). Tidak ada daftar nama yang dikecualikan.
"""
import ast
import os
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

METODE = {"get", "post", "patch", "put", "delete"}
FUNGSI = (ast.FunctionDef, ast.AsyncFunctionDef)
GALAT_TULIS = "tidak bisa dibaca Python (galat penulisan kode)"


def baca_modul(nama):
    """Isi modul backend bernama titik (`services.handheld_core`), atau None bila bukan modul repo ini."""
    fp = BACKEND.joinpath(*nama.split(".")).with_suffix(".py")
    return fp.read_text(encoding="utf-8") if fp.is_file() else None


def _titik(f):
    """"require_permission" / "core.context" dari sasaran panggilan (kosong bila bukan nama biasa)."""
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
        return f"{f.value.id}.{f.attr}"
    return ""


def _nama(x):
    return {a.id for a in ast.walk(x) if isinstance(a, ast.Name)}


def _tetap(x):
    """Nilai kebenaran sebuah syarat yang tertulis mati (`if False`, `if 0`, `if TYPE_CHECKING`), atau None."""
    if isinstance(x, ast.Constant):
        return bool(x.value)
    if isinstance(x, ast.Name) and x.id == "TYPE_CHECKING":
        return False
    if isinstance(x, ast.UnaryOp) and isinstance(x.op, ast.Not):
        v = _tetap(x.operand)
        return None if v is None else not v
    if isinstance(x, ast.BoolOp):
        v = [_tetap(i) for i in x.values]
        if isinstance(x.op, ast.And):
            return False if False in v else True if all(v) else None
        return True if True in v else False if all(i is False for i in v) else None
    return None


def _dari_kunci(x, asal):
    """Isi ungkapan ini berasal dari kunci yang dibawa permintaan (`request.headers` / `request.cookies`)?"""
    return bool(_nama(x) & asal) or any(isinstance(a, ast.Attribute) and a.attr in ("headers", "cookies") and isinstance(a.value, ast.Name)
                                        and a.value.id == "request" for a in ast.walk(x))


def _bila_kosong(x, asal):
    """Nilai syarat ini bila permintaan TIDAK membawa kunci: True / False, atau None bila tidak bisa dipastikan."""
    tetap = _tetap(x)
    if tetap is not None:
        return tetap
    if isinstance(x, ast.UnaryOp) and isinstance(x.op, ast.Not):
        v = _bila_kosong(x.operand, asal)
        return None if v is None else not v
    if isinstance(x, ast.BoolOp):
        v = [_bila_kosong(i, asal) for i in x.values]
        if isinstance(x.op, ast.And):
            return False if False in v else True if all(v) else None
        return True if True in v else False if all(i is False for i in v) else None
    if isinstance(x, ast.Compare) and _dari_kunci(x.left, asal):
        return isinstance(x.ops[0], (ast.Is, ast.NotEq, ast.NotIn)) if len(x.ops) == 1 else None
    if isinstance(x, (ast.Name, ast.Call, ast.Attribute)):
        return False if _dari_kunci(x, asal) else None
    return None


class Berkas:
    """Satu berkas backend: fungsinya, impornya, dan fungsi mana yang PASTI menegakkan auth."""

    def __init__(self, teks, fname="", modul=baca_modul, dalam=0):
        self.fname, self.modul, self.dalam, self.simpan = fname, modul, dalam, {}
        self.pohon = ast.parse(teks)
        self.fungsi = {x.name: x for x in ast.walk(self.pohon) if isinstance(x, FUNGSI)}
        self.impor = {(a.asname or a.name): (x.module, a.name) for x in ast.walk(self.pohon)
                      if isinstance(x, ast.ImportFrom) and x.module and not x.level for a in x.names}

    def keras(self, nama):
        return nama in HARD or (nama in HARD_HANDHELD and self.fname == BERKAS_HANDHELD)

    def menegakkan(self, c):
        """Panggilan ini menegakkan auth: enforcer, atau pembantu yang isinya pasti menegakkannya."""
        nama = _titik(c.func)
        if self.keras(nama) or nama in SOFT:
            return True
        if not nama or not any("request" in _nama(a) for a in [*c.args, *(k.value for k in c.keywords)]):
            return False
        alias, _, ekor = nama.rpartition(".")
        if not alias and nama in self.fungsi:
            return self.pasti(nama)
        if self.dalam or (alias or nama) not in self.impor:   # modul lain: satu tingkat saja
            return False
        m, asli = self.impor[alias or nama]
        isi = self.modul(f"{m}.{asli}" if alias else m)
        return isi is not None and Berkas(isi, "", self.modul, self.dalam + 1).pasti(ekor if alias else asli)

    def pasti(self, nama):
        if nama not in self.simpan:
            self.simpan[nama] = False   # pemanggilan berputar tidak dihitung
            f = self.fungsi.get(nama)
            self.simpan[nama] = f is not None and self.alur(f.body, set()) is True
        return self.simpan[nama]

    def ungkapan(self, x):
        """Ungkapan ini PASTI menjalankan panggilan yang menegakkan auth (cabang `a and …` / `… if a else …` tidak pasti)."""
        if x is None or isinstance(x, (ast.Lambda, *FUNGSI)):
            return False
        if isinstance(x, ast.BoolOp):
            return self.ungkapan(x.values[0])
        if isinstance(x, ast.IfExp):
            return self.ungkapan(x.test) or (self.ungkapan(x.body) and self.ungkapan(x.orelse))
        if isinstance(x, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
            return self.ungkapan(x.generators[0].iter)
        if isinstance(x, ast.Call) and self.menegakkan(x):
            return True
        return any(self.ungkapan(a) for a in ast.iter_child_nodes(x) if isinstance(a, (ast.expr, ast.keyword)))

    def alur(self, isi, asal):
        """Telusuri pernyataan berurutan. True = setiap jalan lewat penegak atau berakhir ditolak; False = ada jalan yang
        selesai (`return`) tanpa penegak; None = jalan masih terbuka sampai akhir blok ini. `asal` = nama yang isinya berasal
        dari kunci di `request`: menolak 401 karena kunci itu kosong atau tidak dikenal dihitung menegakkan auth."""
        for s in isi:
            if isinstance(s, FUNGSI):
                continue
            if isinstance(s, ast.Raise):
                return True
            if isinstance(s, ast.If):
                tetap = _tetap(s.test)
                if tetap is not None:
                    h = self.alur(s.body if tetap else s.orelse, asal)
                    if h is not None:
                        return h
                    continue
                if self.ungkapan(s.test):
                    return True
                if _dari_kunci(s.test, asal) and _bila_kosong(s.test, asal) is not False and any(self.tolak_401(x) for x in s.body):
                    return True
                ya, tidak = self.alur(s.body, asal), self.alur(s.orelse, asal)
                if ya is False or tidak is False:
                    return False
                if ya and tidak:
                    return True
                continue
            if isinstance(s, ast.Try):
                h = self.alur(s.body, asal)
                ditelan = [self.alur(p.body, asal) for p in s.handlers]
                if h is True and all(d is True for d in ditelan):
                    return True
                if h is False or False in ditelan:
                    return False
                h = self.alur(s.finalbody, asal)
                if h is not None:
                    return h
                continue
            if isinstance(s, (ast.With, ast.AsyncWith)):
                if any(self.ungkapan(i.context_expr) for i in s.items):
                    return True
                h = self.alur(s.body, asal)
                if h is not None:
                    return h
                continue
            if isinstance(s, (ast.For, ast.AsyncFor, ast.While)):
                if self.ungkapan(s.test if isinstance(s, ast.While) else s.iter):
                    return True
                if self.alur(s.body, asal) is False:
                    return False
                continue
            if self.ungkapan(getattr(s, "value", None) if isinstance(s, (ast.Return, ast.Expr, ast.Assign, ast.AnnAssign, ast.AugAssign)) else None):
                return True
            if isinstance(s, ast.Return):
                return False
            if isinstance(s, (ast.Assign, ast.AnnAssign)) and s.value is not None and _dari_kunci(s.value, asal):
                for u in (s.targets if isinstance(s, ast.Assign) else [s.target]):
                    asal = asal | _nama(u)
        return None

    @staticmethod
    def tolak_401(s):
        if not (isinstance(s, ast.Raise) and isinstance(s.exc, ast.Call)):
            return False
        c = s.exc
        nilai = [*c.args[:1], *(k.value for k in c.keywords if k.arg == "status_code")]
        return any(isinstance(v, ast.Constant) and v.value == 401 for v in nilai)


def scan_source(fname, lines, g, modul=baca_modul):
    """Nilai SATU sumber router. Dipisah dari main() supaya bisa diuji-merah (`modul` = pembaca isi modul lain)."""
    try:
        b = Berkas("\n".join(lines), fname, modul)
    except SyntaxError as e:
        g.bump()
        g.add(f"{fname}:{e.lineno} {GALAT_TULIS} → perbaiki dulu baris itu, lalu jalankan penjaga ini lagi.")
        return
    for f in (x for x in ast.walk(b.pohon) if isinstance(x, FUNGSI)):
        for d in f.decorator_list:
            if not (isinstance(d, ast.Call) and isinstance(d.func, ast.Attribute) and d.func.attr in METODE
                    and _titik(d.func).startswith("router.") and d.args and isinstance(d.args[0], ast.Constant)):
                continue
            key = f"{d.func.attr.upper()} {d.args[0].value}"
            if key in PUBLIC_ALLOWLIST:
                continue
            g.bump()
            if b.alur(f.body, set()) is True:
                continue
            ada = sorted({_titik(c.func) for c in ast.walk(f) if isinstance(c, ast.Call) and b.menegakkan(c)})
            if ada:
                g.add(f"{fname}: `{key}` memanggil {ada}, tetapi ada jalan yang selesai TANPA melewatinya (di cabang, di kode mati, "
                      f"atau ditelan try/except) → dapat diakses TANPA login. Panggil di awal fungsi, di luar cabang.")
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

async def _mati(request):
    if False:
        await require_permission(request, "design", "manage")
    return {}

async def _tak_terkait(request, halaman):
    if halaman == 99 or request.query_params.get("x") == "y":
        raise HTTPException(401, "salah")
    return {}

async def _lolos_kosong(request):
    kunci = request.headers.get("X-Device-Key")
    if kunci and kunci != "abc":
        raise HTTPException(status_code=401, detail="salah")
    return {}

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
    kasus += [
        ("penegak di kode mati (`if False`, sesudah return) → MERAH", '''
@router.get("/mati")
async def mati(request: Request):
    if False:
        await require_permission(request, "order", "view")
    return []

@router.get("/mati2")
async def mati2(request: Request):
    return []
    await require_permission(request, "order", "view")
''', 2),
        ("penegak hanya di satu cabang → MERAH; di kedua cabang → hijau", '''
@router.get("/satu")
async def satu(request: Request, semua: bool = False):
    if semua:
        await require_permission(request, "order", "view")
    return []

@router.get("/dua")
async def dua(request: Request, semua: bool = False):
    if semua:
        await require_permission(request, "order", "view")
    else:
        await require_permission(request, "order", "create")
    return []
''', 1),
        ("pembantu: penegak di kode mati, atau 401 di cabang yang tidak terkait kunci → MERAH", '''
from routers.lain import _mati, _tak_terkait, _lolos_kosong

@router.get("/a")
async def a(request: Request):
    return await _mati(request)

@router.get("/b")
async def b(request: Request):
    return await _tak_terkait(request, 1)

@router.get("/c")
async def c(request: Request):
    return await _lolos_kosong(request)
''', 3),
        ("pulang lebih dulu sebelum penegak → MERAH; ditolak lebih dulu (400) → hijau", '''
@router.get("/dulu")
async def dulu(request: Request, q: str = ""):
    if not q:
        return await db.x.find().to_list(5)
    await require_permission(request, "order", "view")
    return []

@router.get("/tolak")
async def tolak(request: Request, q: str = ""):
    if not q:
        raise HTTPException(400, "isi dulu")
    await require_permission(request, "order", "view")
    return []
''', 1),
        ("penegak di sisi kanan `and` → MERAH", '''
@router.get("/kanan")
async def kanan(request: Request, x: bool = False):
    aktor = x and await current_user(request)
    return [aktor]
''', 1),
        ("berkas bergalat penulisan → MERAH, bukan berhenti", "def f(:\n    pass", 1),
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
