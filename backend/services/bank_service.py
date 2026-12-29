"""Bank/Cash Accounts service (EPIC7-B) — multi-akun kas & bank + rekonsiliasi.

Koleksi kanonik: `bank_accounts` (master akun). Mutasi tetap memakai
`cash_transactions` (SSOT kas) dengan field opsional `account_id` yang
menautkan transaksi ke akun. Saldo akun = opening_balance + Σ(in) − Σ(out)
transaksi posted (non-void) milik akun tsb.

PK-21 (SL-10) — status "terekonsiliasi" punya SATU sumber: alokasi mutasi bank (`bank_recon_service`, field
`reconciled_amount`). Saldo terekonsiliasi & jumlah "belum dicocokkan" diturunkan dari angka itu
(`bank_recon_service.txn_reconciled`); tanda manual `reconciled` ya/tidak sudah dihapus (endpoint → 410).
"""
import re
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from db import db
from core_utils import new_id, now_iso, safe_doc, DEFAULT_ENTITY_ID
from services import atomic_claim as _saga, pegangan
from services.bank_recon_service import txn_reconciled

VALID_ACCOUNT_TYPES = {"bank", "cash"}
#: Aksi kunci di rekening selama jurnal saldo awalnya ditulis (`services/niat.PELANJUT_KUNCI`).
AKSI_SALDO_AWAL = "saldo_awal_rekening"
#: Jenis kas rekening. Kas & Bank 3 (C1) — `kas_kasir` jenis ketiga (rekening tunai uang pelanggan, akun 1-1105);
#: rekening lama tidak dikonversi.
CASH_TYPES = {"kas_kecil", "kas_besar", "kas_kasir"}
#: Dua jenis kas sebelum Kas & Bank 3 — dasar pengisian `cash_type` rekening lama (`backfill_cash_type`).
_JENIS_LAMA = ("kas_kecil", "kas_besar")

PESAN_JENIS_KAS = "Jenis kas harus kas kecil, kas kasir, atau kas besar."
PESAN_KASIR_TUNAI = "Kas kasir hanya untuk rekening kas tunai, bukan rekening bank."
PESAN_DANA_TETAP_NEGATIF = "Dana tetap tidak boleh negatif."
PESAN_DANA_TETAP_KAS_KECIL = "Dana tetap hanya untuk rekening kas kecil."
PESAN_LOKASI_JENIS = "Lokasi hanya untuk rekening kas kasir dan kas kecil."
PESAN_LOKASI_TIDAK_ADA = "Lokasi kerja yang dipilih tidak ditemukan."
#: Kas & Bank 3 (§7.8 butir 5) — jenis kas rekening yang boleh berlokasi kerja.
JENIS_BERLOKASI = ("kas_kasir", "kas_kecil")


def account_cash_type(acc: Dict[str, Any]) -> str:
    """G3 D4-CASH-01 — jenis kas TETAP dari master rekening (bukan dari transaksi aktif): `kas_besar`, `kas_kecil`, atau
    `kas_kasir` (Kas & Bank 3). Tanpa `cash_type` tersimpan → dari `account_type` seperti dulu (tunai = kas kecil)."""
    ct = acc.get("cash_type")
    if ct in CASH_TYPES:
        return ct
    return "kas_kecil" if acc.get("account_type") == "cash" else "kas_besar"


async def backfill_cash_type() -> int:
    """Isi `cash_type` rekening lama SEKALI (hanya yang belum punya): mayoritas jenis kas riwayat
    transaksinya (termasuk void), bila tak ada riwayat → dari `account_type`. Rekening lama hanya mengenal dua jenis
    kas lama (`_JENIS_LAMA`); kas kasir selalu dipilih eksplisit saat rekening dibuat."""
    n = 0
    async for acc in db.bank_accounts.find({"cash_type": {"$nin": list(CASH_TYPES)}}, {"_id": 0}):
        counts = {ct: await db.cash_transactions.count_documents({"account_id": acc["id"], "cash_type": ct})
                  for ct in _JENIS_LAMA}
        if counts["kas_kecil"] or counts["kas_besar"]:
            ct = "kas_kecil" if counts["kas_kecil"] > counts["kas_besar"] else "kas_besar"
            src = "backfill_history"
        else:
            ct, src = account_cash_type(acc), "backfill_account_type"
        # Temuan tangkapan A (putaran 1, Important 1): proses awal TIDAK menetapkan kas lama tanpa rekening
        # (penetapan hanya saat pengguna membuat / mengaktifkan / mengubah rekening). Bila jenis kas dari riwayat
        # membentuk rekening aktif kedua sejenis, `pesan_saldo_belum_pasti` menahan opname & isi ulang jenis itu
        # (kueri VPS butir 6).
        res = await db.bank_accounts.update_one(
            {"id": acc["id"], "cash_type": {"$nin": list(CASH_TYPES)}},
            {"$set": {"cash_type": ct, "cash_type_source": src}})
        n += res.modified_count
    return n


# ─── PM-T1 — atas nama, peruntukan, cara bayar yang dilayani, bawaan penerimaan per PT ────────────────────────────
#: Peruntukan rekening (urutan = urutan layar). Rekening lama dianggap boleh dipakai untuk semuanya (perilaku hari ini).
PERUNTUKAN = ("penerimaan_pelanggan", "pembayaran_pemasok", "gaji", "operasional")
BIDANG_PM = ("holder_name", "purposes", "payment_method_codes", "default_receiving_methods", "show_on_documents")


def _aktif(acc: Dict[str, Any]) -> bool:
    return acc.get("is_active") is not False and acc.get("status") != "inactive"


def _jenis(acc: Dict[str, Any]) -> str:
    return "cash" if acc.get("account_type") == "cash" else "bank"


def bidang_efektif(acc: Dict[str, Any], tunggal: bool = False) -> Dict[str, Any]:
    """Nilai lima field PM-T1 yang BERLAKU untuk rekening ini. Rekening lama (field belum ada) memakai nilai awal
    spesifikasi: empat peruntukan; cara bayar menurut jenisnya; bawaan penerimaan = cara bayar pertama jenisnya HANYA
    bila ia satu-satunya rekening aktif PT untuk jenisnya (`tunggal`); atas nama kosong; tidak tampil di dokumen."""
    from services.payment_method_service import kode_awal_rekening
    kode = kode_awal_rekening(_jenis(acc))
    return {
        "holder_name": acc.get("holder_name", ""),
        "purposes": list(acc["purposes"]) if "purposes" in acc else list(PERUNTUKAN),
        "payment_method_codes": list(acc["payment_method_codes"]) if "payment_method_codes" in acc else list(kode),
        "default_receiving_methods": (list(acc["default_receiving_methods"]) if "default_receiving_methods" in acc
                                      else (kode[:1] if tunggal and _aktif(acc) else [])),
        "show_on_documents": bool(acc.get("show_on_documents", False)),
    }


async def rekening_pt(entity_id: str) -> List[Dict[str, Any]]:
    """Semua rekening PT + `_efektif` (field PM-T1 yang berlaku). Ketunggalan dihitung per jenis di antara yang aktif."""
    accs = await db.bank_accounts.find({"entity_id": entity_id}, {"_id": 0}).sort("created_at", 1).to_list(500)
    hitung: Dict[str, int] = {}
    for a in accs:
        if _aktif(a):
            hitung[_jenis(a)] = hitung.get(_jenis(a), 0) + 1
    for a in accs:
        a["_efektif"] = bidang_efektif(a, tunggal=hitung.get(_jenis(a), 0) == 1)
    await _bawaan_tunai_kasir(entity_id, accs)
    return accs


async def _bawaan_tunai_kasir(entity_id: str, accs: List[Dict[str, Any]]) -> None:
    """Kas & Bank 3 (C1, keputusan pemilik: uang tunai pelanggan masuk kas kasir; ketetapan pengendali R4) — bawaan
    penerimaan TUNAI yang BERLAKU (`_efektif`, tidak ditulis) di PT yang punya rekening kas kasir aktif penerima:

    * bawaan tunai yang tersimpan di rekening BUKAN kas kasir tidak berlaku (juga yang ditulis isi awal PM-T1 saat kas
      kecil lama masih satu-satunya rekening tunai — mis. tepat sebelum rekening kasir pertama dibuat dari layar);
    * tepat satu kas kasir penerima cara bayar itu → kasir itu bawaannya;
    * dua kas kasir penerima atau lebih → bawaan tersimpan di salah satu kasir berlaku, selain itu tanpa bawaan (kasir
      memilih rekening).
    PT tanpa kas kasir aktif: tidak berubah sama sekali."""
    kasir = [a for a in accs if _aktif(a) and account_cash_type(a) == "kas_kasir"]
    if not kasir:
        return
    from services import payment_method_service as pms
    for kode in sorted({k for a in kasir for k in a["_efektif"]["payment_method_codes"]}):
        if not await pms.is_cash(entity_id, kode):
            continue
        penerima = [a for a in kasir if "penerimaan_pelanggan" in a["_efektif"]["purposes"]
                    and kode in a["_efektif"]["payment_method_codes"]]
        if not penerima:
            continue
        for a in accs:
            e = a["_efektif"]
            if account_cash_type(a) != "kas_kasir" and kode in e["default_receiving_methods"]:
                e["default_receiving_methods"] = [m for m in e["default_receiving_methods"] if m != kode]
        if len(penerima) == 1 and kode not in penerima[0]["_efektif"]["default_receiving_methods"]:
            penerima[0]["_efektif"]["default_receiving_methods"].append(kode)


async def isi_awal_bidang_rekening(tulis: bool = False, entity_id: str = "") -> Dict[str, Any]:
    """PM-T1 — pengisian awal field baru rekening LAMA (idempoten). Hanya field yang BELUM ada yang diisi (syarat
    `$exists: False`), dengan nilai `bidang_efektif`. `tulis=False` (bawaan) = lapor saja.

    Bawaan penerimaan yang akan berbenturan dengan rekening lain PT itu (yang sudah bawaan untuk cara bayar yang sama)
    diisi `[]` — satu bawaan per (PT, cara bayar), dijaga indeks unik `uq_default_receiving`."""
    q: Dict[str, Any] = {"$or": [{f: {"$exists": False}} for f in BIDANG_PM]}
    if entity_id:
        q["entity_id"] = entity_id
    pts = sorted({a.get("entity_id") or "" async for a in db.bank_accounts.find(q, {"_id": 0, "entity_id": 1})})
    rincian: List[Dict[str, Any]] = []
    diubah = 0
    for eid in pts:
        accs = await rekening_pt(eid)
        terpakai = {m for a in accs if "default_receiving_methods" in a for m in a["default_receiving_methods"]}
        for a in accs:
            hilang = [f for f in BIDANG_PM if f not in a]
            if not hilang:
                continue
            isi = {f: a["_efektif"][f] for f in hilang}
            if "default_receiving_methods" in isi:
                isi["default_receiving_methods"] = [m for m in isi["default_receiving_methods"] if m not in terpakai]
                terpakai |= set(isi["default_receiving_methods"])
            rincian.append({"entity_id": eid, "account_id": a["id"], "name": a.get("name", ""), "isi": isi})
            if tulis:
                res = await db.bank_accounts.update_one(
                    {"id": a["id"], **{f: {"$exists": False} for f in hilang}}, {"$set": isi})
                diubah += res.modified_count
    return {"mode": "tulis" if tulis else "lapor", "diperiksa": len(rincian),
            "diubah": diubah if tulis else 0, "rincian": rincian}


def _posted(txn: Dict[str, Any]) -> bool:
    return txn.get("status") != "void"


async def _rekening_aktif_jenis(entity_id: str, cash_type: str) -> List[str]:
    """Id rekening AKTIF PT `entity_id` berjenis kas `cash_type` (urutan tersimpan)."""
    if not entity_id or cash_type not in CASH_TYPES:
        return []
    # PM-T1 — rekening dinonaktifkan lewat `is_active: False` (field `status` tidak pernah diisi layar ini).
    accs = [a async for a in db.bank_accounts.find({"entity_id": entity_id, "is_active": {"$ne": False},
                                                    "status": {"$ne": "inactive"}},
                                                    {"_id": 0, "id": 1, "cash_type": 1, "account_type": 1})]
    return [a["id"] for a in accs if account_cash_type(a) == cash_type]


async def sole_account_id(entity_id: str, cash_type: str) -> str:
    """Rekening SATU-SATUNYA milik PT untuk jenis kas ini (kas kecil / kas kasir / kas besar-bank), atau "" bila 0 /
    lebih dari 1."""
    ids = await _rekening_aktif_jenis(entity_id, cash_type)
    return ids[0] if len(ids) == 1 else ""


# ─── Kas & Bank 3 — temuan tangkapan A (ketetapan pengendali R7): kas lama tanpa rekening tidak bergeser ──────────────
#: Label jenis kas di kalimat penetapan / saldo belum pasti.
LABEL_JENIS_KAS = {"kas_kecil": "kas kecil", "kas_kasir": "kas kasir", "kas_besar": "kas besar"}
#: Kas tanpa rekening: `account_id` tidak ada, None, atau kosong. SATU ejaan untuk saldo rekening tunggal (`_txns_for`),
#: penetapan, penjelas selisih posisi (`unlinked_transactions`), dan pindah saldo (`cash_account_cutover_service`).
TANPA_REKENING = ({"account_id": {"$exists": False}}, {"account_id": {"$in": [None, ""]}})
#: Pelaku penetapan bila pemanggil tidak memberi aktor (pemanggil layanan langsung).
AKTOR_SISTEM = {"id": "system", "name": "Sistem"}


def saring_kas_tanpa_rekening(entity_id: str, cash_type: str) -> Dict[str, Any]:
    """Saringan kas tidak-batal tanpa rekening milik PT `entity_id` berjenis kas `cash_type` — kas yang ikut saldo
    rekening tunggal jenis itu (`_txns_for`) dan yang ditetapkan `tetapkan_kas_tanpa_rekening` (harus sama persis)."""
    return {"entity_id": entity_id, "cash_type": cash_type, "status": {"$ne": "void"}, "$or": list(TANPA_REKENING)}


async def kas_tanpa_rekening(entity_id: str, cash_type: str) -> List[Dict[str, Any]]:
    """Kas tidak-batal tanpa rekening milik PT `entity_id` berjenis kas `cash_type` — kas lama sebelum PK-20 (kas manual
    lama, kwitansi, refund); kas baru selalu ber-rekening (`cash_ledger.periksa_rekening`)."""
    if not entity_id or cash_type not in CASH_TYPES:
        return []
    return [t async for t in db.cash_transactions.find(
        saring_kas_tanpa_rekening(entity_id, cash_type),
        {"_id": 0, "id": 1, "amount": 1, "direction": 1, "created_at": 1, "gl_posted": 1})]


def _bersih(rows: List[Dict[str, Any]]) -> float:
    """Σ masuk − Σ keluar (dihitung dalam sen)."""
    from core_utils import from_cents, to_cents
    return from_cents(sum(to_cents(t.get("amount")) * (1 if t.get("direction") == "in" else -1) for t in rows))


def _frasa_bersih(nilai: float) -> str:
    """Kalimat awam nilai bersih: "bersih Rp 7.750.000"; negatif → "bersih keluar Rp 300.000" (bukan "-Rp")."""
    from core_utils import rupiah
    return f"bersih keluar {rupiah(-nilai)}" if nilai < 0 else f"bersih {rupiah(nilai)}"


async def _pembalik_tetap(entity_id: str, rows: List[Dict[str, Any]]) -> tuple:
    """Pisahkan kas yang AMAN diberi rekening — pembatalannya membuat jurnal pembalik ke akun yang sama dengan sebelum
    diberi rekening — dari yang tidak. PT mode lama: semuanya aman (pembalik = baris jurnal asal tertukar, akun kas
    jurnal kas tanpa jurnal = akun jenis kas lama, `gl_service.akun_kas`). PT mode akun per rekening
    (`cash_account_mode`): kas yang tercatat SEBELUM PT menyala dialihkan pembaliknya ke sub-akun rekening oleh
    `gl_service.baris_kas_rekening` begitu ber-rekening (padahal saldonya tidak ikut pindah saldo — kas "tetap" di akun
    lama), dan kas tanpa jurnal akan dijurnal ke sub-akun saat dibatalkan (`cash_ledger.ensure_posted`); keduanya tidak
    diberi rekening. → (aman, tertinggal)."""
    from services import cash_account_mode as _mode
    sejak = await _mode.aktif_sejak(entity_id)
    if not sejak:
        return rows, []
    pasca = [t for t in rows if (t.get("created_at") or "") >= sejak]
    cari = [t["id"] for t in pasca if t.get("gl_posted") is not True]
    berjurnal = {j["source_id"] async for j in db.journal_entries.find(
        {"source_type": "cash_transaction", "source_id": {"$in": cari}, "status": {"$ne": "void"},
         "created_at": {"$gte": sejak}}, {"_id": 0, "source_id": 1})} if cari else set()
    aman_ids = {t["id"] for t in pasca if t.get("gl_posted") is True or t["id"] in berjurnal}
    return [t for t in rows if t["id"] in aman_ids], [t for t in rows if t["id"] not in aman_ids]


async def tetapkan_kas_tanpa_rekening(entity_id: str, cash_type: str, actor: Optional[Dict[str, Any]], *,
                                      rekening_baru: str, peristiwa: str = "dibuat") -> Dict[str, Any]:
    """Penetapan kas lama — dipanggil SEBELUM sebuah rekening menjadi rekening aktif KEDUA berjenis kas `cash_type` di PT
    `entity_id` karena tindakan pengguna (rekening dibuat — langsung / lewat persetujuan dua orang; diaktifkan kembali;
    jenis kasnya diubah). Tidak pernah dari proses awal (`backfill_cash_type`). Selama PT punya tepat satu rekening aktif
    R jenis itu, kas tidak-batal tanpa rekening jenis itu ikut saldo R (`_txns_for`); begitu rekening kedua aktif, kas
    itu tidak ikut rekening mana pun dan kartu R bergeser.
    Maka kas itu ditetapkan ke R: hanya `account_id` + jejak `rekening_ditetapkan` ({id, pada, oleh, oleh_id, alasan}).
    TANPA jurnal, nominal/tanggal/status/kode akun tetap — saldo R, buku besar, dan pembatalan kas itu sama dengan
    sebelumnya (kecuali kas yang tidak aman di PT mode akun per rekening — `_pembalik_tetap` — yang dibiarkan; keadaan
    ambigu sesudahnya menahan opname & isi ulang: `pesan_saldo_belum_pasti`).

    Idempoten & aman dua pembuatan berbalapan: tulisan bersyarat `account_id` masih kosong, keduanya menetapkan ke R yang
    sama (pembuatan yang membaca dua rekening aktif tidak menulis apa pun). `peristiwa` = "dibuat" | "diaktifkan kembali"
    | "terbentuk karena jenis kasnya diubah" | ….

    → `{jumlah, bersih, account_id, rekening_nama, alasan, tertinggal: {jumlah, bersih}}`; jumlah 0 = tanpa tulisan."""
    kosong = {"jumlah": 0, "bersih": 0.0, "account_id": "", "rekening_nama": "", "alasan": "",
              "tertinggal": {"jumlah": 0, "bersih": 0.0}}
    sole = await sole_account_id(entity_id, cash_type)
    if not sole:
        return kosong
    rows = await kas_tanpa_rekening(entity_id, cash_type)
    if not rows:
        return {**kosong, "account_id": sole}
    aman, tinggal = await _pembalik_tetap(entity_id, rows)
    acc = await db.bank_accounts.find_one({"id": sole}, {"_id": 0, "name": 1}) or {}
    nama = acc.get("name") or sole
    jenis = LABEL_JENIS_KAS.get(cash_type, cash_type)
    alasan = f"Rekening {jenis} kedua {rekening_baru} {peristiwa} — kas lama tanpa rekening tetap di {nama}"
    oleh = actor or AKTOR_SISTEM
    jejak = {"id": new_id("tkr"), "pada": now_iso(), "oleh": oleh.get("name") or "", "oleh_id": oleh.get("id") or "",
             "alasan": alasan}
    if aman:
        await db.cash_transactions.update_many(
            {**saring_kas_tanpa_rekening(entity_id, cash_type), "id": {"$in": [t["id"] for t in aman]}},
            {"$set": {"account_id": sole, "rekening_ditetapkan": jejak, "updated_at": now_iso()}})
    # Yang benar-benar ditulis panggilan INI (pembuatan bersamaan yang kalah menulis 0).
    ditulis = [t async for t in db.cash_transactions.find(
        {"entity_id": entity_id, "account_id": sole, "rekening_ditetapkan.id": jejak["id"]},
        {"_id": 0, "id": 1, "amount": 1, "direction": 1})]
    out = {"jumlah": len(ditulis), "bersih": _bersih(ditulis), "account_id": sole, "rekening_nama": nama,
           "alasan": alasan, "tertinggal": {"jumlah": len(tinggal), "bersih": _bersih(tinggal)}}
    if ditulis or tinggal:
        from dependencies import audit
        await audit(oleh.get("name") or "", "kas_lama_rekening_ditetapkan", "bank_account", sole,
                    {"jumlah": out["jumlah"], "bersih": out["bersih"], "kas_ids": sorted(t["id"] for t in ditulis),
                     "tertinggal_ids": sorted(t["id"] for t in tinggal), "cash_type": cash_type,
                     "rekening_baru": rekening_baru, "alasan": alasan}, scope_entity_id=entity_id)
    return out


async def _nama_pt_kas(entity_id: str) -> str:
    from services.cash_ledger import _nama_pt
    return await _nama_pt(entity_id)


async def jawaban_penetapan(hasil: Dict[str, Any], entity_id: str, cash_type: str) -> Dict[str, Any]:
    """Bidang jawaban API pembuatan/perubahan rekening yang memicu penetapan: `kas_lama_ditetapkan` {jumlah, bersih,
    rekening_id, rekening_nama, pesan} dan (PT mode akun per rekening) `kas_lama_tertinggal` {jumlah, bersih, pesan}.
    Kosong bila tidak ada yang ditetapkan / tertinggal."""
    out: Dict[str, Any] = {}
    nama = hasil.get("rekening_nama") or ""
    if hasil.get("jumlah"):
        out["kas_lama_ditetapkan"] = {
            "jumlah": hasil["jumlah"], "bersih": hasil["bersih"], "rekening_id": hasil["account_id"],
            "rekening_nama": nama,
            "pesan": (f"{hasil['jumlah']} kas lama tanpa rekening ({_frasa_bersih(hasil['bersih'])}) ditetapkan ke "
                      f"{nama} supaya saldonya tidak bergeser.")}
    t = hasil.get("tertinggal") or {}
    if t.get("jumlah"):
        pt = await _nama_pt_kas(entity_id)
        out["kas_lama_tertinggal"] = {
            "jumlah": t["jumlah"], "bersih": t["bersih"],
            "pesan": (f"{t['jumlah']} kas lama tanpa rekening ({_frasa_bersih(t['bersih'])}) tidak bisa ditetapkan "
                      f"otomatis ke {nama}: {pt} sudah memakai akun buku besar per rekening, sedangkan jurnal kas itu "
                      f"milik akun kas lama. Opname dan isi ulang rekening {LABEL_JENIS_KAS.get(cash_type, cash_type)} "
                      f"{pt} ditahan sampai admin menetapkan rekening kas lama itu.")}
    return out


async def pesan_saldo_belum_pasti(entity_id: str, cash_type: str) -> str:
    """Keadaan ambigu yang sudah terlanjur (data sebelum penetapan kas lama): PT punya ≥ 2 rekening aktif jenis kas
    `cash_type` DAN kas tidak-batal tanpa rekening jenis itu — kas itu tidak ikut rekening mana pun, jadi saldo buku
    rekening jenis itu belum pasti. → kalimat penolakan (opname `cash_count_service.buat`, isi ulang dana tetap
    `petty_float_service`), atau "" bila pasti. Tidak ada perbaikan otomatis (pemilik memutuskan)."""
    ids = await _rekening_aktif_jenis(entity_id, cash_type)
    if len(ids) < 2:
        return ""
    rows = await kas_tanpa_rekening(entity_id, cash_type)
    if not rows:
        return ""
    jenis = LABEL_JENIS_KAS.get(cash_type, cash_type)
    return (f"Saldo buku rekening {jenis} {await _nama_pt_kas(entity_id)} belum pasti: {len(rows)} kas lama tanpa "
            f"rekening ({_frasa_bersih(_bersih(rows))}) tidak ikut rekening mana pun karena PT punya {len(ids)} "
            f"rekening {jenis}. Minta admin menetapkan rekening kas lama itu dulu.")


# ─── G4-B T4 (keputusan pemilik B5, 29 Nov) — layar penetapan kas lama: Finance memilih rekeningnya per PT ────────────
#: Urutan jenis kas di layar penetapan (sama dengan hitungan pindah saldo `cash_account_cutover_service._hitung`).
URUTAN_JENIS_KAS = ("kas_besar", "kas_kecil", "kas_kasir")


class KasLamaError(Exception):
    """Penolakan penetapan kas lama (kalimat siap tampil); `status_code` = kode jawaban router."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code, self.detail = status_code, detail


def _frasa_tertahan(entity_nama: str, tinggal: List[Dict[str, Any]]) -> str:
    """Kalimat kas lama yang TIDAK bisa ditetapkan tanpa jurnal (PT ber-akun per rekening, kas pra-penanda) — H4: jurnal
    pindah akun tidak disebut keputusan B5, jadi diputus akuntan, bukan layar ini."""
    return (f"{len(tinggal)} kas lama tanpa rekening ({_frasa_bersih(_bersih(tinggal))}) tercatat sebelum {entity_nama} "
            "memakai akun buku besar per rekening: jurnalnya milik akun kas lama, jadi tidak bisa ditetapkan di sini "
            "tanpa jurnal pindah akun. Minta akuntan memutuskan jurnal pindah akunnya.")


async def kas_lama_ambigu(entity_id: str) -> List[Dict[str, Any]]:
    """B5 — keadaan ambigu PT `entity_id` per jenis kas: ≥ 2 rekening aktif jenis itu DAN kas tidak-batal tanpa rekening
    jenis itu (keadaan yang menahan opname & isi ulang, `pesan_saldo_belum_pasti`). Tanpa tulisan.

    → `[{cash_type, label, jumlah, bersih, rekening: [{id, name}], dapat_ditetapkan: {jumlah, bersih},
    tertahan: {jumlah, bersih}, alasan_tertahan, pesan_tertahan}]` — `dapat_ditetapkan` = kas yang aman diberi
    rekening tanpa jurnal (aturan `_pembalik_tetap`, sama dengan penetapan otomatis); `tertahan` = sisanya (PT ber-akun
    per rekening); `pesan_tertahan` = kalimat penahan opname/isi ulang yang sedang berlaku."""
    out: List[Dict[str, Any]] = []
    if not entity_id or entity_id == "all":
        return out
    nama_pt = ""
    for ct in URUTAN_JENIS_KAS:
        ids = await _rekening_aktif_jenis(entity_id, ct)
        if len(ids) < 2:
            continue
        rows = await kas_tanpa_rekening(entity_id, ct)
        if not rows:
            continue
        nama_pt = nama_pt or await _nama_pt_kas(entity_id)
        aman, tinggal = await _pembalik_tetap(entity_id, rows)
        nama = {a["id"]: a.get("name") or a["id"] async for a in db.bank_accounts.find(
            {"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1})}
        out.append({"cash_type": ct, "label": LABEL_JENIS_KAS.get(ct, ct), "jumlah": len(rows),
                    "bersih": _bersih(rows), "rekening": [{"id": i, "name": nama.get(i, i)} for i in ids],
                    "dapat_ditetapkan": {"jumlah": len(aman), "bersih": _bersih(aman)},
                    "tertahan": {"jumlah": len(tinggal), "bersih": _bersih(tinggal)},
                    "alasan_tertahan": _frasa_tertahan(nama_pt, tinggal) if tinggal else "",
                    "pesan_tertahan": await pesan_saldo_belum_pasti(entity_id, ct)})
    return out


async def tetapkan_kas_lama_pilihan(entity_id: str, cash_type: str, account_id: str, actor: Dict[str, Any], *,
                                    catatan: str = "") -> Dict[str, Any]:
    """B5 — kas lama tanpa rekening jenis `cash_type` di PT `entity_id` (keadaan ambigu) ditetapkan ke rekening PILIHAN
    Finance `account_id`: hanya `account_id` + jejak `rekening_ditetapkan` ({id, pada, oleh, oleh_id, alasan}), TANPA
    jurnal — nominal/tanggal/status/kode akun tetap, buku besar tidak berubah, saldo buku rekening terpilih bertambah
    bersih kas itu; opname & isi ulang jenis itu terbuka lagi bila tidak ada yang tertinggal. Hanya kas yang aman
    (`_pembalik_tetap`, aturan penetapan otomatis); sisanya dilaporkan `tertahan` (H4).

    Rekening wajib milik PT itu, aktif, dan berjenis kas `cash_type` (400). Tidak ambigu / tidak ada yang bisa ditetapkan →
    409. Tulisan bersyarat `account_id` masih kosong: panggilan bersamaan tidak menetapkan kas yang sama dua kali.
    → `{jumlah, bersih, account_id, rekening_nama, tertahan: {jumlah, bersih}, pesan}`."""
    if cash_type not in CASH_TYPES:
        raise KasLamaError(400, "Jenis kas tidak dikenal.")
    acc = await db.bank_accounts.find_one({"id": account_id or ""}, {"_id": 0})
    jenis = LABEL_JENIS_KAS.get(cash_type, cash_type)
    if not acc or (acc.get("entity_id") or "") != entity_id:
        raise KasLamaError(400, "Rekening bukan milik PT ini.")
    if not _aktif(acc):
        raise KasLamaError(400, "Rekening ini sudah tidak aktif.")
    if account_cash_type(acc) != cash_type:
        raise KasLamaError(400, f"Rekening ini bukan rekening {jenis}.")
    nama_pt = await _nama_pt_kas(entity_id)
    if len(await _rekening_aktif_jenis(entity_id, cash_type)) < 2:
        raise KasLamaError(409, f"{nama_pt} hanya punya satu rekening {jenis} aktif — kas lama tanpa rekening sudah ikut "
                                "rekening itu.")
    rows = await kas_tanpa_rekening(entity_id, cash_type)
    if not rows:
        raise KasLamaError(409, f"Tidak ada kas lama tanpa rekening {jenis} di {nama_pt}.")
    aman, tinggal = await _pembalik_tetap(entity_id, rows)
    if not aman:
        raise KasLamaError(409, _frasa_tertahan(nama_pt, tinggal))
    nama = acc.get("name") or account_id
    catat = str(catatan or "").strip()[:300]
    oleh = actor or AKTOR_SISTEM
    jejak = {"id": new_id("tkr"), "pada": now_iso(), "oleh": oleh.get("name") or "", "oleh_id": oleh.get("id") or "",
             "alasan": f"Ditetapkan lewat layar penetapan kas lama ke {nama}" + (f": {catat}" if catat else "")}
    await db.cash_transactions.update_many(
        {**saring_kas_tanpa_rekening(entity_id, cash_type), "id": {"$in": [t["id"] for t in aman]}},
        {"$set": {"account_id": account_id, "rekening_ditetapkan": jejak, "updated_at": now_iso()}})
    ditulis = [t async for t in db.cash_transactions.find(
        {"entity_id": entity_id, "account_id": account_id, "rekening_ditetapkan.id": jejak["id"]},
        {"_id": 0, "id": 1, "amount": 1, "direction": 1})]
    if not ditulis:   # kalah balapan: panggilan lain menetapkan kas yang sama lebih dulu
        raise KasLamaError(409, f"Tidak ada kas lama tanpa rekening {jenis} di {nama_pt}.")
    out = {"jumlah": len(ditulis), "bersih": _bersih(ditulis), "account_id": account_id, "rekening_nama": nama,
           "tertahan": {"jumlah": len(tinggal), "bersih": _bersih(tinggal)},
           "pesan": (f"{len(ditulis)} kas lama tanpa rekening ({_frasa_bersih(_bersih(ditulis))}) ditetapkan ke {nama}."
                     + (f" {_frasa_tertahan(nama_pt, tinggal)}" if tinggal else ""))}
    from dependencies import audit
    await audit(oleh.get("name") or "", "kas_lama_rekening_ditetapkan", "bank_account", account_id,
                {"jumlah": out["jumlah"], "bersih": out["bersih"], "kas_ids": sorted(t["id"] for t in ditulis),
                 "tertinggal_ids": sorted(t["id"] for t in tinggal), "cash_type": cash_type, "pilihan": True,
                 "alasan": jejak["alasan"]}, scope_entity_id=entity_id)
    return out


async def _saring_buku(account_id: str) -> Dict[str, Any]:
    """Saringan buku kas satu rekening, tanpa statusnya. Dipakai saldo (`_txns_for`) dan baris kas batalnya."""
    acc = await db.bank_accounts.find_one({"id": account_id}, {"_id": 0, "id": 1, "entity_id": 1, "cash_type": 1,
                                                                "account_type": 1}) or {}
    ct = account_cash_type(acc) if acc else ""
    if acc and await sole_account_id(acc.get("entity_id") or "", ct) == account_id:
        # Saringan kas tanpa rekening = saringan penetapan (`saring_kas_tanpa_rekening`) — tidak boleh menyimpang.
        return {"$or": [{"account_id": account_id}, saring_kas_tanpa_rekening(acc.get("entity_id") or "", ct)]}
    return {"account_id": account_id}


async def _txns_for(account_id: str) -> List[Dict[str, Any]]:
    """Mutasi rekening. UAT 24 Okt (audit UI 060↔061) — transaksi kas TANPA rekening (kas manual lama, kwitansi,
    refund) dulu tidak masuk saldo rekening mana pun sehingga saldo rekening ≠ ringkasan kas. Bila rekening ini
    satu-satunya rekening PT untuk jenis kasnya, transaksi tanpa rekening milik PT & jenis kas itu ikut dihitung."""
    q = {**await _saring_buku(account_id), "status": {"$ne": "void"}}
    return await db.cash_transactions.find(q, {"_id": 0}).sort("txn_date", -1).to_list(None)   # W2-021 — SELURUH mutasi


def _balance(opening: float, txns: List[Dict[str, Any]], reconciled_only: bool = False) -> float:
    bal = float(opening or 0)
    for t in txns:
        if reconciled_only and not txn_reconciled(t):   # PK-21 — dari angka pencocokan, bukan tanda tersimpan
            continue
        amt = float(t.get("amount", 0) or 0)
        bal += amt if t.get("direction") == "in" else -amt
    return round(bal, 2)


def _enrich(acc: Dict[str, Any], txns: List[Dict[str, Any]]) -> Dict[str, Any]:
    opening = float(acc.get("opening_balance", 0) or 0)
    inflow = round(sum(float(t.get("amount", 0) or 0) for t in txns if t.get("direction") == "in"), 2)
    outflow = round(sum(float(t.get("amount", 0) or 0) for t in txns if t.get("direction") == "out"), 2)
    reconciled = sum(1 for t in txns if txn_reconciled(t))   # PK-21
    return {
        **_tanpa_kunci(acc),
        "balance": _balance(opening, txns),
        "reconciled_balance": _balance(opening, txns, reconciled_only=True),
        "inflow": inflow,
        "outflow": outflow,
        "txn_count": len(txns),
        "unreconciled_count": len(txns) - reconciled,
    }


def _tanpa_kunci(acc: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in acc.items() if k != "saga_lock"}


async def list_accounts(entity_id: Optional[str] = None,
                        scope: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    q: Dict[str, Any] = dict(scope) if scope is not None else {}
    if scope is None and entity_id and entity_id != "all":
        q["entity_id"] = entity_id
    accounts = await db.bank_accounts.find(q, {"_id": 0}).sort("created_at", 1).to_list(500)
    efektif: Dict[str, Dict[str, Any]] = {}   # PM-T1 — field atas nama/peruntukan/cara bayar yang BERLAKU
    for eid in sorted({a.get("entity_id") or "" for a in accounts}):
        for a in await rekening_pt(eid):
            efektif[a["id"]] = a["_efektif"]
    akun = await _akun_buku_besar(accounts)
    kas = await _bidang_kas(accounts)
    out = []
    for acc in accounts:
        txns = await _txns_for(acc["id"])
        out.append({**_enrich(acc, txns), **efektif.get(acc["id"], bidang_efektif(acc)), **akun(acc),
                    **await kas(acc, txns)})
    return out


# ─── Kas & Bank 3 (Tugas 1) — jenis kas terkunci, dana tetap & lokasi rekening, jarak opname ───────────────────────
async def _bidang_kas(accounts: List[Dict[str, Any]]):
    """Kolom layar Rekening (Kas & Bank 3): `dana_tetap` (0 = tidak memakai dana tetap; rekening lama tanpa bidang = 0),
    `location_id` + `location_name` (lokasi kerja `warehouse_sites`), `jenis_kas_terkunci` (jenis kas tidak bisa
    diubah lagi — `alasan_jenis_kas_terkunci`). Dokumen rekening lama tidak ditulis."""
    ids = sorted({a.get("location_id") for a in accounts if a.get("location_id")})
    nama = {s["id"]: s.get("name") or "" async for s in db.warehouse_sites.find({"id": {"$in": ids}},
                                                                                 {"_id": 0, "id": 1, "name": 1})}

    async def bidang(acc: Dict[str, Any], txns: List[Dict[str, Any]]) -> Dict[str, Any]:
        lokasi = acc.get("location_id") or ""
        return {"dana_tetap": round(float(acc.get("dana_tetap") or 0), 2), "location_id": lokasi,
                "location_name": nama.get(lokasi, ""),
                "jenis_kas_terkunci": bool(await alasan_jenis_kas_terkunci(acc, txns))}
    return bidang


async def punya_kas(acc: Dict[str, Any], txns: Optional[List[Dict[str, Any]]] = None) -> bool:
    """Rekening sudah punya transaksi kas: saldo awal (terjurnal), dokumen kas ber-`account_id` rekening ini (termasuk
    yang dibatalkan — jurnal dan pembaliknya tetap di akun jenis kas lama), atau kas tanpa rekening yang ikut buku kas
    rekening tunggal jenisnya (`_txns_for`). `txns` = hasil `_txns_for` yang sudah dibaca pemanggil (hemat kueri)."""
    if abs(float(acc.get("opening_balance") or 0)) > 0.005 or acc.get("opening_je_id"):
        return True
    if await db.cash_transactions.find_one({"account_id": acc.get("id") or "__none__"}, {"_id": 0, "id": 1}):
        return True
    return bool(txns if txns is not None else await _txns_for(acc.get("id") or ""))


async def alasan_jenis_kas_terkunci(acc: Dict[str, Any], txns: Optional[List[Dict[str, Any]]] = None) -> str:
    """Kas & Bank 3 (spesifikasi §5.1) — kalimat alasan jenis kas rekening tidak bisa diubah; "" = boleh diubah.

    * Akun buku besar rekening sudah ada (PT mode per rekening): sub-akunnya dibuat di bawah induk jenis kas itu
      (`cash_account_mode.INDUK`) dan kodenya tidak pernah berubah — mengganti jenis membuat akun di induk yang salah.
    * Rekening sudah punya transaksi kas (`punya_kas`): jurnal lamanya ada di akun jenis kas lama — mengganti jenis
      membuat buku kas rekening ≠ buku besar. Saldo dipindah lewat Pindah Dana ke rekening baru."""
    nama = acc.get("name") or ""
    kode = acc.get("gl_account_code") or ""
    if kode:
        return (f"Jenis kas rekening {nama} tidak bisa diubah karena akun buku besarnya ({kode}) dibuat untuk jenis "
                f"kas itu. Nonaktifkan rekening ini lalu buat rekening baru dengan jenis kas yang benar.")
    if await punya_kas(acc, txns):
        return (f"Jenis kas rekening {nama} tidak bisa diubah karena rekening ini sudah punya transaksi kas. "
                f"Pindahkan saldonya lewat Pindah Dana ke rekening baru dengan jenis kas yang benar.")
    return ""


async def periksa_bidang_kas(acc: Dict[str, Any]) -> Dict[str, Any]:
    """Kas & Bank 3 — PERIKSA (tanpa tulisan) jenis kas, dana tetap, dan lokasi rekening `acc` (nilai SESUDAH perubahan,
    digabung dengan isi rekening). → `{cash_type, dana_tetap, location_id}` bersih. Gagal → `ValueError` berkalimat.

    * `cash_type` ∈ `CASH_TYPES`; kosong = dari `account_type` (seperti dulu). Kas kasir hanya untuk rekening tunai.
    * `dana_tetap` ≥ 0; > 0 hanya untuk rekening kas kecil (0 = tidak memakai dana tetap).
    * `location_id` opsional: lokasi kerja yang ada (`warehouse_sites`), hanya untuk kas kasir & kas kecil; satu
      rekening kas kecil aktif per lokasi per PT."""
    ct = (acc.get("cash_type") or "").strip()
    if ct and ct not in CASH_TYPES:
        raise ValueError(PESAN_JENIS_KAS)
    ct = ct or account_cash_type({"account_type": acc.get("account_type")})
    if ct == "kas_kasir" and acc.get("account_type") != "cash":
        raise ValueError(PESAN_KASIR_TUNAI)
    try:
        dana = round(float(acc.get("dana_tetap") or 0), 2)
    except (TypeError, ValueError):
        raise ValueError(PESAN_DANA_TETAP_NEGATIF)
    if dana < 0:
        raise ValueError(PESAN_DANA_TETAP_NEGATIF)
    if dana > 0 and ct != "kas_kecil":
        raise ValueError(PESAN_DANA_TETAP_KAS_KECIL)
    lokasi = str(acc.get("location_id") or "").strip()
    if lokasi:
        if ct not in JENIS_BERLOKASI:
            raise ValueError(PESAN_LOKASI_JENIS)
        site = await db.warehouse_sites.find_one({"id": lokasi}, {"_id": 0, "name": 1})
        if not site:
            raise ValueError(PESAN_LOKASI_TIDAK_ADA)
        if ct == "kas_kecil" and _aktif(acc):
            eid = acc.get("entity_id") or ""
            async for lain in db.bank_accounts.find({"entity_id": eid, "location_id": lokasi,
                                                     "id": {"$ne": acc.get("id") or ""}}, {"_id": 0}):
                if _aktif(lain) and account_cash_type(lain) == "kas_kecil":
                    from services.cash_ledger import _nama_pt
                    raise ValueError(f"Lokasi {site.get('name') or lokasi} sudah punya rekening kas kecil "
                                     f"{lain.get('name', '')} di {await _nama_pt(eid)}. Satu lokasi hanya untuk satu "
                                     f"rekening kas kecil.")
    return {"cash_type": ct, "dana_tetap": dana, "location_id": lokasi}


#: Kas & Bank 3 (C3) — pengaturan jarak opname per jenis kas rekening tunai (`config_catalog_bank.py`).
KUNCI_OPNAME_HARI = {"kas_kasir": "kas.opname_kasir_hari", "kas_kecil": "kas.opname_kas_kecil_hari",
                     "kas_besar": "kas.opname_kas_besar_hari"}


async def hari_opname(entity_id: str, cash_type: str, location_id: str = "") -> int:
    """Kas & Bank 3 — jarak opname (hari) rekening berjenis kas `cash_type` di PT `entity_id`: rekening tunai yang
    opname terakhirnya lebih lama dari ini = jatuh tempo (pengingat Meja Keuangan). Jenis tak dikenal → `KeyError`.
    G3-B (4e) — `location_id` = lokasi rekening (kas kasir/kecil): nilai lokasi menimpa nilai PT menimpa grup."""
    from services.config_resolver import value_of
    return int(await value_of(KUNCI_OPNAME_HARI[cash_type], {"entity_id": entity_id, "location_id": location_id}))


async def _akun_buku_besar(accounts: List[Dict[str, Any]]):
    """Kas & Bank 1 (Tugas 6, layar Rekening) — kolom "Akun buku besar" (kode + nama akun bagan PT) dan penanda PT
    yang belum memakai akun per rekening. → fungsi rekening → `{gl_account_name, akun_per_rekening_aktif,
    akun_per_rekening_sejak}`. Kode akun tetap dari `gl_account_code` rekening (hanya-baca)."""
    from services import cash_account_mode as _mode
    sejak = {eid: await _mode.aktif_sejak(eid) for eid in sorted({a.get("entity_id") or "" for a in accounts})}
    pasang = sorted({(a.get("entity_id") or "", a["gl_account_code"]) for a in accounts if a.get("gl_account_code")})
    nama: Dict[tuple, str] = {}
    if pasang:
        async for g in db.gl_accounts.find({"$or": [{"entity_id": e, "code": c} for e, c in pasang]},
                                           {"_id": 0, "entity_id": 1, "code": 1, "name": 1}):
            nama[(g.get("entity_id") or "", g.get("code") or "")] = g.get("name") or ""

    def bidang(acc: Dict[str, Any]) -> Dict[str, Any]:
        eid = acc.get("entity_id") or ""
        return {"gl_account_name": nama.get((eid, acc.get("gl_account_code") or ""), ""),
                "akun_per_rekening_aktif": bool(sejak.get(eid)), "akun_per_rekening_sejak": sejak.get(eid) or ""}
    return bidang


async def unlinked_transactions(entity_ids: List[str]) -> Dict[str, Any]:
    """Transaksi kas (non-void) yang TIDAK masuk saldo rekening mana pun: tanpa `account_id` dan tidak terserap
    rekening tunggal PT untuk jenis kasnya (aturan `_txns_for`). Penjelas selisih buku besar vs total rekening."""
    out = {"count": 0, "inflow": 0.0, "outflow": 0.0, "net": 0.0}
    if not entity_ids:
        return out
    sole: Dict[Any, str] = {}
    q = {"entity_id": {"$in": list(entity_ids)}, "status": {"$ne": "void"}, "$or": list(TANPA_REKENING)}
    async for t in db.cash_transactions.find(q, {"_id": 0, "entity_id": 1, "cash_type": 1, "amount": 1,
                                                 "direction": 1}):
        key = (t.get("entity_id") or "", t.get("cash_type") or "")
        if key not in sole:
            sole[key] = await sole_account_id(key[0], key[1]) if key[1] in CASH_TYPES else ""
        if sole[key]:
            continue   # ikut dihitung di saldo rekening tunggal PT itu
        amt = float(t.get("amount", 0) or 0)
        out["count"] += 1
        if t.get("direction") == "in":
            out["inflow"] += amt
        else:
            out["outflow"] += amt
    out["inflow"], out["outflow"] = round(out["inflow"], 2), round(out["outflow"], 2)
    out["net"] = round(out["inflow"] - out["outflow"], 2)
    return out


async def cash_position(entity_ids: List[str]) -> Dict[str, Any]:
    """Keputusan pemilik K-02 (26 Okt) — angka utama "Kas & Bank" = saldo BUKU BESAR akun kas+bank (sumber yang sama
    dengan Dasbor Keuangan & Proyeksi Arus Kas). Rekening & Saldo = rincian per rekening; selisih keduanya dijelaskan
    lewat transaksi kas yang belum tertaut ke rekening.

    Kas & Bank 1 — akun kas = `report_basis.kode_kas` (bawaan 1-1100/1-1110 + pemetaan + akun `is_cash`, termasuk
    sub-akun rekening). Baris: dua akun bawaan selalu tampil; akun kas lain tampil bila pernah dijurnal."""
    from services import financial_statement_service as fs
    from services import report_basis as rb
    from services.cash_flow_service import CASH_CODES
    scope = {"entity_id": {"$in": list(entity_ids or [])}}
    amap = await fs._accounts_map(scope)   # noqa: SLF001 — helper laporan yang sama dipakai Dasbor Keuangan
    agg = await fs._aggregate(scope, None, include_closing=True)   # noqa: SLF001
    kas = await rb.kode_kas(scope)
    lines, total = [], 0.0
    for code in sorted(set(CASH_CODES) | {c for c in kas if c in agg}):
        v = agg.get(code, {"debit": 0.0, "credit": 0.0})
        bal = round(float(v.get("debit", 0) or 0) - float(v.get("credit", 0) or 0), 2)
        total += bal
        lines.append({"code": code, "name": amap.get(code, {}).get("name", code), "balance": bal})
    return {"gl_total": round(total, 2), "gl_accounts": lines,
            "unlinked": await unlinked_transactions(entity_ids or []),
            "source_label": "Saldo buku besar akun kas & bank"}


async def _cabut_bawaan_lain(entity_id: str, account_id: str, methods: List[str]) -> None:
    """PM-T1 — satu bawaan penerimaan per (PT, cara bayar): rekening lain PT itu kehilangan tanda bawaan cara bayar
    yang sama (operasi yang sama dengan penulisan rekening ini)."""
    if not methods:
        return
    await db.bank_accounts.update_many(
        {"entity_id": entity_id, "id": {"$ne": account_id}, "default_receiving_methods": {"$in": list(methods)}},
        {"$pull": {"default_receiving_methods": {"$in": list(methods)}}})


async def _tulis_bawaan(entity_id: str, account_id: str, methods: List[str], tulis) -> Any:
    """Cabut bawaan lain lalu `tulis()`; benturan indeks unik (dua permintaan bersamaan) → ulangi (paling banyak 3×)."""
    from pymongo.errors import DuplicateKeyError
    for percobaan in range(3):
        await _cabut_bawaan_lain(entity_id, account_id, methods)
        try:
            return await tulis()
        except DuplicateKeyError:
            if percobaan == 2:
                raise
    return None


async def periksa_akun_rekening_baru(entity_id: str, kode: str, account_id: str = "") -> None:
    """Kas & Bank 1 — PERIKSA (tanpa tulisan) akun buku besar pilihan Finance untuk rekening BARU: hanya di PT yang sudah
    memakai akun per rekening, akunnya layak (`cash_account_mode.periksa_akun_pilihan`), dan belum berjurnal (rekening
    baru bersaldo awal sendiri; saldo/riwayat akun lama tidak ikut buku kas rekening — tinjauan T1 I1). Kosong = lolos
    (sistem membuat sub-akun bila PT aktif). Gagal → `ValueError` berkalimat."""
    from services import cash_account_mode as _mode
    kode = (kode or "").strip()
    if not kode:
        return
    if not await _mode.aktif(entity_id):
        from services.cash_ledger import _nama_pt
        raise ValueError(f"{await _nama_pt(entity_id)} belum memakai akun buku besar per rekening. Kosongkan pilihan "
                         f"akun buku besar; akun rekening diatur saat pindah saldo PT ini.")
    await _mode.periksa_akun_pilihan({"entity_id": entity_id, "id": account_id}, kode)
    if await db.journal_entries.find_one({"entity_id": entity_id, "lines.account_code": kode,
                                          "status": {"$ne": "void"}}, {"_id": 0, "id": 1}):
        raise ValueError(f"Akun {kode} sudah punya saldo atau riwayat jurnal. Pilih akun yang masih kosong, atau "
                         f"kosongkan pilihan supaya sistem membuat sub-akun rekening.")


async def create_account(payload, actor: Dict[str, Any], bidang: Optional[Dict[str, Any]] = None,
                         id_tetap: str = "") -> Dict[str, Any]:
    """`bidang` = field PM-T1 yang sudah diperiksa (`bank_account_change_service.periksa_isian`). `id_tetap` (G7-T3) = id dari
    pengajuannya, supaya pengajuan yang diteruskan mengenali rekening yang sudah lahir.

    Kas & Bank 3 — jenis kas (`kas_kecil` / `kas_kasir` / `kas_besar`), dana tetap, dan lokasi diperiksa
    `periksa_bidang_kas` (sekali lagi saat diterapkan; pengajuan bisa diputus lama sesudah diajukan)."""
    if payload.account_type not in VALID_ACCOUNT_TYPES:
        raise ValueError("account_type harus 'bank' atau 'cash'")
    doc = {
        "id": id_tetap or new_id("bank"),
        "name": payload.name.strip(),
        "account_type": payload.account_type,
        "cash_type": "",
        "cash_type_source": "explicit",
        "bank_name": (payload.bank_name or "").strip(),
        "account_number": (payload.account_number or "").strip(),
        "entity_id": payload.entity_id or DEFAULT_ENTITY_ID,
        "opening_balance": round(float(payload.opening_balance or 0), 2),
        "currency": payload.currency or "IDR",
        "note": (payload.note or "").strip(),
        "is_active": True,
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    kas = await periksa_bidang_kas({**doc, "cash_type": getattr(payload, "cash_type", "") or "",
                                    "dana_tetap": getattr(payload, "dana_tetap", 0) or 0,
                                    "location_id": getattr(payload, "location_id", "") or ""})
    doc.update(kas)
    doc.update(bidang or bidang_efektif(doc))
    from services import cash_account_mode as _mode
    from services import gl_service as _gl
    # Kas & Bank 1 (D1) — PT yang sudah memakai akun per rekening: rekening baru langsung mendapat akun buku besarnya
    # (sub-akun baru, atau akun PT pilihan Finance) dan saldo awalnya dijurnal ke akun itu. PT belum aktif: seperti dulu.
    kode_pilih = (getattr(payload, "gl_account_code", "") or "").strip()
    per_rekening = await _mode.aktif(doc["entity_id"])
    await periksa_akun_rekening_baru(doc["entity_id"], kode_pilih, doc["id"])   # PERIKSA sebelum rekening tertulis
    if doc["opening_balance"]:
        await _gl.preflight_posting(doc["entity_id"], now_iso())
    # Temuan tangkapan A (R7) — rekening ini bisa menjadi rekening aktif KEDUA jenis kasnya: kas lama tanpa rekening
    # ditetapkan ke rekening tunggal yang lama SEBELUM rekening ini tertulis (sesudah semua pemeriksaan).
    tetap = await tetapkan_kas_tanpa_rekening(doc["entity_id"], doc["cash_type"], actor, rekening_baru=doc["name"])
    if per_rekening or doc["opening_balance"]:
        # G7-T3 — rekeningnya lahir bersama niatnya: mati sebelum akun atau jurnalnya terbit → `lanjutkan_saldo_awal`.
        doc["saga_lock"] = _saga.kunci_baru(AKSI_SALDO_AWAL, (actor or {}).get("name", ""), {
            "buat": {"kode": kode_pilih, "per_rekening": per_rekening}, "pelaku": _pelaku(actor)})
    await _tulis_bawaan(doc["entity_id"], doc["id"], doc.get("default_receiving_methods") or [],
                        lambda: db.bank_accounts.insert_one(dict(doc)))
    if doc.get("saga_lock"):
        pegangan.pegang_kunci("bank_accounts", doc)   # G7-T
    try:
        doc = await _lengkapi_rekening_baru(doc)
    except Exception:
        if per_rekening:
            await _mode.lepas_subakun(doc["id"])
        await db.bank_accounts.delete_one({"id": doc["id"]})  # FN-08 — rekening + jurnal pembukaan satu operasi
        raise
    return {**_enrich(safe_doc(doc), []), **await jawaban_penetapan(tetap, doc["entity_id"], doc["cash_type"])}


async def _lengkapi_rekening_baru(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Akun buku besar dan jurnal saldo awal rekening yang baru tersimpan, lalu kuncinya dilepas. Aman diulang."""
    kunci = doc.get("saga_lock")
    if not kunci:
        return doc
    isi, tambah = kunci["niat"]["buat"], {}
    if isi["per_rekening"]:
        from services import cash_account_mode as _mode
        tambah["gl_account_code"] = await _mode.buat_subakun(doc, kode=isi["kode"])
    je = await db.journal_entries.find_one({"source_type": "bank_opening_balance", "source_id": doc["id"],
                                            "status": {"$ne": "void"}}, {"_id": 0, "id": 1}) \
        or await _post_opening({**doc, **tambah}, doc["opening_balance"], "bank_opening_balance", doc["id"])
    if je:
        tambah["opening_je_id"] = je["id"]
    await db.bank_accounts.update_one({"id": doc["id"], "saga_lock.token": kunci["token"]}, _saga.finish_set(tambah))
    return {**_tanpa_kunci(doc), **tambah}


OPENING_EQUITY_ACC = "3-2900"


async def _post_opening(acc: Dict[str, Any], amount: float, source_type: str, source_id: str, **sekali: Any):
    """FN-08 — saldo awal rekening terikat GL: Dr Kas/Bank ↔ Cr Ekuitas Saldo Awal (tanda dibalik bila negatif).
    Kas & Bank 1 — akun kas lewat `gl_service.akun_kas`: sub-akun rekening di PT yang sudah memakai akun per rekening,
    selain itu akun menurut JENIS REKENING seperti dulu (tunai → 1-1110, bank → 1-1100); rekening kas kasir → 1-1105
    (Kas & Bank 3). `sekali` (G1-I) = `sekali`/`isi` untuk `_insert_entry`."""
    from services import gl_service as _gl
    amt = round(float(amount or 0), 2)
    if abs(amt) <= 0.005:
        return None
    # Kas & Bank 3 — rekening kas kasir → akun kas kasir; selain itu menurut `account_type` persis seperti dulu.
    jenis = ("kas_kasir" if account_cash_type(acc) == "kas_kasir"
             else "kas_kecil" if acc.get("account_type") == "cash" else "kas_besar")
    cash_acc = await _gl.akun_kas(acc.get("entity_id") or DEFAULT_ENTITY_ID, acc.get("id") or "", jenis)
    dr, cr = (cash_acc, OPENING_EQUITY_ACC) if amt > 0 else (OPENING_EQUITY_ACC, cash_acc)
    await _gl.seed_default_coa()
    return await _gl._insert_entry(
        lines=[{"account_code": dr, "debit": abs(amt), "credit": 0.0, "description": f"Saldo awal {acc['name']}"},
               {"account_code": cr, "debit": 0.0, "credit": abs(amt), "description": f"Saldo awal {acc['name']}"}],
        description=f"Saldo awal rekening {acc['name']}", date=now_iso(), source_type=source_type,
        source_id=source_id, entity_id=acc.get("entity_id") or DEFAULT_ENTITY_ID, created_by="system",
        source_label=acc["name"], **sekali)


async def _saldo_awal_buku(acc: Dict[str, Any]) -> Tuple[int, Optional[float], str]:
    """G1-I, G7-T3 — (urutan jurnal penyesuaian saldo awal berikutnya, saldo awal rekening ini MENURUT BUKU BESAR, id
    jurnal terakhirnya).

    Buku besar menang atas isi rekening: jurnal yang tertulis lalu putus sebelum rekeningnya ikut berubah, dan jurnal yang
    dibalik, sama-sama terhitung. None = pakai isi rekening: belum pernah berjurnal, atau selisihnya sudah ada sebelum saldo
    awal dijurnal (bukan karena dibalik atau terputus) sehingga tidak ditebak di sini."""
    from services import gl_service as _gl
    js = await db.journal_entries.find(
        {"source_type": {"$in": ["bank_opening_balance", "bank_opening_adjustment"]},
         "source_id": {"$regex": f"^{re.escape(acc['id'])}(:|$)"}},
        {"_id": 0, "id": 1, "source_type": 1, "source_id": 1, "status": 1, "lines": 1, "reversed": 1, "reversal_id": 1,
         "reversed_by_entry_id": 1, "saldo_awal_rekening": 1}).to_list(None)

    def ke(j: Dict[str, Any]) -> int:
        ekor = str(j["source_id"]).rsplit(":", 1)[-1]
        return int(ekor) if j["source_type"] == "bank_opening_adjustment" and ekor.isdigit() else 0
    urutan = max([sum(j["source_type"] == "bank_opening_adjustment" for j in js), *map(ke, js)]) + 1
    berlaku = [j for j in js if j.get("status") != "void" and not (
        (j.get("reversed") or j.get("reversed_by_entry_id")) and await _gl.reversal_of(j))]
    akun = await _gl.effective_accounts(sorted({ln["account_code"] for j in berlaku for ln in j["lines"]}), acc.get("entity_id"))
    nilai = round(sum(float(ln.get("credit") or 0) - float(ln.get("debit") or 0) for j in berlaku for ln in j["lines"]
                      if (akun.get(ln["account_code"]) or {}).get("type") == "equity"), 2)
    tersimpan = round(float(acc.get("opening_balance") or 0), 2)
    akhir = max(berlaku, key=ke, default={})
    sasaran = akhir.get("saldo_awal_rekening")
    terputus = sasaran is not None and abs(float(sasaran) - tersimpan) > 0.005
    dikenal = js and (len(berlaku) < len(js) or terputus or abs(nilai - tersimpan) <= 0.005)
    return urutan, nilai if dikenal else None, akhir.get("id") or ""


async def saldo_awal_belum_terjurnal(acc: Dict[str, Any]) -> float:
    """Isi saldo awal rekening dikurangi jurnalnya; 0 = cocok (atau asalnya tidak diketahui, lihat `_saldo_awal_buku`)."""
    buku = (await _saldo_awal_buku(acc))[1]
    return 0.0 if buku is None else round(float(acc.get("opening_balance") or 0) - buku, 2)


PESAN_REKENING_BERUBAH = "Perubahan rekening ini sudah diputus atau datanya sudah berubah. Ajukan ulang."


class RekeningBerubah(ValueError):
    """PM-T1 — nilai yang diajukan sudah tidak sama dengan isi rekening sekarang (409)."""


async def update_account(account_id: str, patch: Dict[str, Any], syarat: Optional[Dict[str, Any]] = None,
                         actor: Optional[Dict[str, Any]] = None,
                         catatan: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """`syarat` (PM-T1) = nilai lama yang harus masih tersimpan (persetujuan perubahan) — beda → `RekeningBerubah`.
    `actor` = pelaku penetapan kas lama (temuan tangkapan A) bila perubahan ini membuat rekening aktif kedua sejenis.
    G1-I — satu pengubah per rekening, dipegang sejak sebelum saldo awal lamanya dibaca: dua perubahan bersamaan dulu
    sama-sama menjurnal selisih dari saldo awal yang sama. `catatan` (G7-T3) = baris riwayatnya, ditulis bersama jurnalnya."""
    async with _kunci_rekening(account_id):
        await _tuntaskan_terputus(account_id)
        return await _ubah_rekening(account_id, patch, syarat, actor, catatan=catatan)


def _kunci_rekening(account_id: str):
    from services.kunci_pesanan import kunci_pesanan
    return kunci_pesanan(f"rekening:{account_id}", "mengubah rekening", sebutan="Rekening ini")


def _pelaku(actor: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    return {k: (actor or {}).get(k) for k in ("id", "name", "role") if (actor or {}).get(k)}


async def _tuntaskan_terputus(account_id: str) -> None:
    """Pemegang kunci rekening tahu proses sebelumnya sudah mati, jadi niat yang tertinggal diteruskan sekarang juga."""
    lk = await _saga.ambil_alih("bank_accounts", account_id, AKSI_SALDO_AWAL, paksa=True)
    if lk:
        await _teruskan(lk)


async def tuntaskan_rekening(account_id: str) -> None:
    """Jurnal saldo awal rekening ini yang prosesnya mati diteruskan sekarang (dipanggil pelanjut pengajuan perubahannya)."""
    async with _kunci_rekening(account_id):
        await _tuntaskan_terputus(account_id)


async def _teruskan(lk: Dict[str, Any]) -> None:
    niat = lk["saga_lock"]["niat"]
    try:
        if "buat" in niat:
            await _lengkapi_rekening_baru(lk)
        elif "balik" in niat:
            await _balik_dan_samakan(lk)
        else:
            await _ubah_rekening(lk["id"], niat["ubah"], None, niat.get("pelaku"), kunci=lk["saga_lock"],
                                 catatan=niat.get("catatan"))
    except Exception as exc:
        await _saga.mark_failed("bank_accounts", lk["id"], getattr(exc, "detail", None) or str(exc))
        raise


async def lanjutkan_saldo_awal(doc: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """G7-T3 — pelanjut kunci `saldo_awal_rekening` (`services/niat.PELANJUT_KUNCI`)."""
    from services.niat import ambil_kunci
    async with _kunci_rekening(doc["id"]):
        await _teruskan(await ambil_kunci("bank_accounts", doc, AKSI_SALDO_AWAL))


async def balik_jurnal_saldo_awal(je: Dict[str, Any], *, tanggal: str, alasan: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T3 — jurnal saldo awal rekening dibalik dari Buku Besar: saldo awal rekeningnya ikut, supaya saldo rekening tetap
    sama dengan buku besar. → jurnal pembalik."""
    from services import gl_service as _gl
    rid = str(je.get("source_id") or "").split(":")[0]
    async with _kunci_rekening(rid):
        await _tuntaskan_terputus(rid)
        if not await db.bank_accounts.find_one({"id": rid}, {"_id": 1}):
            return await _gl.balik_manual(je, tanggal, alasan, actor)
        lk = await _saga.claim("bank_accounts", rid, AKSI_SALDO_AWAL, actor=actor.get("name", ""), niat={
            "balik": je["id"], "tanggal": tanggal, "alasan": alasan, "pelaku": _pelaku(actor)})
        try:
            rev = await _gl.balik_manual(je, tanggal, alasan, actor)
        except Exception:
            await _saga.release("bank_accounts", rid, lk["saga_lock"]["token"])
            raise
        await _samakan_dengan_buku(lk, rev, alasan, actor)
        return rev


async def _balik_dan_samakan(lk: Dict[str, Any]) -> None:
    from services import gl_service as _gl
    n = lk["saga_lock"]["niat"]
    je = await db.journal_entries.find_one({"id": n["balik"]}, {"_id": 0})
    if not await _gl.reversal_of(je):   # klaim pembalik milik proses yang mati; kuncinya sudah kita pegang
        await db.journal_entries.update_one({"id": je["id"], "reversed_by_entry_id": "pending"},
                                            {"$unset": {"reversed_by_entry_id": "", "reversed_claim_at": ""}})
    actor = n.get("pelaku") or {}
    rev = await _gl.balik_manual(je, n["tanggal"], n["alasan"], actor, ulang=True)
    await _samakan_dengan_buku(lk, rev, n["alasan"], actor)


async def _samakan_dengan_buku(lk: Dict[str, Any], rev: Dict[str, Any], alasan: str, actor: Dict[str, Any]) -> None:
    lama = round(float(lk.get("opening_balance") or 0), 2)
    baru = (await _saldo_awal_buku(lk))[1]
    baru = lama if baru is None else baru
    if baru != lama:
        from services.bank_account_change_service import catat_dari_jurnal
        await catat_dari_jurnal(lk, lama, baru, f"Jurnalnya dibalik ({rev.get('number', '')}): {alasan}", actor,
                                id_tetap=f"bac_{rev['id']}")
    await db.bank_accounts.update_one({"id": lk["id"], "saga_lock.token": lk["saga_lock"]["token"]}, _saga.finish_set(
        {"opening_balance": baru, "updated_at": now_iso()}))


async def _ubah_rekening(account_id: str, patch: Dict[str, Any], syarat: Optional[Dict[str, Any]],
                         actor: Optional[Dict[str, Any]], *, kunci: Optional[Dict[str, Any]] = None,
                         catatan: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """`kunci` = kunci niat yang diambil alih (`_teruskan`): syaratnya sudah diperiksa saat niatnya ditulis."""
    acc = await db.bank_accounts.find_one({"id": account_id, **(syarat or {})}, {"_id": 0})
    if not acc:
        if syarat and await db.bank_accounts.find_one({"id": account_id}, {"_id": 0, "id": 1}):
            raise RekeningBerubah(PESAN_REKENING_BERUBAH)
        return None
    upd = {k: v for k, v in patch.items() if v is not None}
    if {"cash_type", "dana_tetap", "location_id", "is_active"} & set(upd):
        # Kas & Bank 3 — jenis kas / dana tetap / lokasi diperiksa pada nilai SESUDAH perubahan; jenis kas terkunci
        # sesudah rekening punya kas (diperiksa lagi saat diterapkan: kas bisa tercatat di sela pengajuan).
        kas = await periksa_bidang_kas({**acc, **upd})
        if "cash_type" in upd and kas["cash_type"] != account_cash_type(acc):
            alasan = await alasan_jenis_kas_terkunci(acc)
            if alasan:
                raise ValueError(alasan)
        upd.update({f: kas[f] for f in ("cash_type", "dana_tetap", "location_id") if f in upd})
        if "cash_type" in upd:
            upd["cash_type_source"] = "explicit"
    delta, urutan = 0.0, 0
    if "opening_balance" in upd:
        upd["opening_balance"] = round(float(upd["opening_balance"]), 2)
        tersimpan = round(float(acc.get("opening_balance") or 0), 2)
        urutan, buku, je_id = await _saldo_awal_buku(acc)   # urutannya menjadi `_id` jurnalnya
        delta = round(upd["opening_balance"] - (tersimpan if buku is None else buku), 2)
        if abs(delta) > 0.005:
            # FN-08 — saldo awal terkunci pada jurnal; koreksi = jurnal penyesuaian selisih (bukan edit diam-diam).
            if buku is None and not acc.get("opening_je_id") and tersimpan:
                raise ValueError("Saldo awal lama rekening ini belum terjurnal — koreksi lewat jurnal manual "
                                 "(Dr/Cr Kas-Bank ↔ 3-2900) oleh Keuangan, bukan edit saldo awal.")
            from services import gl_service as _gl
            await _gl.preflight_posting(acc.get("entity_id") or DEFAULT_ENTITY_ID, now_iso())
        elif upd["opening_balance"] == tersimpan:
            upd.pop("opening_balance")
        else:      # jurnalnya sudah ada: tinggal isi rekeningnya
            upd["opening_je_id"] = acc.get("opening_je_id") or je_id
    if "name" in upd:
        upd["name"] = str(upd["name"]).strip()
    upd["updated_at"] = now_iso()
    flt = {"id": account_id, **(syarat or {})}
    # Temuan tangkapan A (R7) — diaktifkan kembali / jenis kasnya diubah → rekening ini bisa menjadi rekening aktif KEDUA
    # jenis kasnya: kas lama tanpa rekening ditetapkan ke rekening tunggal yang lama SEBELUM perubahan tertulis.
    sesudah = {**acc, **upd}
    jenis_baru = account_cash_type(sesudah)
    tetap: Dict[str, Any] = {}
    if _aktif(sesudah) and (not _aktif(acc) or account_cash_type(acc) != jenis_baru):
        tetap = await tetapkan_kas_tanpa_rekening(
            acc.get("entity_id") or "", jenis_baru, actor, rekening_baru=sesudah.get("name") or account_id,
            peristiwa="diaktifkan kembali" if not _aktif(acc) else "terbentuk karena jenis kasnya diubah")

    if abs(delta) > 0.005:   # jurnalnya tepat sebelum rekeningnya, sesudah semua yang masih bisa menolak
        if not kunci:
            try:
                kunci = (await _saga.claim("bank_accounts", account_id, AKSI_SALDO_AWAL, precondition=syarat,
                                           actor=(actor or {}).get("name", ""),
                                           niat={"ubah": patch, "pelaku": _pelaku(actor), "catatan": catatan}))["saga_lock"]
            except HTTPException as exc:
                raise RekeningBerubah(PESAN_REKENING_BERUBAH) from exc
        try:
            je = await _post_opening({**acc, **upd}, delta, "bank_opening_adjustment", f"{account_id}:{urutan}",
                                     sekali=f"bank_opening_adjustment:{account_id}:{urutan}",
                                     isi={"saldo_awal_rekening": upd["opening_balance"]})
        except Exception as exc:
            from services import gl_service as _gl
            await _saga.release("bank_accounts", account_id, kunci["token"])
            if isinstance(exc, _gl.JurnalSudahTercatat):
                raise RekeningBerubah("Saldo awal rekening ini baru saja diubah orang lain. Muat ulang.") from exc
            raise
        if not acc.get("opening_je_id"):
            upd["opening_je_id"] = je["id"]
    if kunci:
        flt = {"id": account_id, "saga_lock.token": kunci["token"]}
        if catatan:   # riwayatnya sebelum kunci lepas: mati di antaranya diteruskan, dan barisnya tetap satu
            from services.bank_account_change_service import simpan_catatan
            await simpan_catatan(catatan)

    async def _tulis():
        res = await db.bank_accounts.update_one(flt, _saga.finish_set(upd) if kunci else {"$set": upd})
        if (syarat or kunci) and not res.matched_count:
            raise RekeningBerubah(PESAN_REKENING_BERUBAH)
        return res
    await _tulis_bawaan(acc.get("entity_id") or "", account_id, upd.get("default_receiving_methods") or [], _tulis)
    acc = await db.bank_accounts.find_one({"id": account_id}, {"_id": 0})
    if "name" in upd and acc.get("gl_account_code"):   # Kas & Bank 1 — nama sub-akun ikut nama rekening, kode tetap
        from services import cash_account_mode as _mode
        await _mode.ikut_nama_rekening(acc, upd["name"])
    txns = await _txns_for(account_id)
    out = {**_enrich(acc, txns), **bidang_efektif(acc)}
    if tetap:
        out.update(await jawaban_penetapan(tetap, acc.get("entity_id") or "", jenis_baru))
    return out


async def account_ledger(account_id: str) -> Optional[Dict[str, Any]]:
    acc = await db.bank_accounts.find_one({"id": account_id}, {"_id": 0})
    if not acc:
        return None
    txns = await _txns_for(account_id)
    # PP-41 (PG-1141) — kas yang dibatalkan di tanggal lain tetap di tanggalnya, dan pembatalannya baris sendiri: saldo per tanggal lama tidak berubah
    from services.kas_void_klaim import baris_batal_dari
    # running balance (kronologis menaik)
    chron = sorted([*txns, *await baris_batal_dari(await _saring_buku(account_id))], key=lambda t: (t.get("txn_date") or "", t.get("number") or ""))
    running = float(acc.get("opening_balance", 0) or 0)
    for t in chron:
        amt = float(t.get("amount", 0) or 0)
        running += amt if t.get("direction") == "in" else -amt
        t["running_balance"] = round(running, 2)
        # PK-21 — lencana layar (Terekonsiliasi / Sebagian / Belum) membaca turunan dari `reconciled_amount`; tanda
        # manual lama yang masih tersimpan tidak ditampilkan sebagai "terekonsiliasi".
        t["reconciled"] = txn_reconciled(t)
        t["reconciled_amount"] = round(float(t.get("reconciled_amount") or 0), 2)
    chron.reverse()  # tampilkan terbaru dulu
    return {**_enrich(acc, txns), "transactions": chron}
