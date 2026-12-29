"""Titik mati tagihan ongkir ke pelanggan (G4-A): server mati di tengah menagih atau di tengah membatalkan tagihannya. Faktur pajak
barangnya sudah terbit dan ongkirnya ber-PPN, jadi tagihannya baru utuh bila draf faktur ongkirnya juga ada.

`pesanan`: truknya gagal, surat jalannya dibatalkan, ongkirnya sudah ditagih, pelanggan sudah membayar uang muka, lalu pesanannya
dibatalkan: tagihan ongkirnya ikut dibalik dan uang mukanya seluruhnya menjadi titipan.
`dua`: pembatalan pesanan itu bersamaan dengan pembatalan kedua, pembatalan tagihan, penagihan, dan uang masuk.

    ongkir_tagih.py [tagih|batal|pesanan|dua] [titik: 5 = dari 5 sampai habis, atau 3,8,12]

Sakelar penagihan dan PPN ongkir KSC dinyalakan selama uji lalu dimatikan lagi (bawaannya mati). Pengaturan berlaku untuk seluruh DB
uji: jangan dijalankan bersamaan dengan uji lain di DB yang sama. PELANGGAN=<id> mengganti pelanggannya;
TRUK=gagal membuat `tagih` dan `batal` memakai truk yang gagal dengan surat jalan yang sudah dibatalkan.
"""
import collections
import os
import sys

from alur import *  # noqa: F403
from mati import WAKTU, tiap_titik

WAKTU.append("cancel_request.deciding.at")      # tanda permintaan batal yang sedang diputus, lepas sendiri sesudah beberapa menit

APA = sys.argv[1] if sys.argv[1:] and sys.argv[1] in ("tagih", "batal", "pesanan", "dua") else "tagih"
TITIK = [int(x) for x in sys.argv[2].split(",")] if "," in "".join(sys.argv[2:]) else range(int(sys.argv[2]) if sys.argv[2:] else 1, 1000)
GAGAL = APA in ("pesanan", "dua") or os.environ.get("TRUK") == "gagal"
LOG, FIN = {"u": "wh.admin"}, {"u": "finance"}
DP = 100000
PEL = {"cust": os.environ["PELANGGAN"]} if os.environ.get("PELANGGAN") else {}      # titipan diukur per pelanggan: tiap proses pelanggannya sendiri
SAKELAR = ("sales.ongkir_tagih_aktif", "sales.ongkir_ppn_aktif")


def atur(nilai):
    wajib(call("PUT", "/config/values", {"items": [{"key": k, "value": nilai, "scope_type": "entity", "scope_id": "ent_ksc", "reason": "uji titik mati"}
                                                   for k in SAKELAR]}), "sakelar")


def pesanan_berangkat():
    """Satu pesanan terkirim lewat ekspedisi, ongkirnya ditanggung pelanggan. → (pesanan, perjalanan)."""
    isi = badan_so(roll_bebas(1), **PEL)
    isi["rencana_kirim"] = [{"cara": "kirim", "address_id": isi["shipping_address_id"], "tanggal": hari(2), "ongkir": {"ditanggung": "pelanggan"},
                             "baris": [{"line_id": x["product_id"], "qty": x["quantity"]} for x in isi["items"]]}]
    so = wajib(post("/sales-orders", isi), "SO")["id"]
    konfirmasi(so)
    if APA in ("pesanan", "dua"):
        wajib(post("/ar-receipts", {"customer_id": isi["customer_id"], "entity_id": "ent_ksc", "amount": DP, "method": "transfer", "account_id": BANK["ent_ksc"],
                                    "reference_no": f"DP-{so[-8:]}", "allocations": [{"order_id": so, "amount": DP}]}), "uang muka")
    ambil(so)
    lewati_cek_muat(so)
    eks = mdb.ekspedisi.find_one({"aktif": {"$ne": False}}) or wajib(post("/logistics/ekspedisi", {"nama": "Ekspedisi Uji Mati"}, **LOG), "ekspedisi")
    r = wajib(get(f"/sales-orders/{so}/rencana-kirim"), "rencana")["rencana"][0]
    p = wajib(post("/logistics/perjalanan", {"mode": "expedition", "ekspedisi_id": eks["id"], "tracking_no": "RESI-T", "tanggal": hari(2), "alasan": "lewat ekspedisi",
                                             "muatan": [{"order_id": so, "rencana_id": r["id"], "versi": r["versi"]}]}, **LOG), "perjalanan")["id"]
    wajib(post(f"/logistics/perjalanan/{p}/surat-jalan", isi_truk(p), **LOG), "surat jalan")
    return so, p


def tagih(c, **kw):
    return post(f"/logistics/ongkir/{c['biaya']}/tagih", {"baris_id": c["baris"]}, **(kw or FIN))


def siap(ditagih=APA != "tagih"):
    so, p = pesanan_berangkat()
    if GAGAL:      # barangnya kembali ke gudang
        mdb.perjalanan_kirim.update_one({"id": p}, {"$set": {"photos": [{"id": "ft_" + p, "kind": "load", "filename": "muat.png", "at": hari(0), "by": "uji", "path": "uji/muat.png"}]}})
        wajib(post(f"/logistics/perjalanan/{p}/berangkat", {}, **LOG), "berangkat")
        wajib(post(f"/logistics/deliveries/{mdb.logistics_deliveries.find_one({'perjalanan_id': p})['id']}/transition", {"to": "failed", "reason": "Toko tutup"}, **LOG), "gagal")
        wajib(post(f"/logistics/surat-jalan/{mdb.shipments.find_one({'order_id': so})['id']}/batal", {"alasan": "Barang kembali ke gudang"}, **LOG), "batal surat jalan")
    else:
        wajib(post(f"/sales-orders/{so}/tax-invoice", {}, **FIN), "faktur")
    b = wajib(post("/logistics/ongkir", {"jenis": "perjalanan", "sumber_id": p, "amount": 75000.55, "tanggal": hari(0)}, **LOG), "ongkir")[0]
    pel = mdb.sales_orders.find_one({"id": so})["customer_id"]
    c = {"so": so, "biaya": b["id"], "baris": b["rincian"][0]["id"], "pel": pel, "titipan": titipan(pel)}
    if ditagih:
        wajib(tagih(c), "tagih")
    return c


def titipan(pel):
    return round(float(mdb.customers.find_one({"id": pel}).get("deposit_balance") or 0), 2)


def lihat_pesanan(c):
    """Sesudah pesanan batal semuanya nol, kecuali ongkirnya (tetap biaya kita) dan uang muka yang menjadi titipan."""
    so = mdb.sales_orders.find_one({"id": c["so"]})
    ids = [c["so"], *(s["id"] for s in mdb.shipments.find({"order_id": c["so"]})), *(n["id"] for n in mdb.credit_notes.find({"order_id": c["so"]}))]
    saldo = collections.Counter()
    for j in mdb.journal_entries.find({"$or": [{"source_id": {"$in": ids}}, {"ref.order_id": c["so"]}], "status": {"$ne": "void"}}):
        for x in j["lines"]:
            saldo[x["account_code"]] += round((x.get("debit") or 0) - (x.get("credit") or 0), 2)
    jadwal = list(mdb.payment_plans.find({"$or": [{"doc_id": c["so"]}, {"order_id": c["so"]}], "status": {"$nin": ["void", "cancelled"]}}))
    return {"so": (so["status"], "saga_lock" in so), "buku": {k: round(v, 2) for k, v in saldo.items() if abs(v) > 0.009 and k[:4] in ("1-12", "2-12", "2-14", "4-90")},
            "nota": sorted(n["status"] for n in mdb.credit_notes.find({"order_id": c["so"]})), "baris_tagihan": len(so.get("extra_billing_lines") or []),
            "faktur": sorted((f["trigger"], f["status"]) for f in mdb.tax_invoices.find({"order_id": c["so"]}) if f["status"] not in ("batal", "diganti")),
            "sisa_jadwal": round(sum(x.get("outstanding") or 0 for p in jadwal for x in p.get("lines") or []), 2), "titipan": round(titipan(c["pel"]) - c["titipan"], 2),
            "ongkir": [(b["status"], b["amount"], bool(b["rincian"][0].get("nota"))) for b in mdb.biaya_kirim.find({"rincian.order_id": c["so"]})],
            "roll": mdb.inventory_rolls.count_documents({"reserved_ref.id": c["so"]}), "terhenti": mdb.niat_transaksi.count_documents(
                {"isi.order_id": c["so"], "gl_status": {"$in": ["pending", "failed"]}})}


def lihat(c):
    if APA in ("pesanan", "dua"):
        return lihat_pesanan(c)
    sj = [s["id"] for s in mdb.shipments.find({"order_id": c["so"]})]
    nota = list(mdb.credit_notes.find({"order_id": c["so"]}))
    je = list(mdb.journal_entries.find({"source_id": {"$in": sj + [n["id"] for n in nota]}, "status": {"$ne": "void"}}))
    saldo = collections.Counter()
    for j in je:
        for x in j["lines"]:
            saldo[x["account_code"]] += round((x.get("debit") or 0) - (x.get("credit") or 0), 2)
    faktur = [f for f in mdb.tax_invoices.find({"order_id": c["so"]}) if f["status"] not in ("batal", "diganti")]
    jadwal = mdb.payment_plans.find_one({"$or": [{"doc_id": c["so"]}, {"order_id": c["so"]}], "status": {"$nin": ["void", "cancelled"]}}) or {}
    piutang = round(sum(v for k, v in saldo.items() if k.startswith("1-12")), 2)
    return {"nota": sorted(n["status"] for n in nota), "tanda": bool(mdb.biaya_kirim.find_one({"id": c["biaya"]})["rincian"][0].get("nota")),
            "baris_tagihan": len(mdb.sales_orders.find_one({"id": c["so"]}).get("extra_billing_lines") or []), "jurnal": sorted(j["source_type"] for j in je),
            "seimbang": abs(sum(saldo.values())) < 0.01, "piutang=jadwal": abs(piutang - sum(x.get("amount") or 0 for x in jadwal.get("lines") or [])) < 0.02,
            "faktur": sorted((f["trigger"], f["status"]) for f in faktur),
            "ppn=faktur": abs(sum(v for k, v in saldo.items() if k.startswith("2-12")) + sum(f.get("ppn_amount") or 0 for f in faktur)) < 0.02,
            "terhenti": mdb.niat_transaksi.count_documents({"doc_id": c["biaya"], "gl_status": {"$in": ["pending", "failed"]}})}


def pintu(c):
    if APA == "pesanan":
        return "POST", f"/sales-orders/{c['so']}/cancel", {"reason": "Pelanggan batal beli"}, {}
    isi = {"baris_id": c["baris"], **({"alasan": "Salah tagih pelanggan"} if APA == "batal" else {})}
    return "POST", f"/logistics/ongkir/{c['biaya']}/tagih" + ("/batal" if APA == "batal" else ""), isi, FIN


def dua_orang(ulang=4):
    """Batal pesanan bersamaan dengan pekerjaan lain pada pesanan yang sama: salah satu menang, uangnya tetap lurus."""
    from concurrent.futures import ThreadPoolExecutor
    beres, buruk = None, 0
    batal = ("POST", "/sales-orders/{so}/cancel", {"reason": "Pelanggan batal beli"}, {})
    lawan = {"batal kedua": (True, ("POST", "/sales-orders/{so}/cancel", {"reason": "Pelanggan batal beli"}, {"u": "manager"})),
             "batal tagihan": (True, ("POST", "/logistics/ongkir/{biaya}/tagih/batal", {"alasan": "Salah tagih pelanggan"}, FIN)),
             "menagih": (False, ("POST", "/logistics/ongkir/{biaya}/tagih", {}, FIN)),
             "uang masuk": (True, ("POST", "/ar-receipts", {"entity_id": "ent_ksc", "amount": 1000, "method": "transfer", "account_id": BANK["ent_ksc"]}, FIN))}
    for nama, (ditagih, (m, p, b, kw)) in lawan.items():
        for ke in range(ulang):
            c = siap(ditagih)
            if "ongkir" in p:
                b = {**b, "baris_id": c["baris"]}
            elif "receipts" in p:
                b = {**b, "customer_id": c["pel"], "reference_no": f"B-{c['so'][-8:]}", "allocations": [{"order_id": c["so"], "amount": 1000}]}
            with ThreadPoolExecutor(2) as ex:
                kerja = [(batal[0], batal[1].format(**c), batal[2], batal[3]), (m, p.format(**c), b, kw)]
                a = [ex.submit(call, x[0], x[1], x[2], **x[3]) for x in (kerja if ke % 2 else kerja[::-1])]
                kode = [f.result()[0] for f in a]
            z = lihat(c)
            nota = [n for n in z["nota"]]
            if z["so"][0] == "cancelled":
                z.pop("nota")
                beres = beres or {**z, "titipan": 0}
                masuk = 1000 if nama == "uang masuk" and kode.count(200) == 2 else 0
                ok = {**z, "titipan": 0} == beres and z["titipan"] == DP + masuk and not z["buku"] and set(nota) <= {"void"}
            else:      # uangnya masuk lebih dulu: pesanannya tetap hidup dan utuh
                ok = nama == "uang masuk" and nota == ["posted"] and z["terhenti"] == 0 and not z["so"][1]
            buruk += not ok
            print("OK " if ok else "BURUK", nama, ke, kode, z if not ok else z["so"][0], flush=True)
    return buruk


atur(True)
try:
    buruk = dua_orang() if APA == "dua" else tiap_titik(f"ongkir_{APA}", siap, pintu, lihat, ks=TITIK)
finally:
    atur(False)
sys.exit(bool(buruk))
