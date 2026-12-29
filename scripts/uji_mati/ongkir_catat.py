"""Titik mati mencatat ongkir satu serahan ke ekspedisi (C4): server mati di tengah, sesudah menyala lagi satu klik ulang menuntaskannya dengan satu
catatan per PT, tanpa ganda, dan jumlahnya sama dengan yang dibayar.

Serahannya tiga surat jalan 50 meter dari dua PT: satu ditanggung perusahaan, satu ditalangi dulu, satu dibayar pelanggan langsung ke kurirnya. Dibayar
Rp 90.000, jadi KSC dan Kanda masing-masing Rp 45.000, dan yang dibayar langsung tidak pernah tercatat.

    ongkir_catat.py [titik pertama]
"""
import sys
import uuid

from alur import *  # noqa: F403
from mati import tiap_titik

DARI = int(sys.argv[1]) if sys.argv[1:] else 1
ISI = (("ent_ksc", "kn"), ("ent_ksc", "pelanggan_langsung"), ("ent_kanda", "pelanggan"))


def siap():
    """FIXTURE: serahan yang sudah dibawa kurir. Yang diuji hanya tulisan ongkirnya."""
    n = uuid.uuid4().hex[:10]
    pada = f"{hari(0)}T01:00:00+00:00"
    pj, so = f"pjl_okr_{n}", [f"so_okr_{n}_{i}" for i in range(3)]
    mdb.perjalanan_kirim.insert_one({"id": pj, "number": f"JLN-{n}", "status": "berangkat", "versi": 2, "mode": "expedition", "ekspedisi_id": "", "courier_name": "Ekspedisi Uji Mati", "warehouse_id": "", "gudang_ids": [], "tanggal": hari(0), "entity_ids": ["ent_kanda", "ent_ksc"],
                                     "muatan": [{"id": f"mu_{x}", "order_id": x, "order_number": x, "customer_name": "Toko Uji", "entity_id": pt, "rencana_id": f"rk_{x}", "baris": [], "urut": i} for i, (x, (pt, _)) in enumerate(zip(so, ISI), 1)],
                                     "jemput": [], "photos": [], "timeline": [], "created_at": pada, "updated_at": pada})
    for x, (pt, siapa) in zip(so, ISI):
        mdb.sales_orders.insert_one({"id": x, "number": x, "status": "shipped", "entity_id": pt, "customer_id": "cus_okr", "customer_name": "Toko Uji", "items": [{"product_id": "p_okr", "product_name": "Kain Uji", "quantity": 50, "unit": "meter"}], "created_at": pada, "updated_at": pada,
                                     "rencana_kirim": [{"id": f"rk_{x}", "cara": "kirim", "status": "final", "versi": 1, "kurir": {"jenis": "ekspedisi"}, "ongkir": {"ditanggung": siapa}, "baris": [{"line_id": "p_okr", "qty": 50}]}]})
        mdb.shipments.insert_one({"id": f"sj_{x}", "shipment_no": f"SJ-{x}", "status": "dispatched", "entity_id": pt, "order_id": x, "rencana_id": f"rk_{x}", "product_id": "p_okr", "qty": 50, "unit": "meter", "warehouse_id": "", "perjalanan_id": pj, "logistics_id": f"lgs_{x}", "logistics_status": "in_transit", "created_at": pada})
        mdb.logistics_deliveries.insert_one({"id": f"lgs_{x}", "number": f"LG-{x}", "status": "in_transit", "mode": "expedition", "entity_id": pt, "order_id": x, "order_ids": [x], "rencana_id": f"rk_{x}", "perjalanan_id": pj, "shipment_ids": [f"sj_{x}"], "shipment_nos": [f"SJ-{x}"], "tracking_no": "",
                                             "departed_at": pada, "photos": [], "timeline": [], "positions": [], "created_at": pada, "updated_at": pada})
    return {"pjl": pj, "so": so}


def lihat(c):
    rows = list(mdb.biaya_kirim.find({"sumber.id": c["pjl"]}))
    return {"catatan": sorted((r["entity_id"], r["status"], r["amount"], [x["ditanggung"] for x in r["rincian"]]) for r in rows), "jumlah": round(sum(r["amount"] for r in rows), 2),
            "langsung_tercatat": any(x["order_id"] == c["so"][1] for r in rows for x in r["rincian"]), "riwayat": [mdb.doc_events.count_documents({"doc_id": x, "event": "ongkir_dicatat"}) for x in c["so"]]}


def pintu(c):
    return "POST", "/logistics/ongkir", {"jenis": "perjalanan", "sumber_id": c["pjl"], "amount": 90000, "tanggal": hari(0)}, LOG


def satu_pt(k):
    """Baru catatan satu PT yang tertulis, isinya utuh. Yang belum tetap diingatkan, dan klik ulang melengkapinya."""
    return len(k["catatan"]) == 1 and k["jumlah"] == 45000 and not k["langsung_tercatat"]


sys.exit(bool(tiap_titik("ongkir_catat", siap, pintu, lihat, ks=range(DARI, 1000), bertahap=satu_pt)))
