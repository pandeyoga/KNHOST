"""Saldo awal persediaan dan penerimaan barang (G7-T3 butir 3): nilainya tidak pernah masuk buku dua kali.
    saldo_awal_stok.py balap [putaran]     menyelesaikan penerimaan dan mencatat saldo awal lewat dua proses server bersamaan;
                                           saat mulainya digeser sedikit demi sedikit supaya jatuh di semua celah
    saldo_awal_stok.py mati [k,k,…]        server mati sebelum tulisan ke-k penerimaan, lalu saldo awal dicatat
Harapan: saldo awal ditolak (selisih buku dan stok tidak berubah) atau tercatat dan buku = stok."""
import sys
import threading
import time
import uuid

from alur import buat_po, call, pindai_terima, wajib
from mati import Server, bunuh, kini, mdb, mundurkan, neraca, nyalakan_lagi, pendek, tok

PT, KUNCI = "ent_ksc", "inventory.trueup_hanya_saldo_awal"
_dua = []


def beda():
    """Nilai stok dikurangi buku besar persediaan PT uji."""
    r = wajib(call("GET", "/gl/inventory-reconciliation", ent=PT), "rekon")
    return next(x["difference"] for x in r["rows"] if x["entity_id"] == PT)


def siap():
    """Satu tugas terima yang tinggal diselesaikan, dan selisih lama Rp1.000 yang memang harus masuk saldo awal."""
    i = "je_uji_" + uuid.uuid4().hex[:10]
    mdb.journal_entries.insert_one({
        "id": i, "number": i, "entity_id": PT, "date": kini(), "status": "posted", "source_type": "uji", "source_id": i, "description": "selisih uji",
        "total_debit": 1000.0, "total_credit": 1000.0, "created_at": kini(),
        "lines": [{"account_code": "3-2900", "debit": 1000.0, "credit": 0.0}, {"account_code": "1-1300", "debit": 0.0, "credit": 1000.0}]})
    return {"t": pindai_terima(buat_po(), 100), "beda": beda()}


def terima(c):
    return "POST", f"/inbound/tasks/{c['t']}/complete", {"dye_lot": "UM", "grade": "A"}, {}


CATAT = ("POST", "/gl/inventory-opening-balance", None, {"ent": PT, "params": {"reason": "uji saldo awal"}})


def balap(putaran):
    tok("admin")
    _dua.extend([Server(), Server()])
    c = siap()
    m, p, b, kw = terima(c)
    t0 = time.time()
    wajib(_dua[0](m, p, b, **kw), "terima")
    lama, buruk, macam = time.time() - t0, 0, {}
    wajib(_dua[1](*CATAT[:3], **CATAT[3]), "saldo awal")
    for i in range(putaran):
        c, out, pagar = siap(), [None, None], threading.Barrier(2)

        def satu(n, minta, tunda):
            m, p, b, kw = minta
            pagar.wait()
            time.sleep(tunda)
            out[n] = _dua[n](m, p, b, **kw)
        ts = [threading.Thread(target=satu, args=a) for a in ((0, terima(c), 0), (1, CATAT, lama * 1.1 * i / putaran))]
        [t.start() for t in ts]
        [t.join() for t in ts]
        kode = (out[0][0], out[1][0])
        if kode[0] == 409 and "sedang dicatat" in str(out[0][1]):   # saldo awalnya lebih lama daripada kesabaran penerimaan
            m, p, b, kw = terima(c)
            out[0] = _dua[0](m, p, b, **kw)
        sesudah = beda()
        ok = out[0][0] == 200 and abs(sesudah - (0 if kode[1] == 200 else c["beda"])) < 0.011
        macam[str(kode)] = macam.get(str(kode), 0) + 1
        buruk += not ok
        if not ok:
            print("BURUK", i, kode, c["beda"], "→", sesudah, pendek(out, 300), flush=True)
    neraca(PT)
    print(f"== balap: {putaran} putaran, (terima, saldo awal) {macam}: {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


def mati(ks):
    m, p, b, kw = terima(siap())
    _, r, log = bunuh(0, m, p, b, **kw)
    wajib(r, "dasar")
    wajib(call(*CATAT[:3], **CATAT[3]), "saldo awal")
    buruk = 0
    print(f"== penerimaan: {len(log)} tulisan", flush=True)
    for k in ks or range(1, len(log) + 1):
        c, t0 = siap(), kini()
        m, p, b, kw = terima(c)
        kena, r, lg = bunuh(k, m, p, b, **kw)
        awal = beda()
        j = call(*CATAT[:3], **CATAT[3])                       # orang mencatat saldo awal selagi penerimaannya terhenti
        tengah = beda()
        mundurkan(t0, {x.split(".")[0] for x in lg})
        s = nyalakan_lagi()
        ulang = call(*CATAT[:3], **CATAT[3])
        akhir = beda()
        ok = kena and ulang[0] == 200 and abs(akhir) < 0.011 and (abs(tengah) < 0.011 if j[0] == 200 else tengah == awal)
        buruk += not ok
        print(f"{'OK ' if ok else 'BURUK'} k={k:2} {log[k - 1]:48} saldo awal {j[0]} → dilanjutkan → {ulang[0]}, selisih {akhir}", flush=True)
        if not ok:
            print("    ", awal, tengah, pendek(j[1], 300), pendek(ulang[1], 300), pendek(s, 300), flush=True)
    neraca(PT)
    print(f"== mati: {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


if __name__ == "__main__":
    lama_ = list(mdb.config_values.find({"key": KUNCI}))
    wajib(call("PUT", "/config/values", {"items": [
        {"key": KUNCI, "value": False, "scope_type": "entity", "scope_id": PT, "reason": "uji titik mati"}]}), "atur")
    try:
        gagal = balap(int((sys.argv[2:] or [24])[0])) if sys.argv[1] == "balap" else mati([int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None)
    finally:
        mdb.config_values.delete_many({"key": KUNCI})
        if lama_:
            mdb.config_values.insert_many(lama_)
    sys.exit(bool(gagal))
