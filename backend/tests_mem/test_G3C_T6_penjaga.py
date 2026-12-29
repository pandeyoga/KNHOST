"""G3-C T6 — penjaga "terdaftar sejak lahir" (07 §5.9; program induk: sesudah G3-C setiap isian uang baru wajib terdaftar
di redaktor nominal) + pendaftaran isian uang G1/G2.

Statis (merah bila paket berikut menambah isian uang tanpa mendaftarkannya):
* setiap jenis cetak `DOC_REGISTRY` terklasifikasi di `nominal_registry.CETAK` (kelompok atau "tanpa nominal");
* setiap dataset Pusat Export berkolom `money` terklasifikasi di `EKSPOR`;
* setiap metrik Tanya KN bersatuan Rupiah terklasifikasi di `METRIK`;
* setiap kelompok yang dirujuk registri ada di katalog; setiap jalur menunjuk jenis yang ada;
* isian uang G1/G2 (nilai WIP di mitra, setor pajak) terdaftar; SJ/Rekap/manifest tercatat tanpa nominal.
Dinamis: peran kustom TANPA ACUAN berizin layar luas tanpa `nominal.*` memanggil jalur terdaftar → tidak ada angka
bukan-nol di bawah kunci bernama uang (pola lebih longgar daripada redaktor, supaya salah-kecuali tertangkap).
"""
from __future__ import annotations

import importlib
import json
import re
import uuid

import pytest

import nominal_registry as nr

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


def _datasets():
    out = {}
    for mod in ("services.export_registry", "services.export_registry_more", "services.export_registry_wms"):
        m = importlib.import_module(mod)
        for name in dir(m):
            v = getattr(m, name)
            if isinstance(v, list) and v and isinstance(v[0], dict) and "columns" in v[0] and "id" in v[0]:
                for d in v:
                    out.setdefault(d["id"], d)
    return out


def test_G3C_T6_U1_setiap_jenis_cetak_terklasifikasi():
    from services.pdf_resolvers import DOC_REGISTRY
    belum = sorted(k for k in DOC_REGISTRY if k not in nr.CETAK and k not in nr.CETAK_TUNDA)
    assert not belum, f"jenis cetak tanpa klasifikasi nominal (nominal_registry.CETAK): {belum}"
    basi = sorted(k for k in nr.CETAK if k not in DOC_REGISTRY)
    assert not basi, f"klasifikasi cetak untuk jenis yang tidak ada: {basi}"


def test_G3C_T6_U2_setiap_dataset_ekspor_beruang_terklasifikasi():
    ds = _datasets()
    beruang = {k for k, d in ds.items() if any(c.get("type") == "money" for c in d["columns"])}
    assert not sorted(beruang - set(nr.EKSPOR)), f"dataset ekspor berkolom uang tanpa kelompok: {sorted(beruang - set(nr.EKSPOR))}"
    assert not sorted(set(nr.EKSPOR) - beruang), f"klasifikasi ekspor basi: {sorted(set(nr.EKSPOR) - beruang)}"


def test_G3C_T6_U3_setiap_metrik_rupiah_terklasifikasi():
    from services.analytics_catalog import METRICS
    idr = {k for k, m in METRICS.items() if m["unit"] == "idr"}
    assert idr == set(nr.METRIK), (sorted(idr - set(nr.METRIK)), sorted(set(nr.METRIK) - idr))


def test_G3C_T6_U4_kelompok_dan_jenis_konsisten():
    dirujuk = set()
    for kel in [*nr.ANTREAN.values(), *nr.CETAK.values(), *nr.METRIK.values(),
                *(e["kelompok"] for e in nr.EKSPOR.values()), *(j["kelompok"] for j in nr.JENIS.values()),
                *(k for m in nr.RINGKASAN_MEJA.values() for k in m.values()),
                *(k for m in nr.ANTREAN_PER_REF.values() for k in m.values())]:
        dirujuk |= set(kel or ())
    assert dirujuk <= set(nr.KELOMPOK), sorted(dirujuk - set(nr.KELOMPOK))
    assert set(nr.PRASYARAT.values()) <= set(nr.AKTIF) and set(nr.SUMBER) == set(nr.AKTIF)
    meja = {m for m, _ in nr.ANTREAN}
    for _rx, jenis in nr.JALUR:
        assert ((jenis.split(":", 1)[1] in meja) if jenis.startswith("meja:")
                else jenis in ("cetak_daftar", "papan_setuju") or jenis in nr.JENIS), jenis
    for k, v in nr.KELOMPOK.items():
        assert len(v["label"]) <= 45 and v["status"] in ("aktif", "rencana"), k


def test_G3C_T6_U4b_setiap_antrean_persetujuan_terklasifikasi():
    from services.approval_backlog_service import QUEUES
    kunci = {q[0] for q in QUEUES}
    belum = sorted(k for k in kunci if k not in nr.PAPAN_SETUJU)
    assert not belum, f"antrean Pusat Persetujuan tanpa kelompok nominal (nominal_registry.PAPAN_SETUJU): {belum}"
    assert not sorted(set(nr.PAPAN_SETUJU) - kunci), sorted(set(nr.PAPAN_SETUJU) - kunci)


def test_G3C_T6_U5_isian_g1_g2_terdaftar():
    from services import makloon_wip_service as wip
    assert set(wip.NILAI_KOLOM) <= nr.KUNCI_WIP                                  # G2-F nilai barang di mitra
    for k in ("nominal", "kewajiban", "disetor", "sisa", "selisih"):            # G1-B setor pajak
        assert k in nr.KUNCI_SETOR_PAJAK
    from services import nominal
    assert nominal.jalur_untuk("/api/makloon-wip") == "nilai_wip"
    assert nominal.jalur_untuk("/api/tax/remittances/outstanding") == "setor_pajak"
    for jenis in ("shipment", "delivery_note", "delivery_manifest", "picking_list"):   # G1-E SJ/Rekap tanpa harga
        assert nr.CETAK[jenis] is None


# ─── Uji dinamis ───────────────────────────────────────────────────────────────────────────────────────────────────
_UANG_LONGGAR = re.compile(r"(price|amount|total|value|revenue|omzet|grand|dpp|ppn|paid|outstanding|sisa|nilai|harga|"
                           r"komisi|commission|cost|margin|plafon|balance|bayar|tagihan|sales)", re.I)
#: Kunci bernama mirip uang yang memang JUMLAH/hitungan (diperiksa satu per satu; menambah butir = alasan di komentar).
_BOLEH = re.compile(r"(count|orders|_qty|qty_|quantity|rolls|items|_days|percent|_pct|rate|rank|total_orders|"
                    r"shown|open_items|^total$|page|lines|customers|sales_id|sales_name|sales_team|_by|label|status|"
                    r"_at$|number|_id$|kind|unit|name)", re.I)


def _bocor(obj, path="", out=None):
    out = [] if out is None else out
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}"
            if isinstance(v, (int, float)) and not isinstance(v, bool) and v and _UANG_LONGGAR.search(str(k)) \
                    and not _BOLEH.search(str(k)):
                out.append(f"{p}={v}")
            else:
                _bocor(v, p, out)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            _bocor(v, f"{path}[{i}]", out)
    return out


async def test_G3C_T6_U6_sapuan_peran_tersamar_tanpa_angka(klien, db, peran_tanpa_acuan, akun, sesi):
    cust = await db.customers.find_one({"entity_id": KSC}, {"_id": 0}) or {}
    cid = cust.get("id") or "cus_g3c_t6"
    sid = f"so_g3c_t6_{uuid.uuid4().hex[:6]}"
    so = {"id": sid, "number": f"SO-G3C6-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": cid,
          "customer_name": cust.get("name") or "Toko Sapuan", "status": "approved", "order_type": "regular",
          "grand_total": 2750000.0, "total_amount": 2500000.0, "dpp": 2500000.0, "ppn_amount": 275000.0,
          "paid_total": 1000000.0, "payment_status": "partial", "created_at": "2026-11-26T00:00:00+00:00",
          "updated_at": "2026-11-26T00:00:00+00:00",
          "items": [{"product_id": "p_g3c6", "product_name": "Kain Sapuan", "quantity": 25, "unit": "yard",
                     "price": 100000.0, "line_total": 2500000.0}],
          "payments": [{"amount": 1000000.0, "method": "transfer"}],
          "pending_approvals": [{"id": "pa_g3c6", "type": "nilai", "status": "pending", "amount": 2750000.0,
                                 "reason": "Nilai order Rp 2.750.000 memerlukan persetujuan.",
                                 "requested_at": "2026-11-26T00:00:00+00:00"}]}
    await db.sales_orders.insert_one(dict(so))
    await db.sales_orders.insert_one({**so, "id": sid + "_s", "number": so["number"] + "-S", "order_type": "sample",
                                      "sample_billing": "paid", "status": "waiting_approval"})
    rid = await peran_tanpa_acuan({
        "order": ["view", "confirm", "view_sales_kpi"], "sample_order": ["view"], "price_approval": ["view"],
        "customer": ["view"], "product": ["view"], "manager_home": ["view"], "design_request": ["view"],
        "wms": ["view"], "ar_receipt": ["view", "create"], "payment_report": ["decide"], "makloon_order": ["view"],
        "approval": ["view"]},
        label="Sapuan Tanpa Nominal Uji")
    h = await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)
    jalur = ["/api/sales-orders", "/api/sales-orders?page=1&page_size=10", f"/api/sales-orders/{sid}",
             "/api/sales-orders/stats/summary", f"/api/sales-orders/{sid}/journey", "/api/sample-orders",
             "/api/sample-orders/desk", "/api/price-approvals", "/api/special-orders", "/api/dashboard",
             "/api/desks/so-tracker", "/api/sales-admin/desk", "/api/finance/desk", "/api/md/desk",
             "/api/warehouse-admin/desk", f"/api/customers/{cid}/360", "/api/sales/kpi", "/api/sales/order-dashboard",
             "/api/sales/my-rank", "/api/home/sales", "/api/home/manager", "/api/approvals/queue",
             "/api/approvals/queue-board/sales_order", "/api/approvals/backlog?oldest=8",
             # G4-A — daftar kartu pelanggan (Pesanan & Surat Jalan) terdaftar sejak lahir.
             f"/api/customers/{cid}/card/orders", f"/api/customers/{cid}/card/shipments"]
    from services import nominal

    def _yang_dinilai(url: str, body):
        """Bagian respons yang SEHARUSNYA tersamar untuk kelompok aktif: antrean meja jumlah/qty dan antrean kelompok
        `rencana` (harga beli, hutang, kas, …) dikeluarkan; katalog produk di dasbor ditunda M38."""
        jenis = nominal.jalur_untuk(url.split("?")[0])
        if jenis and jenis.startswith("meja:") and isinstance(body, dict):
            meja = jenis.split(":", 1)[1]
            qs = [q for q in body.get("queues") or [] if q.get("value_kind") not in ("count", "qty")
                  and set(nr.ANTREAN.get((meja, q.get("id")), ("x",)) or ()) & set(nr.AKTIF)]
            return {**body, "queues": qs}
        if jenis == "dasbor" and isinstance(body, dict):
            return {k: v for k, v in body.items() if k != "products"}   # nr.MENUNGGU_M38
        return body

    temuan, diuji = {}, 0
    for url in jalur:
        r = await klien.get(url, headers=h)
        if r.status_code != 200 or "json" not in r.headers.get("content-type", ""):
            continue
        diuji += 1
        b = _bocor(_yang_dinilai(url, r.json()))
        if b:
            temuan[url] = b[:8]
    assert diuji >= 18, f"terlalu sedikit jalur yang terbuka untuk peran uji ({diuji})"
    r = await klien.get("/api/approvals/queue", headers=h)
    assert any(x.get("order_id") == sid or x.get("id") == sid or sid in json.dumps(x) for x in r.json()), \
        "antrean persetujuan memuat SO uji (sapuan benar-benar menilai barisnya)"
    assert not temuan, json.dumps(temuan, ensure_ascii=False, indent=1)
