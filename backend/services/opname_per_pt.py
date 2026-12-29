"""G3-A — OPNAME SATU KALI JALAN untuk semua PT di satu gudang.

Petugas menghitung satu gudang dalam satu sesi; pemilik barang (PT) diketahui dari rollnya. Berkas ini yang memecahnya di
belakang layar: siapa saja PT yang tersentuh, ringkasan hitungan per PT untuk layar & persetujuan, dan pemeriksaan
wewenang memutus yang dinilai menurut aturan MASING-MASING PT. Jurnal selisih sudah per pemilik barang
(`gl_service.post_cycle_count_variance(entity_id=<pemilik>)`), jadi tidak ada satu jurnal untuk dua PT.

Dipakai jalur per barang (`approve`/`reject`) DAN jalur per roll (`roll-finalize`) supaya keduanya tunduk pada aturan
persetujuan dan kontrol dua orang yang sama.

Penutupan yang terhenti di tengah (jurnal PT kedua gagal) DILANJUTKAN oleh percobaan berikutnya: tiap baris ditandai
sebelum stoknya diubah, mutasi dan jurnalnya ber-id tetap, dan kunci sesi dilepas supaya bisa ditekan lagi (`terhenti`).
Prosesnya mati → kuncinya tertinggal bersama niatnya (`saga_lock.niat`) dan diteruskan tombol Setujui atau penyapu
(`niat.PELANJUT_KUNCI`). Barang yang belum disesuaikan dan stoknya sudah bergerak selalu bisa dihitung lagi lewat
"Hitung ulang" (`untuk_dihitung_ulang`); yang sudah disesuaikan tidak ikut dibuka.

`baris_hasil` = satu daftar hasil per barang atau roll; ringkasan per PT, catatan tindak lanjut, kartu persetujuan, dan kertasnya
semua dihitung dari situ, jadi angkanya tidak bisa berbeda.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Iterable, List, Optional, Set

from fastapi import HTTPException

from core_utils import DEFAULT_ENTITY_ID, now_iso
from db import db
from input_rules import require_reason

logger = logging.getLogger(__name__)
COLL = "cycle_count_sessions"
#: Tanda baris yang penerapannya sudah dimulai tetapi belum tuntas (`items[].adjustment.status`, `scans[].adjustment.status`).
PROSES = "proses"
SELESAI = ("applied", "exception", "dilewati")
#: Alasan menutup kode yang sempat diukur: satu kalimat, bukan sekadar "biar cepat" (kata, huruf).
ALASAN_KALIMAT = (3, 20)
#: Sesi yang hasilnya sudah diterapkan ke stok.
DIPUTUS = ("approved", "approved_with_exceptions")
#: Situasi pindai (`stock_count_roll_service.classify_scan`) yang mengubah alamat atau panjang roll saat disetujui.
SALAH_TEMPAT = frozenset({"wrong_address", "foreign"})
PERLU_DITERAPKAN = SALAH_TEMPAT | {"qty_diff", "tercatat_keluar"}

EPS = 0.001


def pt_pencatat(warehouse: Dict[str, Any], ctx: Any, dipilih: str = "") -> Dict[str, Any]:
    """PT sesi opname baru. Gudang khusus satu PT → PT itu. Selain itu PT yang memang dipilih orangnya (saringan PT di menu gudang, atau
    PT yang dibuka di luar menu itu). Tidak ada pilihan → `gudang_bersama`: `entity_id` hanya PT pembuatnya untuk nomor dan aksesnya,
    bukan pemilik barangnya; daftarnya disaring menurut barang yang ada di gudang itu (`saring_pt`)."""
    from services import warehouse_scope_service as whscope
    khusus = whscope.dedicated_ids(warehouse) if whscope.mode_of(warehouse) == whscope.DEDICATED else []
    if len(khusus) == 1:
        return {"entity_id": khusus[0]}
    if not dipilih and not getattr(ctx, "lintas_pt_gudang", False):
        dipilih = ctx.active_entity_id
    if dipilih and dipilih in ctx.allowed_entity_ids and (not khusus or dipilih in khusus):
        return {"entity_id": dipilih}
    return {"entity_id": next((e for e in [ctx.active_entity_id, *khusus] if not khusus or e in khusus), ctx.active_entity_id), "gudang_bersama": True}


async def saring_pt(entity_id: str) -> Dict[str, Any]:
    """Sesi yang menyangkut satu PT: dicatat atas nama PT itu, menghitung barangnya, atau sesi gudang bersama yang gudangnya menyimpan
    barangnya."""
    from services.roll_service import PHYSICAL_ROLL_STATUSES
    gudang = await db.inventory_rolls.distinct("warehouse_id", {"owner_entity_id": entity_id, "status": {"$in": PHYSICAL_ROLL_STATUSES},
                                                               "length_remaining": {"$gt": 0}})
    return {"$or": [{"entity_id": entity_id, "gudang_bersama": {"$ne": True}}, {"items.owner_entity_id": entity_id},
                    {"roll_count.expected.owner_entity_id": entity_id}, {"roll_count.pt": entity_id}, {"gudang_bersama": True, "warehouse_id": {"$in": sorted(g for g in gudang if g)}}]}


def _pemilik(x: Dict[str, Any]) -> str:
    return str((x or {}).get("owner_entity_id") or "")


def temuan(scan: Dict[str, Any]) -> Dict[str, Any]:
    """Keterangan roll temuan (kode yang tidak dikenal sistem) di satu baris pindai: `product_id`, `owner_entity_id`, `qty` dari
    isian petugas atau dari roll yang sudah dibuat darinya. `bukan_roll` = salah pindai, ditutup dengan `alasan` oleh `by`;
    `diukur` = panjang yang sempat dihitung. {} = belum diisi."""
    isi, adj = dict((scan or {}).get("temuan") or {}), (scan or {}).get("adjustment") or {}
    sumber = adj.get("spec") or (adj if adj.get("new_roll_id") else {})
    if sumber:   # sudah (sedang) dijadikan roll oleh penutup opnamenya, walau tadinya ditutup
        isi.pop("bukan_roll", None)
    return {**isi, **{k: sumber[k] for k in ("product_id", "owner_entity_id", "qty") if sumber.get(k) not in (None, "")}}


def _panjang(x: Any) -> Optional[float]:
    return _angka(x) if x not in (None, "") and _angka(x) > 0 else None


def diukur(scan: Dict[str, Any], qty: Any = None) -> Optional[float]:
    """Panjang yang sempat dihitung untuk satu kode tak dikenal: yang sedang diketik (`qty`), yang tercatat saat ditutup atau diisi,
    lalu yang dipindai. `None` = tidak pernah diukur."""
    t = (scan or {}).get("temuan") or {}
    return next((n for n in map(_panjang, (qty, t.get("diukur"), t.get("qty"), (scan or {}).get("measured_qty"))) if n), None)


def periksa_alasan_tutup(alasan: str, panjang: Optional[float]) -> str:
    """Alasan menutup kode sebagai bukan roll. Yang sempat diukur berarti ada barang di tangan petugas: minta satu kalimat."""
    teks = require_reason(alasan, label="Alasan")
    kata, huruf = ALASAN_KALIMAT
    from services.pdf_resolvers import fmt_num
    if panjang and (len(teks) < huruf or len(teks.split()) < kata):
        raise HTTPException(status_code=400, detail=(
            f"Kode ini sempat diukur {fmt_num(panjang)}. Tulis alasannya dalam satu kalimat, minimal {kata} kata dan {huruf} huruf: "
            "barang apa ini dan kenapa bukan roll."))
    return teks


def ditutup(session: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Kode yang ditutup sebagai bukan roll, yang sempat diukur didahulukan: `kode`, `diukur`, `alasan`, `oleh`, `at`."""
    rows = [(ln, temuan(ln)) for ln in (session.get("roll_count") or {}).get("scans") or [] if not ln.get("roll_id")]
    out = [{"kode": ln.get("code") or "", "diukur": diukur(ln), "alasan": t.get("alasan") or "", "oleh": t.get("by") or "", "at": t.get("at") or ""}
           for ln, t in rows if t.get("bukan_roll")]
    return sorted(out, key=lambda x: not x["diukur"])


def _pt_baris(x: Dict[str, Any]) -> str:
    """PT pemilik satu baris hitung; roll temuan → PT yang diisi untuknya."""
    return _pemilik(x) or str(temuan(x).get("owner_entity_id") or "")


def status_sesuai(baris: Dict[str, Any]) -> str:
    """Penyesuaian stok baris ini: "" belum, `PROSES` sudah dimulai, atau salah satu `SELESAI`."""
    return str(((baris or {}).get("adjustment") or {}).get("status") or "")


def pt_sesi(session: Dict[str, Any]) -> List[str]:
    """PT yang barangnya dihitung di sesi ini (tanpa barang sama sekali → PT sesinya)."""
    rc = session.get("roll_count") or {}
    pts = {_pemilik(i) or DEFAULT_ENTITY_ID for i in session.get("items") or []}
    pts |= {_pt_baris(e) for e in [*(rc.get("expected") or []), *(rc.get("scans") or [])]}
    pts.discard("")
    return sorted(pts) or [session.get("entity_id") or DEFAULT_ENTITY_ID]


def pt_berselisih(session: Dict[str, Any]) -> List[str]:
    """PT yang stoknya akan berubah bila opname per barang ini disetujui (barang yang sudah tuntas disesuaikan tidak lagi)."""
    by_id = {i["id"]: i for i in session.get("items") or []}
    return sorted({_pemilik(by_id[d["item_id"]]) or DEFAULT_ENTITY_ID for d in session.get("discrepancies") or []
                   if d.get("item_id") in by_id and abs(float(d.get("difference") or 0)) >= EPS
                   and status_sesuai(by_id[d["item_id"]]) not in SELESAI})


def penghitung(session: Dict[str, Any]) -> List[str]:
    """Orang yang menghitung (pengaju untuk kontrol dua orang): pengirim hitungan; opname per roll yang belum dikirim →
    semua yang memindai atau menghitung ulang di sesi ini."""
    if session.get("submitted_by_id") or session.get("submitted_by"):
        out = [session.get("submitted_by_id"), session.get("submitted_by")]
    else:
        out = [session.get("created_by_id"), session.get("created_by")]
    rc = session.get("roll_count") or {}
    for s in [*(rc.get("scans") or []), *((rc.get("missing_recounts") or {}).values())]:
        out += [s.get("by_id"), s.get("by")]
    return [x for x in dict.fromkeys(out) if x]


def pembuat_dan_penghitung(session: Dict[str, Any]) -> set:
    """Id orang yang membuat opname ini dan yang menghitung rollnya: yang perlu tahu bila opnamenya dibatalkan orang lain."""
    rc = session.get("roll_count") or {}
    return {session.get("created_by_id"), *(s.get("by_id") for s in [*(rc.get("scans") or []), *((rc.get("missing_recounts") or {}).values())])} - {None, ""}


async def periksa_wewenang(session: Dict[str, Any], actor: Dict[str, Any], pts: Iterable[str], *,
                           action: str = "approve", dua_orang: bool = True) -> None:
    """Aturan Persetujuan (`cycle_count`) dan kontrol dua orang (`stok_opname`) menurut SETIAP PT yang tersentuh — bukan
    hanya PT sesinya. 403 bila salah satu PT tidak mengizinkan akun ini memutus. `dua_orang=False` untuk penolakan."""
    from services import approval_policy_service as _aps
    from services import dual_control as _dc
    for pt in sorted({p for p in pts if p} or {session.get("entity_id") or DEFAULT_ENTITY_ID}):
        doc = {**session, "entity_id": pt}
        await _aps.guard_door("cycle_count", actor, doc=doc, action=action)
        if dua_orang:
            await _dc.tolak_bila_pelaku_sama("stok_opname", doc, actor, pt, pengaju=penghitung(session), tindakan=action)


async def wajib_semua_pt(session: Dict[str, Any], ctx: Any, tambahan: Iterable[str] = (), *,
                         aksi: str = "memutus opname ini") -> None:
    """Memutus satu sesi berarti memutus stok SEMUA PT yang dihitung di dalamnya: 403 bila akun ini tidak ditugaskan di
    salah satunya. Dinilai dari isi sesi, bukan dari pilihan PT di layar."""
    luar = sorted({*pt_sesi(session), *tambahan} - set(ctx.allowed_entity_ids or []) - {""})
    if luar:
        from services.work_labels import entity_names
        nama = await entity_names(luar)
        raise HTTPException(status_code=403, detail=(
            f"Opname ini berisi stok {', '.join(nama.get(x) or x for x in luar)}, di luar badan usaha Anda. Untuk {aksi} "
            "diperlukan akun yang ditugaskan di semua badan usaha di sesi ini."))


def untuk_pembaca(session: Dict[str, Any], ctx: Any) -> Dict[str, Any]:
    """Isi sesi yang boleh dibaca akun ini: peran yang bekerja per PT hanya melihat barang PT penugasannya; banyaknya
    barang PT lain disebut di `barang_pt_lain`. Akun yang ditugaskan di semua PT sesi (termasuk orang gudang) → apa adanya."""
    return untuk_pt(session, ctx.allowed_entity_ids)


async def untuk_cetak(session: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, Any]:
    """Isi sesi di atas kertas untuk akun ini = yang tampil di layarnya (`untuk_pembaca`)."""
    from entity_scope import allowed_entities_for
    from services.isi_opname import muat
    return untuk_pt(await muat(session), await allowed_entities_for(user))


def _terlihat(x: Dict[str, Any], boleh: Set[str]) -> bool:
    """Baris hitung ini boleh dibaca akun ber-PT `boleh`. Kode yang belum diisi belum milik siapa pun → terlihat; roll temuan
    sesi lama yang PT-nya tidak tercatat → tidak."""
    pt = _pt_baris(x)
    return pt in boleh if pt else not (x.get("adjustment") or {}).get("new_roll_id")


def untuk_pt(session: Dict[str, Any], pts: Optional[Iterable[str]]) -> Dict[str, Any]:
    """Saringan bersama layar dan cetakan: hanya barang milik `pts`."""
    boleh = set(pts or [])
    rc = session.get("roll_count") or {}
    if set(pt_sesi(session)) <= boleh:
        return session

    def _saring(rows: Any) -> List[Dict[str, Any]]:
        return [x for x in rows or [] if not _pemilik(x) or _pemilik(x) in boleh]
    out = {**session, **{k: _saring(session[k]) for k in ("items", "discrepancies") if isinstance(session.get(k), list)}}
    disembunyikan = len(session.get("items") or []) - len(out.get("items") or [])
    baris = {i["id"] for i in out.get("items") or [] if i.get("id")}
    if isinstance(session.get("exceptions"), list):
        out["exceptions"] = [x for x in session["exceptions"] if x.get("item_id") in baris]
    if session.get("hitung_ulang"):
        out["hitung_ulang"] = {**session["hitung_ulang"], "roll": _saring(session["hitung_ulang"].get("roll"))}
    if rc:
        semua = [*(rc.get("expected") or []), *(rc.get("scans") or [])]
        luar = [x for x in semua if not _terlihat(x, boleh)]
        lain = {str(x["roll_id"]) for x in luar if x.get("roll_id")}
        harap, pindai = [[x for x in rc.get(k) or [] if _terlihat(x, boleh)] for k in ("expected", "scans")]
        disembunyikan += len(lain) + sum(1 for x in luar if not x.get("roll_id"))
        out["roll_count"] = {**{k: v for k, v in rc.items() if k != "ops"}, "expected": harap, "scans": pindai,
                             **{k: {r: v for r, v in rc[k].items() if r not in lain}
                                for k in ("missing_recounts", "missing_adjustments") if isinstance(rc.get(k), dict)},
                             **{k: [o for o in rc[k] if o in boleh] for k in ("owners", "pt") if rc.get(k)}}
    return {**out, "barang_pt_lain": disembunyikan} if disembunyikan else out


def tanpa_pt_lain(row: Dict[str, Any], ctx: Any) -> Dict[str, Any]:
    """Baris DAFTAR sesi (tanpa isi): selisih barang PT di luar akses akun ini tidak ikut."""
    boleh = set(ctx.allowed_entity_ids or [])
    lain = {d.get("item_id") for d in row.get("discrepancies") or [] if _pemilik(d) and _pemilik(d) not in boleh}
    if not lain:
        return row
    return {**row, "discrepancies": [d for d in row["discrepancies"] if d.get("item_id") not in lain],
            **({"exceptions": [x for x in row["exceptions"] if x.get("item_id") not in lain]}
               if isinstance(row.get("exceptions"), list) else {})}


# ─── Penutupan yang terhenti di tengah ──────────────────────────────────────────────────────────────────────────────
def sudah_mulai(session: Dict[str, Any]) -> bool:
    """Sebagian stok sudah (atau sedang) disesuaikan oleh sesi ini → tidak boleh ditolak; penutupannya dilanjutkan."""
    rc = session.get("roll_count") or {}
    barang = any((i.get("adjustment") or {}).get("status") for i in session.get("items") or [])
    roll = any((s.get("adjustment") or {}).get("status") in ("applied", PROSES) for s in rc.get("scans") or [])
    return barang or roll or bool(rc.get("missing_adjustments")) or bool(rc.get("ops"))


def tahan_bila_diputus(session: Dict[str, Any]) -> None:
    """409 selama hasil sesi ini sedang diterapkan: membuka kembali atau menambah hitungan sekarang akan tertimpa, padahal
    stoknya sudah berubah. Kunci dari proses yang sudah mati diteruskan lewat tombol memutusnya."""
    from services import atomic_claim as saga
    kunci = session.get("saga_lock")
    if not kunci:
        return
    putus = saga.terhenti(kunci)
    if putus and "niat" in kunci:
        tombol = "Finalisasi & terapkan" if session.get("status") == "open" else "Setujui"
        raise HTTPException(status_code=409, detail=(
            f"Opname ini sudah mulai disetujui tetapi prosesnya terputus. Tekan {tombol} untuk menuntaskannya."))
    raise HTTPException(status_code=409, detail=(
        f"Opname ini sedang disetujui{' oleh ' + kunci['by'] if kunci.get('by') else ''}. "
        + ("Prosesnya terputus: minta Admin melepas kuncinya di Pengaturan › Kunci Saga." if putus else
           "Tunggu sebentar, lalu muat ulang untuk melihat hasilnya.")))


# ─── Hitungan yang baru terkirim belakangan dari antrean HP (G7-T2) ──────────────────────────────────────────────────
def tolak_hitungan_lama(sebutan: str, dibuat: Optional[str], diminta: str) -> None:
    """409 bila hitungan `sebutan` dibuat (`idempotency.dibuat_pada`) sebelum barangnya diminta dihitung ulang (`diminta`), atau
    tidak diketahui kapan dibuatnya: yang mengisi hitungan ulang hanya hitungan yang dilakukan sesudahnya."""
    if dibuat is None or dibuat < diminta:
        raise _hitung_lagi(f"{sebutan} diminta dihitung lagi sesudah hitungan ini dibuat, jadi hitungan ini tidak dipakai. "
                           "Hitung lagi barangnya.")


def diminta_ulang(session: Dict[str, Any], scan: Dict[str, Any]) -> str:
    """Saat hitungan roll ini diminta diulang, atau "" bila tidak. Rollnya diminta dihitung lagi saat diterapkan, atau sesinya
    dibuka kembali sesudah ia dihitung: pindaian baru menggantikannya, sekali tiap kali diminta. Yang stoknya sudah atau sedang
    disesuaikan opname ini tidak digantikan; selisih sesudahnya dihitung di opname baru."""
    if f"scan_{scan.get('roll_id')}" in ((session.get("roll_count") or {}).get("ops") or {}):
        return ""
    if status_sesuai(scan) == "recount":
        return scan["adjustment"].get("at") or "0"
    dibuka = session.get("reopened_at") or ""
    dihitung = scan.get("dibuat_at") or scan.get("at") or ""
    return dibuka if scan.get("roll_id") and status_sesuai(scan) in ("", "exception") and dihitung < dibuka else ""


def hitungan_kedua(session: Dict[str, Any], lama: Dict[str, Any], baru: Dict[str, Any]) -> bool:
    """PP-18 (PG-930, 931) — roll yang sudah dihitung dipindai lagi dan hasilnya berbeda, selama opnamenya belum dikirim: hitungan baru yang dipakai, yang
    lama tinggal di `riwayat`. Pindaian ulang yang isinya sama, atau tanpa ukuran di rak yang sama, tetap pindaian ganda."""
    if not lama.get("roll_id") or status_sesuai(lama) or f"scan_{lama['roll_id']}" in ((session.get("roll_count") or {}).get("ops") or {}):
        return False
    ukur = baru.get("measured_qty")
    beda_ukur = ukur is not None and (lama.get("measured_qty") is None and abs(_angka(ukur) - _angka(lama.get("live_qty"))) > EPS
                                      or lama.get("measured_qty") is not None and abs(_angka(ukur) - _angka(lama["measured_qty"])) > EPS)
    if ukur is None and lama.get("measured_qty") is not None:      # tidak menghilangkan ukuran yang sudah dicatat
        return False
    return beda_ukur or baru["bin_id"] != lama.get("bin_id") or baru.get("tag", "ok") != (lama.get("tag") or "ok")


def kalimat_diganti(lama: Dict[str, Any], baru: Dict[str, Any]) -> str:
    from services.pdf_resolvers import fmt_num
    ukuran = lambda x: f"{fmt_num(_angka(x['measured_qty']))} {baru.get('unit') or ''}".strip() if x.get("measured_qty") is not None else "tidak diukur"  # noqa: E731
    beda = [f"{ukuran(lama)} menjadi {ukuran(baru)}"] if lama.get("measured_qty") != baru.get("measured_qty") else ["raknya diganti" if lama.get("bin_id") != baru.get("bin_id") else "keadaan labelnya diganti"]
    return f"{baru.get('roll_no') or baru.get('code')} sudah pernah dihitung{' oleh ' + lama['by'] if lama.get('by') else ''}. Yang dipakai hitungan terakhir: {beda[0]}."


def pastikan_diukur(lama: Dict[str, Any], baru: Dict[str, Any]) -> None:
    """409 bila hitungan lama mencatat panjang yang berbeda dan pindaian penggantinya tanpa ukuran: selisihnya tidak boleh
    hilang diam-diam."""
    ukur = lama.get("measured_qty")
    if baru.get("measured_qty") is None and ukur is not None and abs(_angka(ukur) - _angka(lama.get("live_qty"))) > EPS:
        satuan = {"meter": "m"}.get(baru.get("unit") or "", baru.get("unit") or "")
        raise _hitung_lagi(f"{baru.get('roll_no') or baru.get('code')} sebelumnya diukur " + f"{_angka(ukur):g} {satuan}".strip().replace(".", ",")
                           + ", beda dengan catatan. Ukur lagi, isi panjangnya, lalu pindai.")


async def tolak_bila_roll_berubah(scan: Dict[str, Any], kinds: Iterable[str], dibuat: Optional[str]) -> None:
    """409 bila hitungan ini berbeda dengan catatan stok karena rollnya sendiri berubah sesudah dihitung (dipotong, dipindah,
    keluar): menerapkannya akan mengembalikan keadaan yang sudah lewat. Hitungan yang cocok dengan catatan kini diterima."""
    if not dibuat or not scan.get("roll_id") or not PERLU_DITERAPKAN & set(kinds):
        return
    rid = scan["roll_id"]
    if await db.inventory_rolls.find_one({"id": rid, "updated_at": {"$gt": dibuat}}, {"_id": 1}) \
            or await db.inventory_movements.find_one({"roll_id": rid, "timestamp": {"$gt": dibuat}}, {"_id": 1}):
        raise _hitung_lagi(f"{scan.get('roll_no') or scan.get('code')} berubah sesudah dihitung (dipotong, dipindah, atau dipakai), "
                           "jadi hitungan ini tidak dipakai. Hitung lagi rollnya.")


def _hitung_lagi(kalimat: str) -> HTTPException:
    """Kode `HITUNG_LAGI` dikenali antrean HP: tidak menawarkan Kirim lagi, dan pindaian baru menggantikannya."""
    return HTTPException(status_code=409, detail={"code": "HITUNG_LAGI", "message": kalimat})


async def untuk_dihitung_ulang(session: Dict[str, Any]) -> tuple:
    """(barang sesi sesudah dibuka kembali, SKU yang harus dihitung lagi). Barang yang stoknya sudah atau sedang disesuaikan
    opname ini tetap apa adanya, jadi tidak akan disesuaikan dua kali. Barang lain yang stoknya bergerak sejak dihitung
    mendapat angka sistem baru dan wajib dihitung lagi; sisanya memakai hitungan yang sudah ada."""
    from services.stock_count_service import scope_qty
    items, ulang = [], []
    for item in session.get("items") or []:
        if not status_sesuai(item):
            kini = await scope_qty(item["product_id"], session["warehouse_id"], _pemilik(item) or DEFAULT_ENTITY_ID,
                                   item.get("bin_id") or "")
            if abs(kini - float(item.get("expected_qty", 0) or 0)) > EPS:
                item = {**item, "expected_qty": kini, "expected_snapshot_at": now_iso(), "actual_qty": None,
                        "status": "pending", "recount_no": int(item.get("recount_no") or 0) + 1}
                ulang.append(item.get("sku") or item["product_id"])
        items.append(item)
    return items, ulang


def sebab_ditolak(exc: Exception) -> str:
    """Sebab yang memang ditulis untuk dibaca orang (penolakan aturan, periode tutup, jurnal). Galat lain hanya di catatan
    server: teksnya bahasa mesin."""
    from services.gl_service import ClosedPeriodError, JournalValidationError
    detail = getattr(exc, "detail", None)
    if isinstance(exc, HTTPException):
        return str(detail.get("message") or "" if isinstance(detail, dict) else detail or "")
    return str(exc) if isinstance(exc, (ClosedPeriodError, JournalValidationError)) else ""


async def catat_terhenti(session_id: str, sebab: str, actor: str, token: str = "") -> None:
    """Catatan di sesi (dibaca layar opname) mengapa penutupannya belum tuntas. `token` = hanya selama kunci itu masih terpasang: sesi yang
    status akhirnya sudah tertulis tidak ikut bertanda."""
    await db[COLL].update_one({"id": session_id, **({"saga_lock.token": token} if token else {})}, {"$set": {"terhenti": {
        "at": now_iso(), "by": actor, "sebab": sebab[:300]}, "updated_at": now_iso()}})


async def terhenti(session_id: str, token: str, exc: Exception, actor: str) -> HTTPException:
    """Galat di tengah penerapan: catat sebabnya, lepas kunci sesi, dan kembalikan 409 yang meminta menekan lagi. Aman
    karena setiap langkahnya bisa diulang tanpa menggandakan stok maupun jurnal."""
    from services import atomic_claim as saga
    logger.exception("[opname] penutupan %s terhenti di tengah", session_id)
    sebab = sebab_ditolak(exc) or "ada gangguan di sistem saat menyimpan. Bila terus berulang, hubungi Admin."
    await catat_terhenti(session_id, sebab, actor, token)
    await saga.release(COLL, session_id, token)
    return HTTPException(status_code=409, detail=(
        "Penutupan opname terhenti di tengah: sebagian stok sudah disesuaikan, sisanya belum. Tekan lagi tombol yang sama "
        f"untuk melanjutkan sisanya. Sebabnya: {sebab[:200]}"))


def _baris(pt: str) -> Dict[str, Any]:
    return {"entity_id": pt, "dihitung": 0, "cocok": 0, "salah_tempat": 0, "selisih": 0, "lebih": 0.0, "kurang": 0.0, "hilang": 0,
            "temuan": 0, "belum_ketemu": 0, "tertahan": 0, "journal_ids": []}


# ─── Hasil hitungan ─────────────────────────────────────────────────────────────────────────────────────────────────
def _angka(x: Any) -> float:
    return round(float(x or 0), 2)


def _hasil_barang(session: Dict[str, Any], it: Dict[str, Any], putus: bool) -> Dict[str, Any]:
    rencana, adj = _angka(float(it.get("actual_qty") or 0) - float(it.get("expected_qty") or 0)), it.get("adjustment") or {}
    beda = _angka(adj.get("applied")) if putus and adj else rencana
    keadaan = "tertahan" if abs(beda - rencana) > EPS else "selisih" if abs(beda) > EPS else "cocok"
    return {"pt": _pemilik(it) or session.get("entity_id") or DEFAULT_ENTITY_ID, "kode": it.get("sku") or "", "product_id": it.get("product_id"),
            "unit": it.get("unit") or "", "sistem": _angka(it.get("expected_qty")), "hitung": _angka(it.get("actual_qty")), "beda": beda,
            "keadaan": keadaan, "jurnal": adj.get("journal_id") or ""}


def _hasil_pindai(ln: Dict[str, Any], putus: bool) -> Dict[str, Any]:
    kinds, adj, ukur = set(ln.get("kinds") or []), ln.get("adjustment") or {}, ln.get("measured_qty")
    terap = adj.get("status") == "applied"
    row = {"pt": _pt_baris(ln), "kode": ln.get("roll_no") or ln.get("code") or "", "product_id": ln.get("product_id"), "unit": ln.get("unit") or "",
           "sistem": _angka(ln.get("live_qty")), "hitung": _angka(ln.get("live_qty") if ukur is None else ukur), "tidak_diukur": ukur is None, "beda": 0.0, "pesan": adj.get("message") or "",
           "label": bool({"tag_damaged", "unreadable"} & kinds), "jurnal": adj.get("journal_id") or "", "roll_baru": adj.get("new_roll_no") or ""}
    if not ln.get("roll_id"):   # kode yang tidak dikenal sistem
        t = temuan(ln)
        row.update({"product_id": t.get("product_id"), "sistem": None, "unit": t.get("unit") or row["unit"],
                    "hitung": None if ukur is None else row["hitung"], "tidak_diukur": False})
        if t.get("bukan_roll"):
            return {**row, "keadaan": "bukan_roll", "hitung": diukur(ln), "pesan": t.get("alasan") or ""}
        if not t.get("owner_entity_id") or (putus and not terap):
            return {**row, "keadaan": "kode"}
        qty = _angka(t.get("qty") or ukur)
        return {**row, "keadaan": "temuan", "hitung": qty, "beda": qty}
    if adj.get("status") == "dilewati":      # PP-18 (PG-916) — keluar sesudah dihitung
        return {**row, "keadaan": "keluar"}
    if putus and PERLU_DITERAPKAN & kinds and not terap:
        return {**row, "keadaan": "tertahan"}
    if terap:
        row["beda"] = _angka(adj.get("qty_diff"))
    elif "qty_diff" in kinds:
        row["beda"] = _angka(float(ukur) - float(ln.get("live_qty") or 0))
    return {**row, "keadaan": "selisih" if abs(row["beda"]) > EPS else "salah_tempat" if SALAH_TEMPAT & kinds else "cocok"}


def _hasil_hilang(m: Dict[str, Any], putus: bool) -> Dict[str, Any]:
    adj, qty = m.get("adjustment") or {}, _angka(m.get("qty"))
    row = {"pt": _pemilik(m), "kode": m.get("roll_no") or "", "product_id": m.get("product_id"), "unit": m.get("unit") or "", "sistem": qty,
           "hitung": None, "beda": 0.0, "jurnal": adj.get("journal_id") or ""}
    if adj.get("status") == "applied":
        return {**row, "keadaan": "hilang", "hitung": 0.0, "beda": -_angka(adj.get("written_off"))}
    if not m.get("recount"):
        return {**row, "keadaan": "belum_ketemu"}
    if putus:
        return {**row, "keadaan": "tertahan", "hitung": 0.0, "pesan": "Masih dipesan atau sedang dipindah."}
    return {**row, "keadaan": "hilang", "hitung": 0.0, "beda": -qty}


def baris_hasil(session: Dict[str, Any], rec: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Satu baris per barang atau roll yang dihitung. `hitung` roll yang ketemu tetapi panjangnya tidak diukur = catatan sistemnya
    (`tidak_diukur`). `beda` = perubahan stoknya: sesudah disetujui yang benar-benar diterapkan,
    sebelumnya yang akan diterapkan. `rec` = hasil `stock_count_roll_service.reconcile`.

    `keadaan`: `cocok`, `salah_tempat`, `selisih`, `hilang` (sudah dicari ulang, keluar dari stok), `temuan` (roll baru dari kode
    tak dikenal); dan yang TIDAK mengubah stok: `belum_ketemu`, `kode` (belum diisi produk dan PT-nya), `bukan_roll`, `keluar`
    (pergi sesudah dihitung, PP-18), `tertahan` (ditolak aturan saat diterapkan)."""
    putus = session.get("status") in DIPUTUS
    rows = [_hasil_barang(session, it, putus) for it in session.get("items") or [] if it.get("status") == "counted"]
    rows += [_hasil_pindai(ln, putus) for ln in (rec or {}).get("lines") or []]
    return rows + [_hasil_hilang(m, putus) for m in (rec or {}).get("missing") or []]


def keterangan(b: Dict[str, Any], putus: bool) -> str:
    """Kalimat satu baris `baris_hasil` untuk kertasnya. `putus` = sesinya sudah disetujui."""
    pesan = b.get("pesan") or ""
    teks = {"cocok": "Cocok, tidak diukur" if b.get("tidak_diukur") else "Cocok", "selisih": "Stok disesuaikan" if putus else "Selisih",
            "salah_tempat": "Dipindah ke rak tempat ditemukan" if putus else "Ditemukan di rak lain",
            "hilang": "Hilang, keluar dari stok" if putus else "Hilang, sudah dicari ulang",
            "temuan": f"Roll temuan, menjadi {b['roll_baru']}" if b.get("roll_baru") else "Roll temuan",
            "keluar": pesan or "Keluar sesudah dihitung", "belum_ketemu": "Belum ketemu", "kode": "Kode belum dikenali", "bukan_roll": f"Bukan roll. {pesan}".strip(),
            "tertahan": f"Belum diterapkan. {pesan}".strip()}[b["keadaan"]]
    return f"{teks}. Label perlu dicetak ulang" if b.get("label") else teks


def ringkas(session: Dict[str, Any], rec: Optional[Dict[str, Any]] = None, baris: Optional[List[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """`baris_hasil` dikelompokkan per PT pemilik barang: `dihitung`, `cocok`, `salah_tempat`, `selisih` (barang/roll yang stoknya
    berubah), `lebih` & `kurang` (panjang), `hilang`, `temuan`, `belum_ketemu`, `tertahan` (roll), `journal_ids`. Tanpa nilai
    rupiah: ringkasan ini dibaca petugas gudang."""
    rows: Dict[str, Dict[str, Any]] = {p: _baris(p) for p in pt_sesi(session)}
    for b in baris_hasil(session, rec) if baris is None else baris:
        if not b["pt"]:   # kode yang belum diisi, atau roll PT di luar akses pemindainya
            continue
        row, k = rows.setdefault(b["pt"], _baris(b["pt"])), b["keadaan"]
        if k not in ("belum_ketemu", "hilang"):
            row["dihitung"] += 1
        if k in row:
            row[k] += 1
        if k in ("hilang", "temuan") or (k == "tertahan" and abs(b["beda"]) > EPS):
            row["selisih"] += 1
        sisi = "lebih" if b["beda"] > 0 else "kurang"
        row[sisi] = round(row[sisi] + abs(b["beda"]), 2)
        if b["jurnal"]:
            row["journal_ids"].append(b["jurnal"])
    return [rows[k] for k in sorted(rows)]


def tindak_lanjut(session: Dict[str, Any], rec: Dict[str, Any], lanjutan: str = "", baris: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Yang tidak diselesaikan opname per roll ini, beserta kalimatnya untuk semua layar dan kertas: `belum_ketemu`, `kode` (kode
    belum diisi), `tertahan`, `label` (perlu cetak ulang), `bukan_roll` (kode yang ditutup, rinciannya di `ditutup`). `lanjutan` =
    nama opname hitung ulang yang meneruskannya."""
    baris = baris_hasil(session, rec) if baris is None else baris
    n = {k: sum(1 for b in baris if b["keadaan"] == k) for k in ("belum_ketemu", "kode", "tertahan", "keluar")}
    n["label"] = sum(1 for b in baris if b.get("label"))
    tutup = ditutup(session)
    n["bukan_roll"], ukur = len(tutup), sum(1 for x in tutup if x["diukur"])
    putus, kirim = session.get("status") in DIPUTUS, session.get("status") == "submitted"
    kalimat: List[str] = []
    if putus or kirim:
        sisa = " dan ".join(x for x in (f"{n['belum_ketemu']} roll belum ketemu" if n["belum_ketemu"] else "",
                                        f"{n['kode']} kode belum diisi produk dan PT-nya" if n["kode"] else "") if x)
        if sisa:
            kalimat.append(f"{sisa}: stoknya {'tidak berubah' if putus else 'tidak berubah saat disetujui'}"
                           + (f", dilanjutkan di opname {lanjutan}." if lanjutan else "." if putus else ", dilanjutkan di opname hitung ulang."))
        if n["tertahan"]:
            kalimat.append(f"{n['tertahan']} roll belum bisa disesuaikan. Sebabnya tertulis di rollnya.")
        if n["keluar"]:
            kalimat.append(f"{n['keluar']} roll keluar dari gudang sesudah dihitung, jadi dilewati.")
        if tutup:
            kalimat.append(f"{len(tutup)} kode ditutup sebagai bukan roll dan tidak masuk stok" + (f", {ukur} di antaranya sempat diukur." if ukur else "."))
        if n["label"]:
            kalimat.append(f"{n['label']} label rusak atau tidak terbaca, perlu dicetak ulang.")
    elif n["kode"]:
        kalimat.append(f"{n['kode']} kode tidak dikenal belum diisi produk dan PT-nya. Isi supaya rollnya masuk stok.")
    return {**n, "ditutup": tutup, "kalimat": " ".join(kalimat)}


#: Baris yang dikirim ke layar tanpa diminta per halaman. Di bawahnya layar memegang semuanya, seperti sebelumnya.
BARIS_LAYAR = 400
_TANPA_UBAH_STOK = frozenset({"wrong_address", "foreign", "tag_damaged", "unreadable", "moved_after_cutoff"})


def kelompok(asal: str, b: Dict[str, Any]) -> str:
    """Kelompok satu baris di HP: `selisih` (stoknya berubah), `hilang` (belum ketemu), `catatan` (salah rak atau label), `cocok`; ""
    = bergerak sesudah hitung dimulai, tidak ditampilkan di situ."""
    if asal != "lines":
        return "" if asal != "missing" else "selisih" if b.get("recount") or b.get("adjustment") else "hilang"
    beda = set(b.get("kinds") or []) - {"matched", "delta_in"}
    return "cocok" if not beda else "selisih" if beda - _TANPA_UBAH_STOK else "catatan"


def untuk_layar(rec: Dict[str, Any], halaman: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """PP-05 (PG-913) — hasil `reconcile` yang dikirim ke layar. Angkanya selalu atas SEMUA roll; barisnya paling banyak `BARIS_LAYAR`
    (`baris.has_more`), sisanya diminta per halaman. Yang perlu ditindak didahulukan: kode tak dikenal, selisih, lalu yang belum ketemu.

    `halaman` {page, page_size, q, keadaan, kelompok} → satu halaman `items` (tiap baris membawa `asal`), tanpa ketiga daftarnya."""
    if not rec.get("enabled"):
        return rec
    asal = ("lines", "missing", "moved_after_cutoff")
    semua = [(a, b) for a in asal for b in rec.get(a) or []]
    n = {k: 0 for k in ("selisih", "hilang", "catatan", "cocok")}
    for a, b in semua:
        if k := kelompok(a, b):
            n[k] += 1
    rec = {**rec, "kelompok": n, "belum_diisi": sum(1 for b in rec["lines"] if not b.get("roll_id") and status_sesuai(b) != "applied"
                                                  and not ((t := temuan(b)).get("owner_entity_id") or t.get("bukan_roll")))}
    if halaman is None:
        rec["baris"] = {"total": len(semua), "has_more": len(semua) > BARIS_LAYAR}
        if len(semua) <= BARIS_LAYAR:
            return rec
        urut = {"selisih": 0, "catatan": 1, "hilang": 2, "cocok": 3}
        ambil = sorted(semua, key=lambda x: (bool(x[1].get("roll_id")), urut.get(kelompok(*x), 4)))[:BARIS_LAYAR]
        return {**rec, **{a: [b for x, b in ambil if x == a] for a in asal}}
    q, keadaan, kel = (halaman.get("q") or "").strip().lower(), halaman.get("keadaan") or "", halaman.get("kelompok") or ""
    if kel == "cocok":   # yang baru dipindai di atas
        semua.reverse()
    cocok = [(a, b) for a, b in semua if (not keadaan or keadaan in (b.get("kinds") or [a]))
             and (not kel or kelompok(a, b) == kel) and (not q or q in f"{b.get('roll_no') or ''} {b.get('code') or ''}".lower())]
    awal, ukuran = (halaman["page"] - 1) * halaman["page_size"], halaman["page_size"]
    from pagination import envelope
    return {**{k: v for k, v in rec.items() if k not in asal},
            **envelope([{**b, "asal": a} for a, b in cocok[awal:awal + ukuran]], len(cocok), halaman["page"], ukuran)}


def sisa_hitung_ulang(session: Dict[str, Any], rec: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """PP-05 — roll yang diminta dihitung lagi saat hasilnya diterapkan (`hitung_ulang` di sesinya) dan belum dihitung lagi sampai sekarang."""
    catatan = session.get("hitung_ulang")
    if not catatan or session.get("status") != "open":
        return None
    belum = {ln.get("roll_no") or ln.get("code") for ln in rec.get("lines") or [] if ln.get("hitung_lagi")} \
        | {m.get("roll_no") or m.get("roll_id") for m in rec.get("missing") or [] if status_sesuai(m) != "applied"}
    roll = [r["roll_no"] for r in catatan.get("roll") or [] if r.get("roll_no") in belum]
    return {"at": catatan.get("at"), "by": catatan.get("by"), "jumlah": len(roll), "roll": roll} if roll else None


async def lanjutan(session: Dict[str, Any]) -> Dict[str, Any]:
    """{id, name, status} opname hitung ulang yang meneruskan sesi ini; {} bila tidak ada."""
    sid = session.get("followup_session_id")
    return (await db[COLL].find_one({"id": sid}, {"_id": 0, "id": 1, "name": 1, "status": 1}) or {}) if sid else {}


async def rincian_hasil(session: Dict[str, Any], rec: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Bagian hasil yang sama untuk semua layar: `per_pt`, dan untuk opname per roll `tindak_lanjut` serta `lanjutan`."""
    from services import isi_opname
    terus = await lanjutan(session) if rec else {}

    def hitung() -> Dict[str, Any]:
        baris = baris_hasil(session, rec)
        out: Dict[str, Any] = {"per_pt": ringkas(session, rec, baris)}
        if rec:
            out.update({"lanjutan": terus or None, "hitung_ulang": sisa_hitung_ulang(session, rec), "tindak_lanjut": tindak_lanjut(session, rec, terus.get("name") or "", baris)})
        return out
    # PP-05 — puluhan ribu roll dihitung di utas lain, supaya orang lain di aplikasi tidak ikut menunggu
    besar = len((rec or {}).get("lines") or []) + len((rec or {}).get("missing") or []) > isi_opname.BATAS_SATU_DOKUMEN
    return await asyncio.to_thread(hitung) if besar else hitung()
