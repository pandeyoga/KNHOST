"""Titik mati & balapan rekening kas/bank dan akun sementara (G7-T3 bagian A butir 1–2).
    bank_awal.py buat|ubah|balik|pindah [k,k,…]     server mati sebelum tiap tulisan
    bank_awal.py balap_ubah|balap_balik|balap_pindah [putaran]     dua proses server menekan bersamaan"""
import sys
import threading
import uuid

from alur import post, wajib
from mati import Server, bunuh, kini, mdb, mundurkan, neraca, nyalakan_lagi, pendek, sehat, tiap_titik, tok

PT, AWAL = "ent_ksc", 100_000
_dua = []


def jurnal_awal(rid):
    return list(mdb.journal_entries.find({"source_type": {"$in": ["bank_opening_balance", "bank_opening_adjustment"]},
                                          "source_id": {"$regex": "^" + rid}}).sort("created_at", 1))


def buku(rid):
    """Saldo awal rekening menurut baris 3-2900 semua jurnalnya, termasuk pembaliknya."""
    js = jurnal_awal(rid)
    js += list(mdb.journal_entries.find({"ref.reverses_entry_id": {"$in": [j["id"] for j in js]}}))
    return round(sum((ln.get("credit") or 0) - (ln.get("debit") or 0) for j in js if j.get("status") != "void"
                     for ln in j["lines"] if ln["account_code"] == "3-2900"), 2), len(js)


def rekening(awal=AWAL):
    no = uuid.uuid4().hex[:10]
    r = wajib(post("/bank-accounts", {"name": "Uji " + no, "account_type": "bank", "bank_name": "BCA", "account_number": no,
                                      "entity_id": PT, "opening_balance": awal}, ent=PT), "rekening")
    return {"id": r["id"], "no": no}


def lihat(c):
    a = mdb.bank_accounts.find_one({"id": c["id"]})
    nilai, n = buku(c["id"])
    return {"isi": a["opening_balance"], "buku": nilai, "jurnal": n, "kunci": "saga_lock" in a, "je_awal": bool(a.get("opening_je_id")),
            "riwayat": mdb.bank_account_changes.count_documents({"account_id": c["id"], "changes.field": "opening_balance"}),
            "tertahan": sum(j.get("reversed_by_entry_id") == "pending" for j in jurnal_awal(c["id"]))}


def tampil(c):
    """Saldo awal di layar penyimpannya (P1-C: isian uang dikirim bersama nilai yang dilihat)."""
    return {"opening_balance": mdb.bank_accounts.find_one({"id": c["id"]})["opening_balance"]}


def siap_balik():
    from services.book_date import tanggal_buku
    c = rekening()
    wajib(sehat()("PATCH", f"/bank-accounts/{c['id']}", {"opening_balance": 150_000, "dilihat": tampil(c)}, ent=PT), "ubah")
    return {**c, "je": jurnal_awal(c["id"])[-1]["id"], "hari": tanggal_buku()}


def isi_ubah(nilai):
    return lambda c: ("PATCH", f"/bank-accounts/{c['id']}", {"opening_balance": nilai, "dilihat": tampil(c)}, {"ent": PT})


def isi_balik(c):
    return "POST", f"/gl/journal/{c['je']}/reverse", {"date": c["hari"], "reason": "uji titik mati"}, {"ent": PT}


def sisa():
    n = 0
    for j in mdb.journal_entries.find({"entity_id": PT, "status": {"$ne": "void"}, "lines.account_code": "1-9999"}, {"lines": 1}):
        n += sum(round(100 * (ln.get("debit") or 0)) - round(100 * (ln.get("credit") or 0)) for ln in j["lines"] if ln["account_code"] == "1-9999")
    return n / 100


def isi_sementara(target):
    """Isi akun sementara PT uji tepat `target` (debit), lewat jurnal fixture seimbang."""
    kurang = round(target - sisa(), 2)
    if not kurang:
        return
    d, k = (kurang, 0.0) if kurang > 0 else (0.0, -kurang)
    i = "je_uji_" + uuid.uuid4().hex[:10]
    mdb.journal_entries.insert_one({
        "id": i, "number": i, "entity_id": PT, "date": kini(), "status": "posted", "source_type": "uji", "source_id": i, "description": "isi uji",
        "total_debit": abs(kurang), "total_credit": abs(kurang), "created_at": kini(),
        "lines": [{"account_code": "1-9999", "debit": d, "credit": k}, {"account_code": "3-2900", "debit": k, "credit": d}]})


def pindah(n):
    return "POST", "/gl/suspense/reclass", {"amount": n, "side": "debit", "target_account": "5-9000", "note": "uji pindah", "entity_id": PT}, {"ent": PT}


def lihat_pindah(c):
    return {"sisa": sisa(), "jurnal": mdb.journal_entries.count_documents({"entity_id": PT, "source_type": "suspense_reclass"}) - c["n0"]}


def siap_pindah():
    isi_sementara(50_000)
    return {"n0": mdb.journal_entries.count_documents({"entity_id": PT, "source_type": "suspense_reclass"})}


def bersamaan(*permintaan):
    """Tiap permintaan lewat proses servernya sendiri, dilepas serentak. → daftar jawaban."""
    tok("admin")
    while len(_dua) < len(permintaan):
        _dua.append(Server())
    pagar, out = threading.Barrier(len(permintaan)), [None] * len(permintaan)

    def satu(i):
        m, p, b, kw = permintaan[i]
        pagar.wait()
        out[i] = _dua[i](m, p, b, **kw)
    ts = [threading.Thread(target=satu, args=(i,)) for i in range(len(permintaan))]
    [t.start() for t in ts]
    [t.join() for t in ts]
    return out


def balap(nama, putaran, satu_putaran):
    buruk, macam = 0, {}
    for i in range(putaran):
        kode, ok, ket = satu_putaran(i)
        macam[str(kode)] = macam.get(str(kode), 0) + 1
        buruk += not ok
        if not ok:
            print("BURUK", i, kode, ket, flush=True)
    neraca(PT)
    print(f"== balap {nama}: {putaran} putaran, jawaban {macam}: {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


def _ubah(i):
    c = rekening()
    a, b = 110_000 + i, 120_000 + i
    r = bersamaan(isi_ubah(a)(c), isi_ubah(a if i % 2 else b)(c))
    s = lihat(c)
    kode = sorted(x[0] for x in r)
    return kode, s["isi"] == s["buku"] and s["isi"] in (a, b) and not s["kunci"] and 200 in kode, (s, pendek(r, 300))


def _balik(i):
    c = siap_balik()
    r = bersamaan(isi_balik(c), isi_balik(c) if i % 2 else isi_ubah(170_000)(c))
    s = lihat(c)
    kode = [x[0] for x in r]
    return kode, s["isi"] == s["buku"] and not s["kunci"] and not s["tertahan"] and 200 in kode and (not i % 2 or kode.count(200) == 1), (s, pendek(r, 300))


def _pindah(i):
    c = siap_pindah()
    n = 50_000 if i % 2 else 30_000
    r = bersamaan(pindah(n), pindah(n))
    s = lihat_pindah(c)
    kode = sorted(x[0] for x in r)
    return kode, s == {"sisa": 50_000 - n, "jurnal": 1} and kode.count(200) == 1, (s, pendek(r, 300))


def titik_sekali(nama, siap, aksi, lihat_, ks):
    """Seperti `tiap_titik`, tanpa mengirim ulang: yang diuji keadaan sesudah dilanjutkan (utuh atau belum terjadi)."""
    c = siap()
    kosong = lihat_(c)
    m, p, b, kw = aksi(c)
    _, r, log = bunuh(0, m, p, b, **kw)
    if r[0] != 200:
        raise SystemExit(f"{nama}: dasar gagal {r[0]} {pendek(r[1], 400)}")
    utuh, buruk = lihat_(c), 0
    print(f"== {nama}: {len(log)} tulisan, utuh = {pendek(utuh, 300)}", flush=True)
    for k in ks or range(1, len(log) + 1):
        t0, c = kini(), siap()
        m, p, b, kw = aksi(c)
        mati, r, lg = bunuh(k, m, p, b, **kw)
        a = lihat_(c)
        mundurkan(t0, {x.split(".")[0] for x in lg})
        s = nyalakan_lagi()
        t = lihat_(c)
        ok = (mati or r[0] == 200) and t in (utuh, kosong)
        buruk += not ok
        print(f"{'OK ' if ok else 'BURUK'} k={k:2} {log[k - 1]:48} mati={'utuh' if a == utuh else 'belum' if a == kosong else 'separuh'} → "
              f"lanjut={'utuh' if t == utuh else 'belum terjadi' if t == kosong else 'SEPARUH'}", flush=True)
        if not ok:
            print("    ", pendek(t, 500), pendek(s, 400), flush=True)
    neraca(PT)
    print(f"== {nama}: {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


def siap_buat():
    return {"no": uuid.uuid4().hex[:10]}


def isi_buat(c):
    return "POST", "/bank-accounts", {"name": "Uji " + c["no"], "account_type": "bank", "bank_name": "BCA", "account_number": c["no"],
                                      "entity_id": PT, "opening_balance": AWAL}, {"ent": PT}


def lihat_buat(c):
    a = mdb.bank_accounts.find_one({"account_number": c["no"]})
    return {**lihat({"id": a["id"]}), "riwayat": 0} if a else {}


if __name__ == "__main__":
    apa, sisanya = sys.argv[1], sys.argv[2] if sys.argv[2:] else ""
    if apa.startswith("balap"):
        n = int(sisanya or 24)
        b = balap(apa[6:], n, {"balap_ubah": _ubah, "balap_balik": _balik, "balap_pindah": _pindah}[apa])
    else:
        ks = [int(x) for x in sisanya.split(",")] if sisanya else None
        b = {"ubah": lambda: tiap_titik("ubah saldo awal", rekening, isi_ubah(130_000), lihat, ks),
             "balik": lambda: titik_sekali("balik jurnal saldo awal", siap_balik, isi_balik, lihat, ks),
             "buat": lambda: titik_sekali("rekening baru", siap_buat, isi_buat, lihat_buat, ks),
             "pindah": lambda: titik_sekali("pindah akun sementara", siap_pindah, lambda c: pindah(50_000), lihat_pindah, ks)}[apa]()
        neraca(PT)
    sys.exit(bool(b))
