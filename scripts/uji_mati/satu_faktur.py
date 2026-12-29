"""PP-15 — satu faktur dicatat sekali, di MongoDB asli: dua orang di dua menu bersamaan, dan `kill -9` sebelum tiap tulisan.

    satu_faktur.py balap lintas|ongkir|kembar [putaran]
    satu_faktur.py mati ongkir|retur [k,k,…]

`lintas`: faktur yang sama sebagai biaya masuk dan tagihan biaya. `ongkir`: dua tagihan untuk catatan ongkir yang sama.
`kembar`: dua orang mencatat tagihan tanpa nomor yang nilainya sama: yang kedua ditanya, dan hanya satu yang tersimpan.
Tanda "sedang dibuat" yang menunjuk tagihan yang tidak jadi lahir gugur sendiri sesudah 2 menit; ongkirnya tetap terbaca belum dibayar.
`retur`: ongkir retur dari kas diubah 50.000 → 60.000; jurnal yang berlaku dan kasnya selalu sama."""
import sys
import threading
import time

from alur import call, get, hari, post, wajib
from mati import Server, mdb, pendek, tiap_titik
from potongan_bayar import KSC, saat, uid

NILAI = 185_000
ORANG = ("finance", "manager")


def atur(nyala=True):
    if nyala:
        wajib(call("PUT", "/config/values", {"items": [{"key": "tagihan_biaya.aktif", "value": True, "scope_type": "entity", "scope_id": KSC, "reason": "uji satu faktur"}]}), "atur")
    else:
        post("/config/values/clear", {"key": "tagihan_biaya.aktif", "scope_type": "entity", "scope_id": KSC, "reason": "uji satu faktur"})


def dunia():
    sup, okr, no = uid("sup"), uid("okr"), uid("INV")
    nama = "Ekspedisi uji satu faktur " + sup[-6:]
    mdb.suppliers.insert_one({"id": sup, "code": sup.upper(), "name": nama, "entity_id": "all", "vendor_kind": "non_produk", "status": "active", "created_at": saat()})
    mdb.biaya_kirim.insert_one({"id": okr, "entity_id": KSC, "sumber": {"jenis": "perjalanan", "id": okr, "number": okr}, "supplier_id": sup, "ekspedisi_id": "", "pengangkut": nama,
                                "tanggal": hari(0), "amount": NILAI, "rincian": [], "bukti": [], "dokumen": [], "status": "dicatat", "versi": 1, "jejak": [], "created_at": saat(), "updated_at": saat()})
    po = mdb.purchase_orders.find_one({"entity_id": KSC, "status": {"$in": ["completed", "partial"]}}, {"id": 1})["id"]
    return {"sup": sup, "nama": nama, "ongkir": okr, "no": no, "po": po}


def biaya(c, nomor=None, ongkir=True):
    return "/expense-bills", {"vendor_id": c["sup"], "bill_date": hari(0), "tax_mode": "non_ppn", "ppn_amount": 0, "supplier_invoice_no": nomor or c["no"],
                              "ongkir_ids": [c["ongkir"]] if ongkir else [], "lines": [{"description": "Ongkir", "expense_account_code": "6-4500", "amount": NILAI}]}


def polos(c):
    """Tagihan tanpa nomor faktur, dari vendor yang tidak punya catatan ongkir."""
    mdb.biaya_kirim.delete_one({"id": c["ongkir"]})
    p, b = biaya(c, ongkir=False)
    return p, {**b, "supplier_invoice_no": ""}


def masuk(c):
    return "/landed-costs", {"po_ids": [c["po"]], "provider_name": c["nama"], "supplier_invoice_no": c["no"], "basis": "value", "entity_id": KSC, "submit_now": False,
                             "cost_lines": [{"category": "freight", "description": "Ongkos angkut", "amount": NILAI}]}


def lihat(c):
    hidup = {"status": {"$nin": ["cancelled", "void"]}}
    tag = list(mdb.vendor_bills.find({"supplier_id": c["sup"], **hidup}))
    o = mdb.biaya_kirim.find_one({"id": c["ongkir"]}) or {"dokumen": []}
    return {"tagihan": len(tag), "biaya_masuk": mdb.landed_cost_vouchers.count_documents({"provider_name": c["nama"], **hidup}),
            "ongkir": [t["id"] for t in tag if any(x["id"] == t["id"] for x in o["dokumen"])] == [t["id"] for t in tag if t.get("ongkir_ids")]}


BALAP = {"lintas": lambda c: (biaya(c), masuk(c)), "ongkir": lambda c: (biaya(c, c["no"] + "-1"), biaya(c, c["no"] + "-2")),
         "kembar": lambda c: (polos(c), polos(c))}


def balap(nama, n):
    dua, buruk, hasil = [Server(), Server()], 0, {}
    for p in range(n):
        c = dunia()
        perintah, jawab = BALAP[nama](c), [None, None]

        def kirim(i, perintah=perintah, jawab=jawab, tunda=(p % 6) * 0.006):
            time.sleep(tunda if i == p % 2 else 0)
            jawab[i] = dua[i]("POST", *perintah[i], u=ORANG[i], ent=KSC, key=uid("k"))
        ts = [threading.Thread(target=kirim, args=(i,)) for i in (0, 1)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        z, kode = lihat(c), [j[0] for j in jawab]
        ok = sorted(kode) == [200, 409] and z["tagihan"] + z["biaya_masuk"] == 1 and z["ongkir"]
        buruk += not ok
        hasil[str(kode)] = hasil.get(str(kode), 0) + 1
        if not ok:
            print(f"BURUK {p + 1:2} {kode} {pendek(z, 300)} {pendek([j[1] for j in jawab], 500)}", flush=True)
    [s.tutup() for s in dua]
    print(f"== balap {nama}: {n} putaran, jawaban {hasil} {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


def isi_retur(nominal, rek):
    return {"costs": [{"type": "customer_return", "mode": "third_party", "bearer": "company", "amount": nominal, "charged_entity_id": KSC, "pay_account_id": rek}]}


def siap_retur():
    rid, rek = uid("sr"), mdb.bank_accounts.find_one({"entity_id": KSC, "cash_type": "kas_kecil", "is_active": True})["id"]
    mdb.sales_returns.insert_one({"id": rid, "number": rid, "entity_id": KSC, "status": "approved", "customer_name": "Toko uji", "items": [], "created_at": saat(), "updated_at": saat()})
    wajib(call("PUT", f"/sales-returns/{rid}/logistics", isi_retur(50_000, rek), u="finance"), "ongkir awal")
    return {"id": rid, "rek": rek}


def lihat_retur(c):
    je = list(mdb.journal_entries.find({"ref.return_id": c["id"], "status": {"$ne": "void"}}))
    dibalik = {(x.get("ref") or {}).get("reverses_entry_id") for x in je}
    laku = {x["id"]: sum(b["debit"] for b in x["lines"]) for x in je if x["source_type"] == "return_logistics" and x["id"] not in dibalik}
    kas = {k["ref_id"]: k["amount"] for k in mdb.cash_transactions.find({"ref_type": "return_logistics", "ref_id": {"$in": [x["id"] for x in je]}, "status": {"$ne": "void"}})}
    return {"jurnal": sorted(laku.values()), "kas": sorted(kas.values()), "berpasangan": laku == kas}


MATI = {"ongkir": (dunia, lambda c: ("POST", *biaya(c), {"key": "sf-" + c["sup"], "u": "finance"}), lihat),
        "retur": (siap_retur, lambda c: ("PUT", f"/sales-returns/{c['id']}/logistics", isi_retur(60_000, c["rek"]), {"key": "sf-" + c["id"], "u": "finance"}), lihat_retur)}

if __name__ == "__main__":
    get("/me")
    atur()
    try:
        if sys.argv[1] == "balap":
            buruk = sum(balap(x, int(sys.argv[3]) if sys.argv[3:] else 24) for x in sys.argv[2].split(","))
        else:
            buruk = sum(tiap_titik(x, *MATI[x], [int(k) for k in sys.argv[3].split(",")] if sys.argv[3:] else None) for x in sys.argv[2].split(","))
    finally:
        atur(False)
    sys.exit(bool(buruk))
