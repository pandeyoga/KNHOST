"""G4-C (VB-1, keputusan pemilik F2, M17) — JENIS vendor di satu master `suppliers`.

`vendor_kind`: `produk` (bawaan; dokumen lama tanpa field dibaca produk) | `non_produk` (pemasok biaya: ATK, sewa,
listrik, jasa, kurir — dikelola Keuangan lewat `/expense-vendors`, tanpa PO/stok). Satu vendor satu jenis (M17: vendor
yang memasok barang sekaligus jasa dibuat dua kartu).

Dua pagar di sini, dipakai semua pintu pembelian:
* **tulis** — `assert_pemasok_produk`: dokumen pembelian (PO, PR, RFQ, blanket PO, kontrak, barang & harga pemasok,
  retur beli, sampel R&D, tagihan ber-PO) menolak entitas grup (penjaga E7.2 yang sudah ada) DAN pemasok non-produk;
* **baca** — `Q_PRODUK` untuk pemilih/daftar pembelian dan pengukur kinerja pemasok (scorecard, peringatan).
Tagihan vendor kampanye SENGAJA tidak memakai pagar tulis (F9: vendor kampanye pindah ke non-produk).
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

from fastapi import HTTPException

PRODUK = "produk"
NON_PRODUK = "non_produk"
JENIS = (PRODUK, NON_PRODUK)
LABEL = {PRODUK: "Produk", NON_PRODUK: "Non-produk"}

#: Saringan Mongo "hanya pemasok produk" (field kosong/tidak ada = produk).
Q_PRODUK: Dict[str, Any] = {"vendor_kind": {"$ne": NON_PRODUK}}
Q_NON_PRODUK: Dict[str, Any] = {"vendor_kind": NON_PRODUK}


def jenis(sup: Optional[Dict[str, Any]]) -> str:
    """Jenis pemasok dokumen pemasok; kosong/tak dikenal = produk."""
    v = str((sup or {}).get("vendor_kind") or "").strip()
    return v if v in JENIS else PRODUK


def non_produk(sup: Optional[Dict[str, Any]]) -> bool:
    return jenis(sup) == NON_PRODUK


def pesan_bukan_produk(sup: Dict[str, Any], doc_label: str) -> str:
    return (f"“{(sup or {}).get('name') or 'Pemasok ini'}” terdaftar sebagai pemasok non-produk (pemasok biaya), jadi "
            f"tidak dipakai di {doc_label}. Biaya dari pemasok ini dicatat sebagai tagihan biaya di Keuangan › Hutang. "
            "Bila pemasok ini juga memasok barang, buat kartu pemasok produk tersendiri.")


def tolak_bukan_produk(sup: Optional[Dict[str, Any]], doc_label: str) -> None:
    """G4-C R1 (keputusan lead T1) — pemasok non-produk di dokumen pembelian → 409 berkalimat (seragam di semua pintu,
    termasuk kontrak, barang pemasok, retur beli, sampel R&D yang dulu 400). Tanpa pagar entitas grup."""
    if non_produk(sup):
        raise HTTPException(status_code=409, detail=pesan_bukan_produk(sup or {}, doc_label))


async def assert_pemasok_produk(sup: Optional[Dict[str, Any]], *, doc_label: str) -> None:
    """Pagar tulis dokumen PEMBELIAN: entitas grup (409, kalimat E7.2) dan pemasok non-produk (409) ditolak."""
    from services import group_partner_service as _grp
    await _grp.assert_supplier_not_group_entity(sup, doc_label=doc_label)
    if non_produk(sup):
        raise HTTPException(status_code=409, detail=pesan_bukan_produk(sup or {}, doc_label))


# ── G4-C T8 (VB-2, M25) — jenis HUTANG tagihan + saringan izin baca ─────────────────────────────────────────────────
#: Jenis hutang tagihan = `gl_service.LEDGER_USAHA` / `LEDGER_BIAYA`. Tagihan biaya = `bill_type="expense"` ATAU berpotret
#: `ap_ledger="biaya"` (tagihan kampanye ke pemasok non-produk, T5) — definisi yang SAMA dengan izin tulis per jenis
#: (`routers/vendor_bills._izin_jenis`) dan akun hutang jurnal (`gl_service.akun_hutang_dokumen`).
USAHA, BIAYA = "usaha", "biaya"
LEDGER = (USAHA, BIAYA)
LABEL_LEDGER = {USAHA: "Hutang Usaha", BIAYA: "Hutang Biaya"}
Q_TAGIHAN_BIAYA: Dict[str, Any] = {"$or": [{"bill_type": "expense"}, {"ap_ledger": BIAYA}]}
Q_TAGIHAN_USAHA: Dict[str, Any] = {"bill_type": {"$ne": "expense"}, "ap_ledger": {"$ne": BIAYA}}
#: Izin LIHAT per jenis hutang (wewenang hanya dari izin, `02_STANDAR.md` §3).
IZIN_LIHAT = {USAHA: ("vendor_bill", "view"), BIAYA: ("expense_bill", "view")}


def ledger_tagihan(bill: Optional[Dict[str, Any]]) -> str:
    """Jenis hutang satu tagihan (`usaha` | `biaya`)."""
    b = bill or {}
    return BIAYA if b.get("bill_type") == "expense" or b.get("ap_ledger") == BIAYA else USAHA


async def jenis_terlihat(actor: Optional[Dict[str, Any]]) -> Tuple[str, ...]:
    """Jenis hutang yang tagihannya boleh DILIHAT pelaku: `usaha` bila memegang `vendor_bill.view`, `biaya` bila
    memegang `expense_bill.view`. Urutan tetap (usaha dulu)."""
    from dependencies import has_permission
    out = []
    for j in LEDGER:
        if await has_permission(actor, *IZIN_LIHAT[j]):
            out.append(j)
    return tuple(out)


def jenis_terlihat_dari_izin(perms: Optional[Dict[str, Any]]) -> Tuple[str, ...]:
    """Sama dengan `jenis_terlihat`, dari matriks izin yang sudah dimuat (`{sumber_daya: [aksi]}`; None = tanpa saringan,
    pola pembangun meja `work_desk_service`)."""
    if perms is None:
        return LEDGER

    def _pegang(res: str, act: str) -> bool:
        acts = (perms or {}).get(res) or []
        return act in acts or "*" in acts
    return tuple(j for j in LEDGER if _pegang(*IZIN_LIHAT[j]))


#: G4-C R1 (I7-1) — izin aksi per jenis hutang tagihan (`vendor_bill.*` / `expense_bill.*`), satu tempat untuk router
#: tagihan, niat bayar (`routers/ap_payments.py`), dan kontrabon berjenis biaya.
MODUL_LEDGER = {USAHA: "vendor_bill", BIAYA: "expense_bill"}
NAMA_MODUL = {"vendor_bill": "Hutang Supplier & Kontrabon", "expense_bill": "Pemasok Non-produk & Tagihan Biaya",
              "contra_bon": "Hutang Supplier & Kontrabon"}
_KATA_AKSI = {"update": "mengubah atau mengajukan", "pay": "membayar", "view": "melihat", "approve": "menyetujui",
              "reject": "menolak"}   # R2 — semua aksi pintu tagihan berkata Indonesia


def modul_tagihan(bill: Optional[Dict[str, Any]]) -> str:
    return MODUL_LEDGER[ledger_tagihan(bill)]


async def periksa_izin_tagihan(actor: Optional[Dict[str, Any]], bill: Optional[Dict[str, Any]], aksi: str) -> None:
    """Izin `<modul jenis>.<aksi>` untuk satu tagihan; tidak dipegang → 403 berkalimat (Z6)."""
    from dependencies import has_permission
    res = modul_tagihan(bill)
    if not await has_permission(actor, res, aksi):
        jenis = "tagihan biaya" if res == "expense_bill" else "tagihan pemasok"
        raise HTTPException(status_code=403, detail=(f"Anda belum punya akses untuk {_KATA_AKSI.get(aksi, aksi)} {jenis}. "
                                                     f"Minta Admin menambahkan akses '{NAMA_MODUL[res]}'."))


async def periksa_izin_kontrabon(actor: Optional[Dict[str, Any]], cb: Optional[Dict[str, Any]], aksi: str) -> None:
    """Kontrabon: `contra_bon.<aksi>`; membayar kontrabon berjenis Hutang Biaya juga butuh `expense_bill.pay` (M25 a,
    sama dengan `contra_bon_service.pay`). Tidak dipegang → 403 berkalimat."""
    from dependencies import has_permission
    if not await has_permission(actor, "contra_bon", aksi):
        raise HTTPException(status_code=403, detail=(f"Anda belum punya akses untuk {_KATA_AKSI.get(aksi, aksi)} kontrabon. "
                                                     f"Minta Admin menambahkan akses '{NAMA_MODUL['contra_bon']}'."))
    if aksi == "pay" and (cb or {}).get("ap_ledger") == BIAYA and not await has_permission(actor, "expense_bill", "pay"):
        raise HTTPException(status_code=403, detail=("Kontrabon ini berisi tagihan biaya: membayarnya butuh akses membayar "
                                                     f"tagihan biaya. Minta Admin menambahkan akses '{NAMA_MODUL['expense_bill']}'."))


def ledger_diminta(ledger: Optional[str]) -> str:
    """Parameter `?ledger=` (kosong = semua jenis). Nilai lain → 400 berkalimat."""
    v = str(ledger or "").strip()
    if v and v not in LEDGER:
        raise HTTPException(status_code=400, detail="Jenis hutang tidak dikenal — pilih 'usaha' (Hutang Usaha) atau "
                                                    "'biaya' (Hutang Biaya).")
    return v


def saring_tagihan(query: Dict[str, Any], terlihat: Tuple[str, ...], ledger: str = "") -> Dict[str, Any]:
    """Saringan Mongo tagihan (`vendor_bills`) menurut jenis yang TERLIHAT pelaku dan `?ledger=` yang diminta. Kunci
    atas kueri (mis. `entity_id` dari `resolve_list_scope`) tidak diubah: syarat jenis masuk ke `$and`. Tidak ada jenis
    yang boleh terlihat → kueri yang tidak cocok dengan apa pun."""
    pilih = [j for j in terlihat if not ledger or j == ledger]
    if len(pilih) == len(LEDGER):
        return dict(query)
    syarat = {"id": {"$in": []}} if not pilih else (Q_TAGIHAN_BIAYA if pilih == [BIAYA] else Q_TAGIHAN_USAHA)
    out = dict(query)
    out["$and"] = list(query.get("$and") or []) + [syarat]
    return out


def saring_kontrabon(query: Dict[str, Any], terlihat: Tuple[str, ...]) -> Dict[str, Any]:
    """Saringan Mongo kontrabon (`contra_bons`) per potret `ap_ledger`: kontrabon Hutang Biaya hanya bila jenis `biaya`
    terlihat; kontrabon Hutang Usaha bila jenis `usaha` terlihat ATAU pelaku tidak memegang izin lihat tagihan jenis apa
    pun (pemegang `contra_bon.view` saja = perilaku sebelum G4-C). Syarat masuk ke `$and` (kunci atas tidak diubah).
    G4-C susulan gabung — daftar & hitungan kartu pemasok (`supplier_card_lists`)."""
    biaya = BIAYA in terlihat
    usaha = USAHA in terlihat or not terlihat
    if biaya and usaha:
        return dict(query)
    out = dict(query)
    out["$and"] = list(query.get("$and") or []) + [{"ap_ledger": BIAYA} if biaya else {"ap_ledger": {"$ne": BIAYA}}]
    return out
