"""Jalur uji untuk audit pintu ganda: satu server + satu basis data sendiri, bisa dipulihkan, dan perubahannya bisa dibandingkan.

    from jalur import Jalur, banding
    j = Jalur(3)                              # jalur 3 = port 8230, basis data uji_pg3 (lihat `jalur.sh nyala 3`)
    s = j.masuk("sales", "ent_ksc")           # akun contoh tanpa @domain; s(metode, "/alamat", isi) -> (kode, jawaban)
    j.pulih(); s = j.masuk(...); ...pintu A...; a = j.jejak()
    j.pulih(); s = j.masuk(...); ...pintu B...; b = j.jejak()
    print(banding(a, b))                      # koleksi dan kolom yang hasilnya berbeda
    j.titik("sudah-dipesan"); ...; j.pulih("sudah-dipesan")   # titik awal sendiri

`jejak()` = semua dokumen yang ditambah, diubah, atau dihapus sejak pulih terakhir, dengan id, nomor, dan waktu disamakan supaya dua
pintu bisa dibandingkan. Basis data dasar (`pg_dasar`) tidak pernah ditulis.
"""
from __future__ import annotations
import http.cookiejar, json, os, re, subprocess, time, urllib.error, urllib.request
from collections import defaultdict
from pathlib import Path
from pymongo import MongoClient

AKAR = Path(__file__).resolve().parents[4]
M = MongoClient("mongodb://127.0.0.1:27017", tz_aware=True)
SANDI = re.search(r"admin@kainnusantara\.id` / `([^`]+)`", (AKAR / "AGENTS.md").read_text())[1]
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


class Jalur:
    def __init__(j, n: int):
        j.n, j.port, j.nama = n, 8200 + 10 * n, f"uji_pg{n}"; j.db = M[j.nama]; j.dasar = "pg_dasar"

    def masuk(j, akun, pt=None): return Sesi(j.port, akun, pt)

    def _sama(j, a, b):
        return j._hash(a), j._hash(b)

    def _hash(j, nama):
        """Sidik isi tiap koleksi. Data dasar tidak pernah berubah, jadi sidiknya disimpan supaya basis data tidak menghitung ulang."""
        if nama != "pg_dasar": return M[nama].command("dbHash")["collections"]
        f = Path(os.environ.get("KN_JALUR", "/tmp")) / "sidik_pg_dasar.json"
        if not f.exists(): f.write_text(json.dumps(M[nama].command("dbHash")["collections"]))
        return json.loads(f.read_text())

    def pulih(j, titik: str = ""):
        """Kembalikan isi basis data ke titik awal (hanya koleksi yang berubah yang ditulis ulang)."""
        asal = f"{j.nama}__{titik}" if titik else "pg_dasar"; ha, hb = j._sama(asal, j.nama)
        for k in ha:
            if ha[k] != hb.get(k): M[asal][k].aggregate([{"$match": {}}, {"$out": {"db": j.nama, "coll": k}}])
        for k in hb:
            if k not in ha: j.db[k].delete_many({})
        j.dasar = asal; return j

    def titik(j, nama: str):
        """Simpan keadaan sekarang sebagai titik awal bernama."""
        asal = f"{j.nama}__{nama}"; ha, hb = j._sama(j.nama, asal)
        for k in ha:
            if ha[k] != hb.get(k): j.db[k].aggregate([{"$match": {}}, {"$out": {"db": asal, "coll": k}}])
        for k in hb:
            if k not in ha: M[asal][k].drop()
        j.dasar = asal; return j

    def jejak(j, mentah=False, bising=False):
        ha, hb = j._sama(j.dasar, j.nama); h = {}
        for k in sorted(set(ha) | set(hb)):
            if ha.get(k) == hb.get(k) or (k in BISING and not bising): continue
            A = {str(d["_id"]): d for d in M[j.dasar][k].find()}; B = {str(d["_id"]): d for d in j.db[k].find()}; u = []
            for i in B:
                if i not in A: u.append({"op": "tambah", "isi": {q: v for q, v in B[i].items() if q != "_id"}})
                elif A[i] != B[i]: u.append({"op": "ubah", "id": B[i].get("number") or B[i].get("id") or i, "isi": {q: [A[i].get(q), B[i].get(q)] for q in sorted(set(A[i]) | set(B[i])) if A[i].get(q) != B[i].get(q)}})
            u += [{"op": "hapus", "id": A[i].get("number") or A[i].get("id") or i, "isi": {}} for i in A if i not in B]
            if u: h[k] = u if mentah else [samakan(x) for x in u]
        return h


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


def banding(a, b, nama=("A", "B")):
    """Beda hasil dua pintu, per koleksi dan kolom. Kosong = keadaan akhirnya sama."""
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
