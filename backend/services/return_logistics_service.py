"""GL-01 × KLR-11 — biaya logistik retur: cara kirim, penanggung, dan jurnal otomatis.

Owner 2026-10-19D: jurnal saat biaya dicatat di awal pengiriman (GL-03); Finance memilih akun pembayaran
kas/bank/hutang (GL-04); cara kirim: diambil customer, armada KN (gratis / customer bayar → ditagih terpisah),
ekspedisi pihak ketiga (ditanggung KN / customer bayar sendiri) (GL-05); PPN ongkir lewat pengaturan (GL-06);
PT pembeban dipilih per pengiriman (GL-07). Idempoten per (retur, jenis biaya); ubah = jurnal balik + baru.
G4-B — satu retur dikerjakan satu orang pada satu waktu (`pegang`): dua simpanan bersamaan dulu menulis dua jurnal. Jurnalnya sendiri
ditulis `ongkir_retur_niat`, tahan mati di tengah.
"""
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

from core_utils import now_iso
from db import db
from services import gl_service
from services.book_date import tanggal_buku   # PK-37

TYPES = {"customer_return": "Ongkir retur dari customer", "qc_trip": "Perjalanan Jakarta–Rancamalang (QC)",
         "replacement_shipping": "Kirim barang pengganti"}
MODES = {"pickup": "Diambil customer / kurir customer", "own_fleet": "Armada KN", "third_party": "Ekspedisi pihak ketiga"}
BEARER_LABEL = {
    ("pickup", "customer"): "Customer mengurus sendiri",
    ("own_fleet", "company"): "Gratis (ditanggung KN)",
    ("own_fleet", "customer"): "Customer bayar — ditagih terpisah",
    ("third_party", "company"): "Ditanggung KN",
    ("third_party", "customer"): "Customer bayar sendiri ke ekspedisi",
}
VAT_KEY = "returns.logistics_vat_enabled"
SOURCE = "return_logistics"
#: RQC — retur qc2: ongkir barang retur ke gudang / ke Rancamalang dicatat di biaya Kiriman ke Rancamalang (spec §11 M3)
QC2_LEWAT_KIRIMAN = ("customer_return", "qc_trip")


#: sesudah status ini ongkirnya tidak berubah lagi
SELESAI = ("refund_settled", "credit_settled", "nego_settled", "settled", "rejected", "cancelled")
PESAN_SELESAI = "Retur sudah selesai — biaya logistik tidak bisa diubah"


@asynccontextmanager
async def pegang(ret: Dict[str, Any], aksi: str = "menyimpan ongkir retur"):
    """Kunci pesanan retur ini selama ongkirnya dibaca dan ditulis; sama dengan yang dipakai penyelesaian uangnya."""
    from services.pesanan_tuntas import kunci_pesanan
    async with kunci_pesanan(ret.get("order_id") or f"retur:{ret['id']}", aksi, sebutan="Retur ini"):
        yield


async def vat_enabled(entity_id: str) -> bool:
    from services import config_resolver
    return bool(await config_resolver.value_of(VAT_KEY, {"entity_id": entity_id} if entity_id else None))


async def pay_accounts(entity_id: str) -> List[Dict[str, Any]]:
    """Pilihan akun pembayaran ongkir: kas/bank (1-11xx) dan kewajiban (hutang ekspedisi dsb.). Kas & Bank 1 — akun
    rekening (ber-`bank_account_id`) TIDAK ditawarkan: jurnal ongkir menulis akun kas langsung tanpa dokumen kas,
    padahal akun rekening hanya diisi lewat pintu kas (`cash_ledger.create_cash`) — saldo akun = buku kas rekening.
    `save` memeriksa kode terhadap daftar ini, jadi kode akun rekening dari API juga ditolak. Kas & Bank 3 — akun kas
    kasir (`gl_service.akun_kas_kasir`: templat 1-1105 + pemetaan `kas_bank.kas_kasir` PT itu) juga tidak ditawarkan
    dengan alasan yang sama (kas kasir hanya diisi lewat pintu kas). G1-A (09-CC-02, keputusan M22) — akun kontrol PT itu
    (Hutang Usaha, antar-PT, dan akun kebutuhan ber-buku pembantu lain: `gl_mapping_service.control_accounts`) juga tidak
    ditawarkan: hutang ke ekspedisi dicatat lewat tagihan pemasok supaya bisa dibayar lewat pintu baku dan tampil di
    kartu pemasok; jurnal ongkir ke akun kontrol tanpa dokumen membuat buku besar ≠ buku pembantu."""
    from services import gl_mapping_service as glm
    accs = await gl_service.effective_accounts(None, entity_id or None)
    kasir = await gl_service.akun_kas_kasir(entity_id)
    kontrol = await glm.control_accounts(entity_id or None)
    out = [{"code": c, "name": a.get("name", ""), "kind": "kas_bank" if c.startswith("1-11") else "hutang"}
           for c, a in accs.items() if a.get("is_active") is not False and a.get("is_postable") is not False
           and not a.get("bank_account_id") and c not in kasir and c not in kontrol
           and (c.startswith("1-11") or (a.get("type") == "liability" and c.startswith("2-1")))]
    return sorted(out, key=lambda x: x["code"])


async def _pesan_akun_bayar(entity_id: str, code: str) -> str:
    """Kalimat penolakan akun bayar ongkir yang tidak ada di `pay_accounts` (akun kontrol diberi alasan sendiri)."""
    from services import gl_mapping_registry as reg
    from services import gl_mapping_service as glm
    ledger = (await glm.control_accounts(entity_id or None)).get(code)
    if ledger:
        return (f"Akun {code} adalah akun kontrol {reg.CONTROL_LEDGERS[ledger]['label']} dan tidak bisa dipakai untuk "
                "membayar ongkir. Catat hutang ekspedisi sebagai tagihan pemasok, atau pilih akun kas/bank.")
    return f"Akun pembayaran {code} bukan akun kas/bank/hutang yang aktif"


def _norm(c: Dict[str, Any], ret: Dict[str, Any]) -> Dict[str, Any]:
    t, mode, bearer = c.get("type"), c.get("mode") or "third_party", c.get("bearer") or "company"
    if t not in TYPES or mode not in MODES:
        raise ValueError("Jenis biaya / cara kirim tidak dikenal")
    if mode == "pickup":
        bearer = "customer"
    if (mode, bearer) not in BEARER_LABEL:
        raise ValueError("Penanggung biaya tidak dikenal")
    amount = 0.0 if mode == "pickup" else round(float(c.get("amount") or 0), 2)
    vat = round(float(c.get("vat_amount") or 0), 2) if bearer == "company" else 0.0
    if amount < 0 or vat < 0:
        raise ValueError("Nominal tidak boleh negatif")
    if mode == "own_fleet" and bearer == "customer" and amount <= 0:
        raise ValueError("Armada KN dibayar customer: isi nominal yang ditagihkan")
    return {"type": t, "label": TYPES[t], "mode": mode, "mode_label": MODES[mode], "bearer": bearer,
            "bearer_label": BEARER_LABEL[(mode, bearer)], "amount": amount, "vat_amount": vat,
            "note": (c.get("note") or "").strip(), "pay_account_code": (c.get("pay_account_code") or "").strip(),
            "pay_account_id": (c.get("pay_account_id") or "").strip() if bearer == "company" else "",   # PP-15 — rekening yang membayar
            "charged_entity_id": c.get("charged_entity_id") or ret.get("entity_id") or ""}


async def _desired_lines(ret: Dict[str, Any], r: Dict[str, Any]) -> Optional[List[Dict[str, Any]]]:
    num = ret.get("number", "")
    desc = f"{r['label']} · retur {num}"
    if r["mode"] == "pickup" or r["amount"] <= 0:
        return None
    if r["bearer"] == "customer":
        if r["mode"] != "own_fleet":
            return None  # customer membayar ekspedisi langsung — tidak lewat buku KN
        return [{"account_key": "retur.ongkir_piutang_customer", "debit": r["amount"], "credit": 0.0,
                 "description": f"Tagihan ongkir ke {ret.get('customer_name', 'customer')} · {desc}"},
                {"account_key": "retur.ongkir_pendapatan", "debit": 0.0, "credit": r["amount"], "description": desc}]
    lines = [{"account_key": "retur.ongkir_perusahaan", "debit": r["amount"], "credit": 0.0, "description": desc}]
    if r["vat_amount"] > 0:
        lines.append({"account_key": "retur.ongkir_ppn_masukan", "debit": r["vat_amount"], "credit": 0.0,
                      "description": f"PPN masukan ongkir · {desc}"})
    from services.kas_ongkir_retur import akun_jurnal
    kode = akun_jurnal(r.get("pay_kas") or {}, r["pay_account_code"])   # PP-15 — akun kas rekening yang membayar
    pay = {"account_code": kode, "fixed_account": True} if kode \
        else {"account_key": "retur.ongkir_pembayaran"}
    lines.append({**pay, "debit": 0.0, "credit": round(r["amount"] + r["vat_amount"], 2),
                  "description": f"Pembayaran {desc}"})
    return lines


def _sig(entity: str, lines: List[Dict[str, Any]]) -> tuple:
    return (entity, tuple(sorted((ln["account_code"], round(ln.get("debit", 0), 2), round(ln.get("credit", 0), 2))
                                 for ln in lines if ln.get("debit") or ln.get("credit"))))


def acuan(ret: Dict[str, Any], jenis: str) -> Dict[str, Any]:
    return {"return_id": ret["id"], "return_number": ret.get("number", ""), "cost_type": jenis}


async def _reverse(je: Dict[str, Any], reason: str, actor: Dict[str, Any]) -> None:
    # PK-36 — dokumen ini pemilik jurnalnya (ongkir ditagih ke pelanggan = Dr piutang): bukan pembalikan manual (P10).
    # PK-37 — tanggal buku WIB.
    await gl_service.reverse_entry(je["id"], tanggal_buku(), reason, actor, periksa_akun_kontrol=False)


async def sisip_jurnal(ret: Dict[str, Any], x: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    """Jurnal baru satu jenis biaya (`x` = satu langkah `ongkir_retur_niat.rencana`)."""
    from services import gl_mapping_service as glm
    r, t = x["r"], x["jenis"]
    pt, ref = r["charged_entity_id"], acuan(ret, t)
    baris = await glm.remap_lines(x["baru"], pt, SOURCE)
    if await gl_service.menyentuh_kas_lama(pt, [ln["account_code"] for ln in baris]):
        ref["kas_belum_tertaut"] = True   # Kas & Bank 1 (R7) — ongkir dibayar dari akun kas lama tanpa dokumen kas
    ke = await db.journal_entries.count_documents({"source_type": SOURCE, "ref.return_id": ret["id"], "ref.cost_type": t}) + 1
    return await gl_service._insert_entry(
        lines=x["baru"], description=f"{r['label']} · retur {ret.get('number', '')} ({r['bearer_label']})", date=now_iso(), source_type=SOURCE,
        source_id=f"{ret['id']}:{t}:{ke}", entity_id=pt, created_by=actor.get("name", "system"), source_label=f"Ongkir retur {ret.get('number', '')}", ref=ref)


def boleh_dibatalkan(ret: Dict[str, Any], costs: List[Any]) -> bool:
    """Retur yang ditolak sesudah truknya jalan: ongkirnya hanya bisa dibatalkan, tidak diisi ulang."""
    return ret.get("status") == "rejected" and not costs and bool((ret.get("logistics_costs") or {}).get("tinjau"))


async def save(ret: Dict[str, Any], costs: List[Dict[str, Any]], actor: Dict[str, Any], can_post: bool) -> Dict[str, Any]:
    from services import ongkir_retur_niat as jurnalnya
    async with pegang(ret):
        ret = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0}) or ret   # bisa berubah selagi menunggu giliran
        if ret.get("status") in SELESAI:
            if not boleh_dibatalkan(ret, costs):
                raise ValueError(PESAN_SELESAI)
            if not can_post:
                raise PermissionError("Hanya Finance yang boleh membatalkan ongkir retur yang sudah ditolak")
            return await jurnalnya.batalkan(ret, f"Ongkir retur {ret.get('number', '')} tidak jadi dibayar", actor)
        return await _simpan(ret, costs, actor, can_post)


async def _simpan(ret: Dict[str, Any], costs: List[Dict[str, Any]], actor: Dict[str, Any], can_post: bool) -> Dict[str, Any]:
    rows, seen = [], set()
    prev = {c["type"]: c for c in (ret.get("logistics_costs") or {}).get("costs", [])}
    vat_on = await vat_enabled(ret.get("entity_id", ""))
    for c in costs:
        r = _norm(c, ret)
        if r["type"] in QC2_LEWAT_KIRIMAN:   # RQC — `replacement_shipping` tetap per retur
            from services import return_qc2_flow as qflow
            if qflow.is_qc2(ret):
                raise ValueError(qflow.pesan_jalur_lain(ret, qflow.PETUNJUK_ONGKIR))
        if r["type"] in seen:
            raise ValueError(f"{r['label']} diisi dua kali")
        seen.add(r["type"])
        if not vat_on:
            r["vat_amount"] = 0.0
        old = prev.get(r["type"]) or {}
        if not can_post and r["pay_account_code"] != (old.get("pay_account_code") or ""):
            raise PermissionError("Hanya Finance yang boleh memilih akun pembayaran ongkir")
        if r["pay_account_code"] and r["pay_account_code"] not in {a["code"] for a in await pay_accounts(r["charged_entity_id"])}:
            raise ValueError(await _pesan_akun_bayar(r["charged_entity_id"], r["pay_account_code"]))
        if not r["pay_account_code"] and r["bearer"] == "company" and r["mode"] != "pickup" and r["amount"] > 0:
            # G1-A (M22) — lawan bawaan (`retur.ongkir_pembayaran`) yang dipetakan ke akun kontrol juga ditolak.
            from services import gl_mapping_service as glm
            bawaan = await glm.account_for("retur.ongkir_pembayaran", r["charged_entity_id"] or None)
            if bawaan in await glm.control_accounts(r["charged_entity_id"] or None):
                raise ValueError(await _pesan_akun_bayar(r["charged_entity_id"], bawaan)
                                 + " (akun bawaan dari Pemetaan Akun 'Lawan ongkir bawaan')")
        if r["type"] == "replacement_shipping" and r["amount"] > 0:   # PP-15 (PG-368) — satu perjalanan satu catatan ongkir
            from services.ongkir_service import tolak_bila_pengganti_tercatat
            await tolak_bila_pengganti_tercatat(ret)
        r["pay_kas"] = {}
        if r["bearer"] == "company" and r["mode"] != "pickup" and r["amount"] > 0:   # PP-15 (PG-367)
            from services import kas_ongkir_retur
            r["pay_kas"] = await kas_ongkir_retur.rekening(r["charged_entity_id"], r["pay_account_code"], r["pay_account_id"],
                                                           round(r["amount"] + r["vat_amount"], 2), actor, ret)
        rows.append(r)
    doc = {"costs": rows, "customer_total": round(sum(r["amount"] for r in rows if r["bearer"] == "customer"), 2),
           "company_total": round(sum(r["amount"] for r in rows if r["bearer"] == "company"), 2),
           "vat_enabled": vat_on, "updated_by": actor.get("name", ""), "updated_at": now_iso()}
    from services import ongkir_retur_niat as jurnalnya
    return await jurnalnya.simpan(ret, doc, actor)
