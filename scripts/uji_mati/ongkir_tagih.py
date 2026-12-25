"""Titik mati tagihan ongkir ke pelanggan (G4-A): server mati di tengah menagih atau di tengah membatalkan tagihannya. Faktur pajak
barangnya sudah terbit dan ongkirnya ber-PPN, jadi tagihannya baru utuh bila draf faktur ongkirnya juga ada.

    ongkir_tagih.py [tagih|batal] [titik pertama]

Sakelar penagihan dan PPN ongkir KSC dinyalakan selama uji lalu dimatikan lagi (bawaannya mati). Pengaturan berlaku untuk seluruh DB
uji: jangan dijalankan bersamaan dengan uji lain di DB yang sama.
"""
import collections
import sys

from alur import *  # noqa: F403
from mati import tiap_titik

APA = "batal" if sys.argv[1:] and sys.argv[1] == "batal" else "tagih"
DARI = int(sys.argv[2]) if sys.argv[2:] else 1
LOG, FIN = {"u": "wh.admin"}, {"u": "finance"}
SAKELAR = ("sales.ongkir_tagih_aktif", "sales.ongkir_ppn_aktif")


def atur(nilai):
    wajib(call("PUT", "/config/values", {"items": [{"key": k, "value": nilai, "scope_type": "entity", "scope_id": "ent_ksc", "reason": "uji titik mati"}
                                                   for k in SAKELAR]}), "sakelar")


def siap():
    """Satu pesanan terkirim lewat ekspedisi, ongkirnya ditanggung pelanggan dan sudah dicatat, faktur pajaknya terbit."""
    isi = badan_so(roll_bebas(1))
    isi["rencana_kirim"] = [{"cara": "kirim", "address_id": isi["shipping_address_id"], "tanggal": hari(2), "ongkir": {"ditanggung": "pelanggan"},
                             "baris": [{"line_id": x["product_id"], "qty": x["quantity"]} for x in isi["items"]]}]
    so = wajib(post("/sales-orders", isi), "SO")["id"]
    konfirmasi(so)
    ambil(so)
    lewati_cek_muat(so)
    eks = mdb.ekspedisi.find_one({"aktif": {"$ne": False}}) or wajib(post("/logistics/ekspedisi", {"nama": "Ekspedisi Uji Mati"}, **LOG), "ekspedisi")
    r = wajib(get(f"/sales-orders/{so}/rencana-kirim"), "rencana")["rencana"][0]
    p = wajib(post("/logistics/perjalanan", {"mode": "expedition", "ekspedisi_id": eks["id"], "tracking_no": "RESI-T", "tanggal": hari(2), "alasan": "lewat ekspedisi",
                                             "muatan": [{"order_id": so, "rencana_id": r["id"], "versi": r["versi"]}]}, **LOG), "perjalanan")["id"]
    wajib(post(f"/logistics/perjalanan/{p}/surat-jalan", {}, **LOG), "surat jalan")
    b = wajib(post("/logistics/ongkir", {"jenis": "perjalanan", "sumber_id": p, "amount": 75000.55, "tanggal": hari(0)}, **LOG), "ongkir")[0]
    wajib(post(f"/sales-orders/{so}/tax-invoice", {}, **FIN), "faktur")
    c = {"so": so, "biaya": b["id"], "baris": b["rincian"][0]["id"]}
    if APA == "batal":
        wajib(post(f"/logistics/ongkir/{c['biaya']}/tagih", {"baris_id": c["baris"]}, **FIN), "tagih")
    return c


def lihat(c):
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
    isi = {"baris_id": c["baris"], **({"alasan": "Salah tagih pelanggan"} if APA == "batal" else {})}
    return "POST", f"/logistics/ongkir/{c['biaya']}/tagih" + ("/batal" if APA == "batal" else ""), isi, FIN


atur(True)
try:
    buruk = tiap_titik(f"ongkir_{APA}", siap, pintu, lihat, ks=range(DARI, 1000))
finally:
    atur(False)
sys.exit(bool(buruk))
