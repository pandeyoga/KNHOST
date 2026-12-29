"""Uji titik mati (G7-T): proses backend SUNGGUHAN dihentikan `SIGKILL` tepat sebelum tulisan database ke-k.

Cara kerja: aplikasi diimpor sekali, lalu tiap percobaan `fork` satu proses anak yang menjalankan server HTTP (uvicorn) di
soket sendiri. Anak "korban" menghitung tulisan ke MongoDB selama satu permintaan dan membunuh dirinya sendiri dengan
SIGKILL sebelum tulisan ke-k terkirim; tidak ada `finally`/kompensasi yang sempat jalan. Sesudah itu anak baru (= server
dinyalakan lagi) menerima permintaan berikutnya. DB wajib berawalan `uji_`.

Lingkungan: MONGO_URL, DB_NAME, KN_BACKEND (folder backend yang diuji; bawaan backend di repo ini).
"""
import json
import os
import re
import signal
import sys
import tempfile
import threading
import time

AKAR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BACKEND = os.environ.get("KN_BACKEND") or os.path.join(AKAR, "backend")
os.environ.setdefault("MONGO_URL", "mongodb://127.0.0.1:27017")
os.environ.setdefault("TZ", "Asia/Jakarta")
os.environ["KN_DISABLE_SCHEDULER"] = "1"
os.environ.setdefault("CORS_ORIGINS", "http://localhost:3000")
DBN = os.environ.get("DB_NAME", "")
if not DBN.startswith("uji_"):
    raise SystemExit("DB_NAME wajib berawalan uji_")
sys.dont_write_bytecode = True
sys.path.insert(0, BACKEND)
_ASAL = os.getcwd()
os.chdir(BACKEND)

import logging  # noqa: E402

import httpx  # noqa: E402
from pymongo import MongoClient  # noqa: E402

import server  # noqa: E402  (aplikasi yang diuji)

logging.disable(logging.CRITICAL)
from services import pegangan  # noqa: E402

pegangan.DETAK, pegangan.BATAS = 0.2, 0.6   # aslinya 30 dan 90 detik; uji beku hanya membekukan beberapa detik
mdb = MongoClient(os.environ["MONGO_URL"], connect=False)[DBN]

# Tulisan yang tidak menentukan isi uang/stok: tidak dihitung sebagai titik mati.
ABAIKAN = {"audit_logs", "notifications", "sessions", "activity_logs", "login_attempts", "ai_fact_state", "turn_marks",
           "data_hygiene_log", "customer_balances", "journal_posting_cache", "doc_events",
           "order_work_locks"}   # kunci pendek per pesanan: lepas sendiri 60 detik sesudah prosesnya mati
TULIS = ("insert_one", "insert_many", "update_one", "update_many", "delete_one", "delete_many", "replace_one",
         "find_one_and_update", "find_one_and_replace", "find_one_and_delete", "bulk_write")
_hitung = {"aktif": False, "n": 0, "k": 0, "log": None, "sinyal": signal.SIGKILL}
_ekor = []


def _putaran_sama(nama: str) -> bool:
    """Saldo dihitung ulang per lot/roll dalam satu gelung: putaran pertama dan kedua dihitung, putaran ketiga dan
    seterusnya (tulisan yang persis sama, dokumen lain) tidak. Jumlah titiknya jadi tidak ikut membesar bersama isi DB uji."""
    _ekor.append(nama)
    del _ekor[:-6]
    return any(len(_ekor) >= 3 * p and _ekor[-p:] == _ekor[-2 * p:-p] == _ekor[-3 * p:-2 * p] for p in (1, 2))


def _pasang() -> None:
    from motor.motor_asyncio import AsyncIOMotorCollection as C
    for nama in TULIS:
        asli = getattr(C, nama)

        def bungkus(self, *a, _asli=asli, _nama=nama, **kw):
            if _hitung["aktif"] and self.name not in ABAIKAN and not _putaran_sama(f"{self.name}.{_nama}"):
                _hitung["n"] += 1
                with open(_hitung["log"], "a") as f:
                    f.write(f"{self.name}.{_nama}\n")
                if _hitung["n"] == _hitung["k"]:
                    os.kill(os.getpid(), _hitung["sinyal"])
            return _asli(self, *a, **kw)
        setattr(C, nama, bungkus)


_pasang()


def _sandi() -> str:
    t = open(os.path.join(AKAR, "AGENTS.md"), encoding="utf-8").read()
    return re.search(r"admin@kainnusantara\.id` / `([^`]+)`", t).group(1)


class Server:
    """Satu proses server (anak `fork`). `k` > 0 = bunuh diri sebelum tulisan ke-k permintaan yang ditandai; `beku` = membeku di sana
    (SIGSTOP) sampai dibangunkan (`bekukan`)."""

    def __init__(self, k: int = 0, startup: bool = False, beku: bool = False):
        self.dir = tempfile.mkdtemp(prefix="mati_")
        self.sok, self.log = os.path.join(self.dir, "s"), os.path.join(self.dir, "log")
        open(self.log, "w").close()
        self.pid = os.fork()
        if self.pid == 0:
            import ctypes

            import uvicorn
            ctypes.CDLL(None).prctl(1, signal.SIGKILL)   # ikut mati bersama proses uji (Linux PR_SET_PDEATHSIG)
            siap = {}

            async def app(scope, receive, send):
                if not startup and not siap:   # yang biasanya dimuat saat menyala: peran kustom, grade, jenis kain
                    siap["ya"] = 1
                    from services import custom_role_service, fabric_type_master_service, grade_master_service
                    await custom_role_service.sync_registry()
                    await grade_master_service.load()
                    await fabric_type_master_service.load()
                if scope["type"] == "http" and any(n == b"x-uji-mati" for n, _ in scope["headers"]):
                    _hitung.update(aktif=True, n=0, k=k, log=self.log, sinyal=signal.SIGSTOP if beku else signal.SIGKILL)
                    _ekor.clear()
                await server.app(scope, receive, send)
            dn = os.open(os.devnull, os.O_WRONLY)
            os.dup2(dn, 1)
            os.dup2(dn, 2)
            uvicorn.run(app, uds=self.sok, log_level="critical", lifespan="on" if startup else "off",
                        timeout_keep_alive=3600)   # mesin sibuk: jeda antar permintaan bisa lebih dari 5 detik
            os._exit(0)
        self.c = httpx.Client(transport=httpx.HTTPTransport(uds=self.sok), base_url="http://uji", timeout=300)
        for _ in range(3000):
            try:
                if self.c.get("/api/").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.02)
        raise SystemExit("server uji gagal menyala")

    def __call__(self, m, p, body=None, u="admin", ent="ent_ksc", key="", tandai=False, params=None, h2=None, berkas=None):
        h = {"Authorization": "Bearer " + tok(u), "X-Entity-Id": ent, **(h2 or {})}
        if key:
            h["Idempotency-Key"] = key
        if tandai:
            h["x-uji-mati"] = "1"
        try:
            # `berkas` = unggahan `{isian: (nama, isi, jenis)}`; `body` ikut sebagai isian formulirnya
            isi = {"data": body, "files": berkas} if berkas else {"json": body}
            r = self.c.request(m, "/api" + p, headers=h, params=params, **isi)
        except httpx.HTTPError as e:
            return 0, f"PUTUS {type(e).__name__}"
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, r.text

    def tulisan(self):
        return open(self.log).read().split()

    def tutup(self, putus: bool = False) -> int:
        """→ sinyal yang mematikan proses (9 = SIGKILL dari dirinya sendiri), atau 0 bila kita yang menghentikannya."""
        self.c.close()
        if putus:   # sambungannya putus: prosesnya sudah/sedang mati sendiri
            _, st = os.waitpid(self.pid, 0)
            return os.WTERMSIG(st) if os.WIFSIGNALED(st) else 0
        os.kill(self.pid, signal.SIGKILL)
        os.waitpid(self.pid, 0)
        return 0


_tok = {}


def tok(u: str) -> str:
    if u not in _tok:
        s = mdb.users.find_one({"email": f"{u}@kainnusantara.id"}, {"_id": 0, "id": 1})
        srv = sehat()
        srv.c.cookies.clear()   # masuk memutar sesi yang ada di kuki; tiap akun uji punya sesinya sendiri
        r = srv.c.post("/api/auth/login", json={"email": f"{u}@kainnusantara.id", "password": _sandi()})
        if r.status_code != 200 or not s:
            raise SystemExit(f"login {u} gagal: {r.status_code}")
        _tok[u] = r.json()["token"]
        srv.c.cookies.clear()
    return _tok[u]


def sehat() -> Server:
    """Server sehat bersama untuk menyiapkan data."""
    if getattr(tok, "server", None) is None:
        tok.server = Server()
    return tok.server


def bunuh(k, m, p, body=None, **kw):
    """Kirim satu permintaan ke server yang mati sebelum tulisan ke-k. → (mati?, jawaban, daftar tulisan yang dimulai)."""
    tok(kw.get("u", "admin"))
    s = Server(k)
    r = s(m, p, body, tandai=True, **kw)
    log = s.tulisan()
    return s.tutup(putus=r[0] == 0) == 9, r, log


def bekukan(k, sela, m, p, body=None, **kw):
    """Seperti `bunuh`, tetapi servernya hanya membeku sebelum tulisan ke-k: `sela()` (perbuatan orang lain) dijalankan, lalu ia dibangunkan
    dan meneruskan. → (sempat membeku?, jawaban `sela`, jawaban permintaannya, daftar tulisan)."""
    tok(kw.get("u", "admin"))
    s, hasil = Server(k, beku=True), {}
    th = threading.Thread(target=lambda: hasil.update(r=s(m, p, body, tandai=True, **kw)))
    th.start()
    beku = False
    while th.is_alive() and not beku:
        beku = open(f"/proc/{s.pid}/stat").read().rsplit(")", 1)[1].split()[0] == "T"
        time.sleep(0.02)
    log = s.tulisan()
    y = sela() if beku else None
    if beku:
        os.kill(s.pid, signal.SIGCONT)
    th.join()
    s.tutup()
    return beku, y, hasil["r"], log


def pendek(x, n=160) -> str:
    return json.dumps(x, ensure_ascii=False, default=str)[:n]


def neraca(ent, sejak=""):
    """Σ per akun jurnal hidup PT `ent` (dan pemeriksaan tiap jurnal seimbang)."""
    out = {}
    for je in mdb.journal_entries.find({"entity_id": ent, "status": {"$ne": "void"}, "created_at": {"$gte": sejak}},
                                       {"lines": 1, "number": 1}):
        d = c = 0
        for ln in je["lines"]:
            d += ln.get("debit") or 0
            c += ln.get("credit") or 0
            out[ln["account_code"]] = round(out.get(ln["account_code"], 0) + (ln.get("debit") or 0) - (ln.get("credit") or 0), 2)
        if round(d - c, 2):
            raise SystemExit(f"jurnal {je.get('number')} tidak seimbang")
    return {k: v for k, v in sorted(out.items()) if abs(v) > 0.004}


def kini() -> str:
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


WAKTU = ["updated_at", "created_at", "timestamp", "saga_lock.started_at", "saga_lock.sejak", "reversed_claim_at", "recalc_claim", "pricing.locked_at"]
SELALU = {"idempotency_keys", "niat_transaksi", "journal_entries", "cash_transactions", "shipments", "wms_tasks"}


def mundurkan(sejak, koleksi=(), menit=11):
    """Pengganti menunggu: waktu dokumen yang ditulis sejak `sejak` dimundurkan `menit` (hanya di DB uji)."""
    from datetime import datetime, timedelta
    d = timedelta(minutes=menit)
    for nama in set(koleksi) | SELALU:
        q = {"$or": [{f: {"$gt": sejak}} for f in WAKTU]}
        for x in mdb[nama].find(q, {f.split(".")[0]: 1 for f in WAKTU}):
            ubah = {}
            for f in WAKTU:
                v = x
                for bagian in f.split("."):
                    v = v.get(bagian) if isinstance(v, dict) else None
                if isinstance(v, str) and v > sejak:
                    ubah[f] = (datetime.fromisoformat(v) - d).isoformat()
            mdb[nama].update_one({"_id": x["_id"]}, {"$set": ubah})
    # kunci per orang/rekening/periode yang lepas sendiri sesudah beberapa menit
    for nama, f in (("cash_advance_locks", "mulai"), ("petty_float_locks", "mulai"), ("cash_count_locks", "mulai"), ("period_close_locks", "started_at")):
        for x in mdb[nama].find({f: {"$gt": sejak}}):
            mdb[nama].update_one({"_id": x["_id"]}, {"$set": {f: (datetime.fromisoformat(x[f]) - d).isoformat()}})
    for x in mdb.inventory_rolls.find({"correction_op.at": {"$gt": sejak}}, {"correction_op": 1}):   # kunci ubah data roll: 2 menit
        mdb.inventory_rolls.update_one({"_id": x["_id"]}, {"$set": {"correction_op.at": (datetime.fromisoformat(x["correction_op"]["at"]) - d).isoformat()}})
    for x in mdb.special_orders.find({"fulfillment_locks": {"$exists": True}}, {"fulfillment_locks": 1}):   # kunci realisasi per barang: 2 menit
        ubah = {f"fulfillment_locks.{k}.at": (datetime.fromisoformat(v["at"]) - d).isoformat() for k, v in x["fulfillment_locks"].items() if v["at"] > sejak}
        if ubah:
            mdb.special_orders.update_one({"_id": x["_id"]}, {"$set": ubah})
    for x in mdb.cycle_count_sessions.find({"roll_count.ops": {"$exists": True}}, {"roll_count.ops": 1}):   # pegangan per roll: 2 menit
        ubah = {f"roll_count.ops.{k}.lease.at": (datetime.fromisoformat(v["lease"]["at"]) - d).isoformat()
                for k, v in x["roll_count"]["ops"].items() if (v.get("lease") or {}).get("at", "") > sejak}
        if ubah:
            mdb.cycle_count_sessions.update_one({"_id": x["_id"]}, {"$set": ubah})
    for x in mdb.biaya_kirim.find({"dokumen.pada": {"$gt": sejak}}, {"dokumen": 1}):   # tanda "tagihannya sedang dibuat" di catatan ongkir: 2 menit
        mdb.biaya_kirim.update_one({"_id": x["_id"]}, {"$set": {f"dokumen.{i}.pada": (datetime.fromisoformat(v["pada"]) - d).isoformat()
                                                                 for i, v in enumerate(x["dokumen"]) if str(v.get("pada") or "") > sejak}})
    for x in mdb.order_work_locks.find({}):
        mdb.order_work_locks.update_one({"_id": x["_id"]}, {"$set": {"sampai": (datetime.fromisoformat(x["sampai"]) - d).isoformat()}})
    mdb.material_reservation_locks.update_many({"exp": {"$gt": time.time()}}, {"$inc": {"exp": -60 * menit}})   # kedaluwarsa 60 detik
    mdb.idempotency_keys.update_many({"status": "in_progress"}, [{"$set": {"expires_at": {
        "$dateSubtract": {"startDate": "$expires_at", "unit": "minute", "amount": menit}}}}])


def nyalakan_lagi():
    """Proses BARU (server menyala lagi) menjalankan penyapu yang sama dengan yang dijadwalkan. → ringkasannya."""
    r, w = os.pipe()
    pid = os.fork()
    if pid == 0:
        import asyncio

        async def jalan():
            from services import custom_role_service, grade_master_service, niat
            await custom_role_service.sync_registry()
            await grade_master_service.load()
            return await niat.sapu()
        try:
            hasil = asyncio.run(jalan())
        except BaseException as e:  # noqa: BLE001
            hasil = {"GALAT": repr(e)[:400]}
        os.write(w, json.dumps(hasil, default=str)[:60000].encode())
        os._exit(0)
    os.close(w)
    isi = b""
    while True:
        b = os.read(r, 65536)
        if not b:
            break
        isi += b
    os.close(r)
    os.waitpid(pid, 0)
    return json.loads(isi or b"{}")


def tiap_titik(nama, siap, aksi, keadaan, ks=None, rinci=False, bertahap=None):
    """Untuk tiap tulisan k: matikan → (umur dimajukan) → proses baru melanjutkan → pengguna mengirim ulang permintaan yang
    sama. Harapan: sesudah dilanjutkan keadaannya UTUH (sama dengan tanpa mati) atau sama sekali belum terjadi; sesudah
    dikirim ulang SELALU utuh — tidak pernah dua kali, tidak pernah separuh. `bertahap(keadaan)` = benar bila keadaan
    sesudah dilanjutkan adalah sebagian langkah yang masing-masing utuh (satu permintaan yang menerbitkan beberapa dokumen)."""
    c = siap()
    kosong = keadaan(c)
    m, p, b, kw = aksi(c)
    mati, r, log = bunuh(0, m, p, b, **kw)
    if r[0] != 200:
        raise SystemExit(f"{nama}: dasar gagal {r[0]} {pendek(r[1], 400)}")
    utuh = keadaan(c)
    print(f"== {nama}: {len(log)} tulisan, utuh = {pendek(utuh, 300)}", flush=True)
    buruk = 0
    if isinstance(ks, int):   # paling banyak sekian titik, tersebar rata dari yang pertama sampai yang terakhir
        ks = sorted({1 + round(i * (len(log) - 1) / max(1, ks - 1)) for i in range(ks)})
    for k in ks or range(1, len(log) + 1):
        if k > len(log):
            break
        t0 = kini()
        c = siap()
        m, p, b, kw = aksi(c)
        mati, r, lg = bunuh(k, m, p, b, **kw)
        a = keadaan(c)
        mundurkan(t0, {x.split(".")[0] for x in lg})
        s = nyalakan_lagi()
        t = keadaan(c)
        ul = sehat()(m, p, b, **kw)
        if ul[0] == 409 and "terputus" in pendek(ul[1], 400):   # kunci kirim ulang: percobaan pertama hanya memberi tahu
            ul = sehat()(m, p, b, **kw)
        z = keadaan(c)
        ok = (mati or r[0] == 200) and (t in (utuh, kosong) or bool(bertahap and bertahap(t))) and z == utuh
        buruk += not ok
        ket = "utuh" if t == utuh else "belum terjadi" if t == kosong else "sebagian utuh" if bertahap and bertahap(t) else "SEPARUH"
        print(f"{'OK ' if ok else 'BURUK'} k={k:2} {log[k - 1]:48} mati={'utuh' if a == utuh else 'belum' if a == kosong else 'separuh'} → lanjut={ket} "
              f"→ ulang {ul[0]} {'utuh' if z == utuh else 'RUSAK'}", flush=True)
        if not ok or rinci:
            def beda(x):
                return pendek({f: (x.get(f), utuh.get(f)) for f in utuh if x.get(f) != utuh.get(f)}, 900)
            print("     mati  ", beda(a), "\n     lanjut", beda(t), pendek(s, 500), "\n     ulang ", beda(z), pendek(ul[1], 300), flush=True)
    print(f"== {nama}: {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk
