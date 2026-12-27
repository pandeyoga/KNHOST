"""Jalur uji untuk audit pintu ganda: satu server + satu basis data sendiri, bisa dipulihkan, dan perubahannya bisa dibandingkan.

    from jalur import Jalur, banding
    j = Jalur(3)                              # jalur 3 = port 8230, basis data uji_pg3 (lihat `jalur.sh nyala 3`)
    s = j.masuk("sales", "ent_ksc")           # akun contoh tanpa @domain; s(metode, "/alamat", isi) -> (kode, jawaban)
    j.pulih(); s = j.masuk(...); ...pintu A...; a = j.jejak()
    j.pulih(); s = j.masuk(...); ...pintu B...; b = j.jejak()
    print(banding(a, b))                      # koleksi dan kolom yang hasilnya berbeda
    j.titik("sudah-dipesan"); ...; j.pulih("sudah-dipesan")   # titik awal sendiri
    serentak(lambda: a(...), lambda: b(...))  # dua orang bersamaan; j.bunuh(), j.nyala(), j.sapu() = server mati di tengah lalu pulih

`jejak()` = semua dokumen yang ditambah, diubah, atau dihapus sejak pulih terakhir, dengan id, nomor, dan waktu disamakan supaya dua
pintu bisa dibandingkan. Basis data dasar (`pg_dasar`) tidak pernah ditulis.
"""
from __future__ import annotations
import http.cookiejar, json, os, re, shutil, subprocess, threading, time, urllib.error, urllib.request
import bson
from collections import defaultdict
from pathlib import Path
from pymongo import DeleteOne, MongoClient, ReplaceOne

AKAR = Path(__file__).resolve().parents[4]
M = MongoClient("mongodb://127.0.0.1:27017", tz_aware=True)
SANDI = re.search(r"admin@kainnusantara\.id` / `([^`]+)`", (AKAR / "AGENTS.md").read_text())[1]
_WAKTU = bson.CodecOptions(tz_aware=True)
BISING = {"sys_scheduler_runs", "sessions", "login_attempts", "idempotency_keys", "request_metrics", "sys_heartbeat", "rate_limits", "user_presence", "live_events", "turn_marks"}
WAKTU = re.compile(r"^\d{4}-\d\d-\d\dT\d\d:\d\d")
NOMOR = re.compile(r"\b([A-Z]{2,6}/)?([A-Z]{2,6})-(\d{6}-)?\d{3,}\b")


class Sesi:
    def __init__(s, port, akun, pt=None):
        s.B = f"http://127.0.0.1:{port}/api"; s.pt = pt; s.tok = None
        s.o = urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        kode, r = s("POST", "/auth/login", {"email": akun if "@" in akun else akun + "@kainnusantara.id", "password": SANDI})
        if kode != 200: raise SystemExit(f"gagal masuk {akun}: {kode} {str(r)[:200]}")
        s.tok = (r or {}).get("token") or (r or {}).get("access_token"); s.user = (r or {}).get("user") or r

    def __call__(s, metode, alamat, isi=None, pt=None, kepala=None, berkas=None):
        h = dict(kepala or {}); e = pt or s.pt; data = None
        if e: h["X-Entity-Id"] = e
        if s.tok: h["Authorization"] = "Bearer " + s.tok
        if berkas:   # {"file": ("nama.jpg", b"...", "image/jpeg"), ...}; `isi` = kolom formulir lain
            b = "----kn" + os.urandom(6).hex(); data = b""
            for k, v in (isi or {}).items(): data += f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
            for k, (n, d, t) in berkas.items(): data += f'--{b}\r\nContent-Disposition: form-data; name="{k}"; filename="{n}"\r\nContent-Type: {t}\r\n\r\n'.encode() + d + b"\r\n"
            data += f"--{b}--\r\n".encode(); h["Content-Type"] = "multipart/form-data; boundary=" + b
        else:
            h.setdefault("Content-Type", "application/json"); data = None if isi is None else json.dumps(isi).encode()
        q = urllib.request.Request(s.B + alamat, method=metode, headers=h, data=data)
        try:
            r = s.o.open(q, timeout=90); d = r.read(); kode = r.status
        except urllib.error.HTTPError as x: d, kode = x.read(), x.code
        try: return kode, json.loads(d or b"null")
        except Exception: return kode, d


def _pecah(buf):
    """Pecah kumpulan dokumen BSON menjadi {kunci _id mentah: byte dokumen} tanpa mengurai isinya."""
    h, i, n = {}, 0, len(buf)
    while i < n:
        p = int.from_bytes(buf[i:i + 4], "little"); d = buf[i:i + p]; i += p
        if d[4] == 7 and d[5:9] == b"_id\0": k = d[9:21]
        elif d[4] == 2 and d[5:9] == b"_id\0": k = d[13:12 + int.from_bytes(d[9:13], "little")]
        else: k = bson.encode({"_id": bson.decode(d)["_id"]})
        h[bytes(k)] = bytes(d)
    return h

def _mentah(nama, k): return _pecah(b"".join(M[nama][k].find_raw_batches({}, batch_size=20000)))

def _mentah_dasar(k):
    """Isi data dasar disimpan di berkas supaya basis data tidak membacanya berulang kali."""
    f = Path(os.environ.get("KN_JALUR", "/tmp")) / "dasar" / f"{k}.bin"
    if not f.exists():
        f.parent.mkdir(parents=True, exist_ok=True); t = f.with_suffix(f".{os.getpid()}"); t.write_bytes(b"".join(M["pg_dasar"][k].find_raw_batches({}, batch_size=20000))); t.rename(f)
    return _pecah(f.read_bytes())


class Jalur:
    def __init__(j, n: int):
        j.n, j.port, j.nama = n, 8200 + 10 * n, f"uji_pg{n}"; j.db = M[j.nama]; j.dasar = "pg_dasar"

    def masuk(j, akun, pt=None): return Sesi(j.port, akun, pt)

    def _sama(j, a, b):
        return j._hash(a), j._hash(b)

    def _hash(j, nama):
        """Sidik isi tiap koleksi. Data dasar tidak pernah berubah, jadi sidiknya disimpan supaya basis data tidak menghitung ulang."""
        if "__" in nama: return json.loads((j._berkas(nama.split("__", 1)[1]) / "_sidik.json").read_text())
        if nama != "pg_dasar": return M[nama].command("dbHash")["collections"]
        f = Path(os.environ.get("KN_JALUR", "/tmp")) / "sidik_pg_dasar.json"
        if not f.exists(): f.write_text(json.dumps(M[nama].command("dbHash")["collections"]))
        return json.loads(f.read_text())

    def _berkas(j, titik): return Path(os.environ.get("KN_JALUR", "/tmp")) / "titik" / j.nama / titik

    def pulih(j, titik: str = ""):
        """Kembalikan isi basis data ke titik awal (hanya dokumen yang berubah yang ditulis ulang)."""
        asal = f"{j.nama}__{titik}" if titik else "pg_dasar"; ha, hb = j._sama(asal, j.nama)
        for k in set(ha) | set(hb):
            if ha.get(k) == hb.get(k): continue
            A = j._isi(asal, k) if k in ha else {}; B = _mentah(j.nama, k)
            ops = [DeleteOne({"_id": bson.decode(B[i])["_id"]}) for i in B if i not in A]
            for i, d in A.items():
                if B.get(i) != d: x = bson.decode(d); ops.append(ReplaceOne({"_id": x["_id"]}, x, upsert=True))
            ops.sort(key=lambda o: isinstance(o, ReplaceOne))   # hapus dulu, supaya nomor unik tidak bentrok
            for m in range(0, len(ops), 5000): j.db[k].bulk_write(ops[m:m + 5000], ordered=True)
        j.dasar = asal; return j

    def titik(j, nama: str):
        """Simpan keadaan sekarang sebagai titik awal bernama. Yang disimpan hanya bedanya dari data dasar, di berkas (tidak membuat basis data baru)."""
        D = j._berkas(nama); shutil.rmtree(D, ignore_errors=True); D.mkdir(parents=True); ha, d0 = j._hash(j.nama), j._hash("pg_dasar")
        for k in ha:
            if ha[k] == d0.get(k): continue
            A = _mentah_dasar(k) if k in d0 else {}; B = _mentah(j.nama, k)
            (D / f"{k}.bson").write_bytes(bson.encode({"hapus": [bson.decode(A[i])["_id"] for i in A if i not in B], "isi": [bson.decode(x) for i, x in B.items() if A.get(i) != x]}))
        (D / "_sidik.json").write_text(json.dumps(ha)); j.dasar = f"{j.nama}__{nama}"; return j

    def _isi(j, asal, k):
        """Isi mentah satu koleksi pada titik awal `asal`."""
        A = _mentah_dasar(k) if k in j._hash("pg_dasar") else {}
        if asal != "pg_dasar" and (f := j._berkas(asal.split("__", 1)[1]) / f"{k}.bson").exists():
            d = bson.decode(f.read_bytes())
            for i in _pecah(b"".join(bson.encode({"_id": q}) for q in d["hapus"])): A.pop(i, None)
            A.update(_pecah(b"".join(bson.encode(x) for x in d["isi"])))
        return A

    def jejak(j, mentah=False, bising=False):
        ha, hb = j._sama(j.dasar, j.nama); h = {}
        for k in sorted(set(ha) | set(hb)):
            if ha.get(k) == hb.get(k) or (k in BISING and not bising): continue
            A, B = j._isi(j.dasar, k), _mentah(j.nama, k); u = []; urai = lambda d: bson.decode(d, _WAKTU)
            A, B = {i: urai(d) for i, d in A.items() if B.get(i) != d}, {i: urai(d) for i, d in B.items() if A.get(i) != d}
            for i in B:
                if i not in A: u.append({"op": "tambah", "isi": {q: v for q, v in B[i].items() if q != "_id"}})
                elif A[i] != B[i]: u.append({"op": "ubah", "id": B[i].get("number") or B[i].get("id") or i, "isi": {q: [A[i].get(q), B[i].get(q)] for q in sorted(set(A[i]) | set(B[i])) if A[i].get(q) != B[i].get(q)}})
            u += [{"op": "hapus", "id": A[i].get("number") or A[i].get("id") or i, "isi": {}} for i in A if i not in B]
            if u: h[k] = u if mentah else [samakan(x) for x in u]
        return h


    # ── kejadian lapangan ──
    def bunuh(j):
        """Matikan server jalur ini seketika (server mati di tengah pekerjaan)."""
        os.kill(int((Path(os.environ["KN_JALUR"]) / f"be.{j.n}.pid").read_text()), 9)

    def nyala(j):
        """Nyalakan lagi server jalur ini; sesi yang ada tetap berlaku."""
        r = subprocess.run([str(Path(__file__).with_name("jalur.sh")), "nyala", str(j.n)], capture_output=True, text=True); print(r.stdout.strip()[-200:])

    def sapu(j):
        """Jalankan pelanjut pekerjaan setengah jalan. Penjadwal dimatikan di jalur uji; di server asli ini berjalan sendiri."""
        e = {**os.environ, "DB_NAME": j.nama, "TZ": "Asia/Jakarta", "KN_DISABLE_SCHEDULER": "1"}
        for b in Path(os.environ["KN_ENV"]).read_text().splitlines():
            if "=" in b and not b.startswith("#") and b.split("=", 1)[0] not in ("DB_NAME",): k, v = b.split("=", 1); e.setdefault(k.strip(), v.strip().strip("\"'"))
        r = subprocess.run([str(Path(os.environ["KN_VENV"]) / "bin/python"), "-c", "import asyncio; from services import niat; print(str(asyncio.run(niat.sapu()))[:600])"], cwd=AKAR / "backend", env=e, capture_output=True, text=True, timeout=200)
        return (r.stdout.strip() or r.stderr.strip()[-400:])


def serentak(*f):
    """Jalankan beberapa tindakan pada saat yang sama; hasilnya urut seperti masukannya."""
    h, b = [None] * len(f), threading.Barrier(len(f))
    def g(i):
        b.wait()
        try: h[i] = f[i]()
        except Exception as e: h[i] = (0, repr(e))
    t = [threading.Thread(target=g, args=(i,)) for i in range(len(f))]; [x.start() for x in t]; [x.join() for x in t]; return h


def samakan(x):
    if isinstance(x, dict): return {k: samakan(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)): return [samakan(v) for v in x]
    if isinstance(x, float): return round(x, 4)
    if isinstance(x, str):
        if WAKTU.match(x): return "<waktu>"
        x = NOMOR.sub(lambda m: f"{m[1] or ''}{m[2]}-#", x); return re.sub(r"\b[a-z]{2,12}_[0-9a-f]{10,}\b", "<id>", x)
    return x if isinstance(x, (int, bool, type(None))) else str(x)[:40] if not hasattr(x, "isoformat") else "<waktu>"


def ringkas(jejak):
    """Koleksi → berapa ditambah/diubah/dihapus dan kolom apa yang tersentuh."""
    return {k: {"tambah": sum(u["op"] == "tambah" for u in v), "ubah": sum(u["op"] == "ubah" for u in v), "hapus": sum(u["op"] == "hapus" for u in v),
                "kolom": sorted({q for u in v if u["op"] == "ubah" for q in u["isi"]})} for k, v in jejak.items()}


CATATAN = {"audit_logs", "number_sequences", "doc_events", "users", "customer_balances", "inventory_balances", "idempotency", "fact_sales_lines"}   # ikut berubah di hampir semua pekerjaan
def banding(a, b, nama=("A", "B"), inti=False):
    """Beda hasil dua pintu, per koleksi dan kolom. Kosong = keadaan akhirnya sama. `inti=True` melewati catatan pendamping (jejak, nomor urut, saldo turunan)."""
    if inti: a, b = ({k: v for k, v in x.items() if k not in CATATAN} for x in (a, b))
    b_ = defaultdict(list); f = lambda v: json.dumps(v, ensure_ascii=False, sort_keys=True, default=str)
    for k in sorted(set(a) | set(b)):
        x, y = a.get(k, []), b.get(k, [])
        if sorted(map(f, x)) == sorted(map(f, y)): continue
        if len(x) != len(y): b_[k].append(f"jumlah catatan {nama[0]}={len(x)} {nama[1]}={len(y)}")
        for op in ("tambah", "ubah"):
            p, q = [u["isi"] for u in x if u["op"] == op], [u["isi"] for u in y if u["op"] == op]
            for kol in sorted({c for u in p + q for c in u}):
                m, n = sorted({f(u.get(kol)) for u in p}), sorted({f(u.get(kol)) for u in q})
                if m != n: b_[k].append(f"{op}.{kol}: {nama[0]}={'; '.join(m)[:220] or '-'} | {nama[1]}={'; '.join(n)[:220] or '-'}")
    return json.dumps(b_, ensure_ascii=False, indent=1)
