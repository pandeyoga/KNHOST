"""G3 tinjauan akhir M-5 — sapuan SEMUA rute GET `/api` (terdaftar di registri maupun tidak) untuk "Admin Sales tanpa harga".

T6 U6 hanya menilai jalur terdaftar, hanya angka di kunci bernama uang, dan mengeluarkan antrean jumlah/qty — tiga kelas
kebocoran tinjauan akhir (C-1 cetak lama, I-1 teks giliran, I-2 jalur terlewat) mustahil tertangkap. Sapuan ini (bentuk
probe tinjauan `test_probe_sapuan_semua_get.py`) memanggil setiap rute GET yang menjawab 200 dan mencari angka SO uji
MENTAH maupun BERFORMAT ("7.773.119", juga di teks "Rp …" dan di antrean jumlah), di JSON, HTML, dan teks.

Putaran susulan (tinjauan ulang): bentuk data KEDUA — SO terkirim dengan piutang terbuka (jurnal surat jalan, jatuh tempo
lewat), retur selesai bernota kredit, pesanan sample di gudang — plus rute berparameter (rekening koran JSON & cetak,
Meja Kredit per antrean) dan respons aksi retur; angka turunan (sisa = total − bayar) dan kalimat dikenal tanpa "Rp"
("Sisa tagihan 4.442.002") ikut dicari.

Daftar boleh wajib beralasan dan menyebut paketnya: `BOLEH` (seluruh rute) atau `BOLEH_ISIAN` (jalur isian JSON — angka
per PELANGGAN tetap kelompok `piutang`, pertanyaan pemilik). Rute baru yang membocorkan angka SO uji memerahkan uji ini.
"""
from __future__ import annotations

import asyncio
import json
import re
import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
#: Angka SO uji yang tidak mungkin muncul kebetulan (total, DPP, harga satuan, PPN, bayar/retur, sisa = 7.773.119 −
#: 3.331.117) — mentah & berformat.
TOK = ("7773119", "7.773.119", "7,773,119", "7002809", "7.002.809", "111043", "111.043", "770310", "770.310",
       "3331117", "3.331.117", "4442002", "4.442.002")
#: Kalimat dikenal yang menulis nominal TANPA "Rp" (regex teks "Rp …" redaktor tidak menangkapnya).
KALIMAT = re.compile(r"(Sisa tagihan|senilai|Total:?)\s+\d[\d.]{3,}")
#: Rute yang tidak disapu: berkas biner/unduhan/aliran (bukan bacaan layar), cetak registri (diuji G3-C T7/T12).
LEWATI = ("export", "download", "stream", ".xlsx", ".csv", "/sse", "backup", "/pdf/render", "/file", "attachment",
          "image", "/logo", "photo", ".pdf")
#: Kebocoran yang diketahui & DITUNDA untuk SELURUH rute (alasan + paket).
BOLEH = {
    "/api/notifications": "M-6 — lonceng notifikasi memuat teks Rupiah giliran; ditunda G9-A (keputusan M42 b).",
    "/api/customers/{customer_id}/balance": "Saldo per PELANGGAN = kelompok piutang (pertanyaan pemilik, tunda).",
    "/api/customers/{customer_id}/exposure": "Eksposur per PELANGGAN = kelompok piutang (pertanyaan pemilik, tunda).",
    # G5-A T6 — posisi bersih kepala kartu = angka per PELANGGAN dari saldo tersimpan yang sama dengan `/balance`
    # (piutang `ar_delivered`); kelompok `piutang` (nominal_registry jenis `posisi_pelanggan`), izinnya lahir G9-A.
    "/api/customers/{customer_id}/net-position": "Posisi bersih per PELANGGAN = kelompok piutang (G5-A; sama dengan "
                                                 "/balance, pertanyaan pemilik, tunda).",
}
#: Kebocoran yang diketahui per ISIAN JSON (regex atas jalur isian): angka per PELANGGAN (piutang, pertanyaan pemilik).
_PER_PELANGGAN = r"(^|\.)credit\.|^\.projected_ar$|^\.gate\.(exposure|overdue)\.|^\.gate\.reasons\[\d+\]\.data\."
BOLEH_ISIAN = {
    "/api/customers": _PER_PELANGGAN,
    "/api/customers/{customer_id}/360": _PER_PELANGGAN,
    "/api/customers/{customer_id}/credit-status": _PER_PELANGGAN,
    "/api/credit-desk": r"^\.items\[\d+\]\.total_outstanding$",
}
#: Isian parameter jalur → nilai uji; parameter lain = id SO uji.
QUERY = {"/api/documents/trace/{doc_type}/{doc_id}/print": "format=html"}


async def _peran_tanpa_harga(klien, kepala_admin, label: str) -> str:
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": label, "base_role": "sales_admin", "description": "uji M-5"})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    role = (await klien.get(f"/api/access/roles/{rid}", headers=kepala_admin)).json()
    perms = {k: list(v) for k, v in role["permissions"].items()}
    perms["nominal"] = [a for a in perms.get("nominal", []) if a != "harga_jual"]
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin,
                          json={"permissions": perms, "expected_version": role.get("version")})
    assert r.status_code == 200, r.text
    return rid


def _isian(o, path=""):
    if isinstance(o, dict):
        for k, v in o.items():
            yield from _isian(v, f"{path}.{k}")
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from _isian(v, f"{path}[{i}]")
    else:
        yield path, str(o)


def _temuan(resp, route: str):
    """Token/kalimat bocor di respons (JSON per isian, lainnya per teks), dikurangi daftar boleh isian rute ini."""
    boleh = re.compile(BOLEH_ISIAN[route]) if route in BOLEH_ISIAN else None
    try:
        data = resp.json()
    except ValueError:
        data = None
    if data is None:
        txt = resp.text
        return [t for t in TOK if t in txt] + KALIMAT.findall(txt)
    out = []
    for p, v in _isian(data):
        if (any(t in v for t in TOK) or KALIMAT.search(v)) and not (boleh and boleh.search(p)):
            out.append(f"{p}={v[:80]}")
    return out


async def _sapu(klien, h, *, cid: str, sid: str, rid_ret: str, tambahan=()):
    import server
    bocor, diuji, seen = {}, 0, set()
    for rt in server.app.routes:
        path = getattr(rt, "path", "")
        if not path.startswith("/api/") or "GET" not in (getattr(rt, "methods", None) or set()):
            continue
        if any(x in path for x in LEWATI):
            continue
        url = re.sub(r"\{customer_id\}|\{cid\}|\{party_id\}", cid, path)
        url = re.sub(r"\{return_id\}", rid_ret, url)
        url = re.sub(r"\{doc_type\}", "sales_order", url)
        url = re.sub(r"\{[^}]+\}", sid, url)
        if path in QUERY:
            url = f"{url}?{QUERY[path]}"
        if url in seen:
            continue
        seen.add(url)
        try:
            resp = await asyncio.wait_for(klien.get(url, headers=h), timeout=15)
        except Exception:  # noqa: BLE001 — rute yang macet/galat bukan bocor nominal
            continue
        ctype = resp.headers.get("content-type", "")
        if resp.status_code != 200 or not any(t in ctype for t in ("json", "html", "text")):
            continue
        diuji += 1
        found = _temuan(resp, path)
        if found and path not in BOLEH:
            bocor[url] = found[:6]
    for metode, url, route in tambahan:   # rute berparameter / aksi (bukan GET polos)
        resp = await (klien.get(url, headers=h) if metode == "GET" else klien.post(url, headers=h, json={}))
        if resp.status_code != 200:
            bocor[f"{metode} {url}"] = [f"status {resp.status_code}: {resp.text[:120]}"]
            continue
        found = _temuan(resp, route)
        if found:
            bocor[f"{metode} {url}"] = found[:6]
    return diuji, bocor


async def _retur(db, *, sid, so, cid, rid_ret, status="pending", cn=None):
    doc = {"id": rid_ret, "number": f"RJ-FXM5-{rid_ret[-6:]}", "order_id": sid, "order_number": so["number"],
           "entity_id": KSC, "customer_id": cid, "customer_name": so["customer_name"], "status": status,
           "return_type": "retur", "total_refund": 3331117.0, "total_amount": 3331117.0,
           "credit_note_amount": 3331117.0, "created_at": "2026-11-29T05:00:00+00:00",
           "created_by": "sales@kainnusantara.id",
           "items": [{"product_id": "p_fxm5", "product_name": "Kain Sapuan", "quantity_returned": 30, "unit": "yard",
                      "price": 111043.0, "line_total": 3331117.0}],
           "refs": [{"rel": "parent", "doc_type": "sales_order", "doc_id": sid}]}
    if cn:
        doc.update(settled_at="2026-11-29T06:00:00+00:00", settled_by="fin", outcome="refund", credit_note_id=cn,
                   credit_note_number=f"NK-{cn[-6:]}")
    await db.sales_returns.insert_one(doc)


def _so(cust, cid, u, **kw) -> dict:
    so = {"id": f"so_fxm5_{uuid.uuid4().hex[:6]}", "number": f"SO-FXM5-{uuid.uuid4().hex[:12]}", "entity_id": KSC,
          "customer_id": cid, "customer_name": cust.get("name") or "Toko Sapuan", "customer_city": "Solo",
          "status": "approved", "order_type": "regular", "payment_status": "partial", "grand_total": 7773119.0,
          "total_amount": 7002809.0, "dpp": 7002809.0, "ppn_rate": 11, "ppn_amount": 770310.0,
          "paid_total": 3331117.0, "created_at": "2026-11-29T05:00:00+00:00", "updated_at": "2026-11-29T05:00:00+00:00",
          "sales_name": "Sales Uji", "created_by": "sales@kainnusantara.id", "created_by_id": u["id"],
          "sales_id": u["id"],
          "items": [{"product_id": "p_fxm5", "product_name": "Kain Sapuan", "sku": "M5-1", "quantity": 63,
                     "unit": "yard", "price": 111043.0, "line_total": 7002809.0, "subtotal": 7002809.0}],
          "payments": [{"amount": 3331117.0, "method": "transfer"}],
          # C5 — tahan kredit, tahan bayar, dan izin kirim tanpa lunas membawa angka pesanan yang sama
          "credit_hold": True, "pay_hold": {"since": "2026-11-29T05:00:00+00:00", "required": 7773119.0, "basis": "tercatat"},
          "credit_hold_info": {"since": "2026-11-29T05:00:00+00:00", "checkpoint": "lepas_gudang", "exposure": dict.fromkeys(
              ("ar_delivered", "open_orders", "giro_outstanding", "deposit", "deposit_pending", "this_order", "total", "without_this_order"), 7773119.0),
              "reasons": [{"code": "TELAT", "result": "tahan", "hari": 20, "message": "Ada tagihan telat 20 hari senilai Rp 4.442.002."}]},
          "dispatch_payment_release": {"by": "fin", "at": "2026-11-29T05:00:00+00:00", "reason": "transfer sore", "paid_at_release": 3331117.0,
                                       "required_at_release": 7773119.0, "shortfall_at_release": 4442002.0}}
    so.update(kw)
    return so


async def test_G3C_FX_M5_sapuan_semua_get_tanpa_angka_so(klien, db, kepala_admin, akun, sesi):
    """Bentuk 1: SO `approved` bayar sebagian + retur menunggu + giliran ASLI pemilik."""
    from services import turn_notification_service as tns
    cust = await db.customers.find_one({"entity_id": KSC}, {"_id": 0}) or {}
    cid = cust.get("id") or "cus_fxm5"
    u = await akun(await _peran_tanpa_harga(klien, kepala_admin, "AS tanpa harga sapuan M5"), entitas=(KSC,))
    rid_ret = f"sr_fxm5_{uuid.uuid4().hex[:6]}"
    so = _so(cust, cid, u, refs=[{"rel": "child", "doc_type": "sales_return", "doc_id": rid_ret}],
             pending_approvals=[{"id": "pa_fxm5", "type": "nilai", "status": "pending", "amount": 7773119.0,
                                 "reason": "Nilai order Rp 7.773.119 memerlukan persetujuan.",
                                 "requested_at": "2026-11-29T05:00:00+00:00"}])
    await db.sales_orders.insert_one(dict(so))
    await _retur(db, sid=so["id"], so=so, cid=cid, rid_ret=rid_ret)
    # rencana pembayaran buatan orang atas pesanan itu: total, yang sudah dibayar, dan tahap berikutnya
    await db.payment_plans.insert_one({"id": f"pp_{so['id']}", "number": f"RPB-FXM5-{so['id'][-6:]}", "doc_type": "sales_order", "doc_id": so["id"], "doc_number": so["number"],
                                       "entity_id": KSC, "customer_id": cid, "customer_name": so["customer_name"], "origin": "manual", "status": "active", "mode": "dp_installment",
                                       "total_amount": 7773119.0, "paid_total": 3331117.0, "created_at": "2026-11-29T05:00:00+00:00", "lines": [
                                           {"seq": 1, "line_id": "ppl_fxm5_1", "kind": "dp", "label": "Uang muka", "amount": 3331117.0, "paid_amount": 3331117.0, "due_date": "2026-11-30", "status": "paid"},
                                           {"seq": 2, "line_id": "ppl_fxm5_2", "kind": "installment", "label": "Cicilan 1", "amount": 4442002.0, "paid_amount": 0.0, "due_date": "2027-01-30", "status": "open"}]})
    # giliran ASLI (pemilik pesanan = pengguna uji) → baris "Giliran saya" + lonceng (SO berstatus "approved": baris
    # giliran hanya tampil selama dokumennya masih di tahap itu)
    assert await tns.notify_turn("sales_orders", so) >= 1
    diuji, bocor = await _sapu(klien, await sesi(u, entitas=KSC), cid=cid, sid=so["id"], rid_ret=rid_ret)
    assert diuji >= 250, f"terlalu sedikit rute GET yang terbuka untuk peran uji ({diuji})"
    assert not bocor, json.dumps(bocor, ensure_ascii=False, indent=1)


async def test_G3C_FX_M5_sapuan_bentuk_piutang_retur_selesai_sample(klien, db, kepala_admin, akun, sesi):
    """Bentuk 2: SO terkirim + piutang terbuka lewat jatuh tempo, retur selesai bernota kredit, pesanan sample di gudang."""
    from services import gl_service as gl
    cust = await db.customers.find_one({"entity_id": KSC}, {"_id": 0}) or {}
    cid = cust.get("id") or "cus_fxm5"
    u = await akun(await _peran_tanpa_harga(klien, kepala_admin, "AS tanpa harga sapuan M5 b2"), entitas=(KSC,))
    rid_ret = f"sr_fxm5_{uuid.uuid4().hex[:6]}"
    so = _so(cust, cid, u, status="shipped", payment_status="unpaid", paid_total=0.0, payments=[],
             created_at="2026-09-20T05:00:00+00:00", confirmed_at="2026-09-20T05:00:00+00:00",
             shipped_at="2026-09-25T05:00:00+00:00", due_date="2026-10-25", payment_term_code="NET30",
             payment_term_days=30, is_pkp=True,
             refs=[{"rel": "child", "doc_type": "sales_return", "doc_id": rid_ret}])
    await db.sales_orders.insert_one(dict(so))
    shid = f"shp_fxm5_{uuid.uuid4().hex[:6]}"
    await db.shipments.insert_one({"id": shid, "shipment_no": f"SJ-FXM5-{uuid.uuid4().hex[:12]}", "order_id": so["id"],
                                   "entity_id": KSC, "customer_id": cid, "status": "dispatched",
                                   "rolls": [{"roll_id": "r_fxm5", "length": 63.0}],
                                   "created_at": "2026-09-25T05:00:00+00:00"})
    await gl._insert_entry(lines=[{"account_code": "1-1200", "debit": 7773119.0, "credit": 0.0},
                                  {"account_code": "4-1000", "debit": 0.0, "credit": 7773119.0}],
                           description="uji SJ", date="2026-09-25T03:00:00+00:00", source_type="shipment_revenue",
                           source_id=shid, entity_id=KSC, created_by="system", source_label="SJ-FXM5",
                           ref={"order_id": so["id"], "order_number": so["number"]})
    cn = f"cn_fxm5_{uuid.uuid4().hex[:6]}"
    await db.credit_notes.insert_one({"id": cn, "number": f"NK-{cn[-6:]}", "gross_amount": 3331117.0, "entity_id": KSC})
    await _retur(db, sid=so["id"], so=so, cid=cid, rid_ret=rid_ret, status="settled", cn=cn)
    sample = _so(cust, cid, u, id=f"sos_fxm5_{uuid.uuid4().hex[:6]}", number=f"SOS-FXM5-{uuid.uuid4().hex[:4]}",
                 status="confirmed", order_type="sample", sample_billing="paid",
                 items=[{"product_id": "p_fxm5", "product_name": "Kain Sapuan", "quantity": 63, "unit": "yard",
                         "price": 111043.0, "sample_price_per_unit": 111043.0, "subtotal": 7002809.0,
                         "is_sample": True}])
    await db.sales_orders.insert_one(dict(sample))
    draf = f"sr_fxm5d_{uuid.uuid4().hex[:6]}"
    await _retur(db, sid=so["id"], so=so, cid=cid, rid_ret=draf, status="draft")
    q = f"entity_id={KSC}&from=2026-09-01&to=2026-11-30"
    tambahan = [("GET", f"/api/customers/{cid}/statement?{q}", "/api/customers/{customer_id}/statement"),
                ("GET", f"/api/customers/{cid}/statement.pdf?{q}&format=html", "/api/customers/{customer_id}/statement.pdf"),
                ("GET", f"/api/customers/{cid}/reminder-text?entity_id={KSC}", "/api/customers/{customer_id}/reminder-text"),
                ("GET", "/api/collection-reminders?days_ahead=60", "/api/collection-reminders"),
                *[("GET", f"/api/credit-desk?queue={qq}", "/api/credit-desk")
                  for qq in ("menunggu_keputusan", "ditahan", "jatuh_tempo", "janji_bayar", "kaji_ulang", "denda")],
                ("POST", f"/api/sales-returns/{draf}/submit", "/api/sales-returns/{return_id}/submit")]
    diuji, bocor = await _sapu(klien, await sesi(u, entitas=KSC), cid=cid, sid=so["id"], rid_ret=rid_ret,
                               tambahan=tambahan)
    assert diuji >= 250, f"terlalu sedikit rute GET yang terbuka untuk peran uji ({diuji})"
    assert not bocor, json.dumps(bocor, ensure_ascii=False, indent=1)
