"""KF-T6 — satu pembantu untuk kontrol "harus dua orang" (`docs/blueprint/unit/KF-T6.md`, `02_STANDAR.md` §2.3).

Setiap aturan "pengaju tidak boleh memutuskan sendiri" membaca tempat yang sama:

  butuh_orang_kedua(aksi, PT, nominal)  → apakah aksi ini di PT ini (pada nominal ini) butuh orang kedua
  pelaku_sama(dokumen, aktor, pengaju)  → apakah aktor = pengaju dokumen
  tolak_bila_pelaku_sama(...)           → 403 bila butuh orang kedua dan aktor = pengaju (kecuali pelaku boleh
                                           memutus sendiri — tiap kejadian dicatat di jejak)

G2-C1 (keputusan pemilik M7 b dan O0-1, 29 Nov) — "boleh memutus sendiri" tidak lagi dari nama peran Admin, tetapi dari
salah satu jalan (`alasan_putus_sendiri`), keduanya tidak berlaku untuk aksi di daftar selalu-dua-orang:
  1. IZIN putus sendiri: peran pelaku memegang `putus_sendiri.<aksi>` (bawaan Admin; bisa diberikan ke peran lain) dan
     `kontrol.admin_boleh_sendiri` (kunci lama; arti kini "izin putus sendiri berlaku") ya di PT itu;
  2. SATU-SATUNYA PEMEGANG IZIN: tidak ada orang lain (aktif, ditugaskan di PT dokumen) yang perannya memegang izin
     memutus aksi itu (`config_catalog_kontrol.izin_putus`) dan `kontrol.satu_pemegang_boleh_sendiri` ya.

Nilainya dari Pusat Pengaturan (`config_catalog_kontrol.py`): `kontrol.<aksi>.min_orang` ("1"/"2"),
`kontrol.<aksi>.batas_nominal` (di atas nilai ini selalu dua orang), `kontrol.admin_boleh_sendiri`,
`kontrol.satu_pemegang_boleh_sendiri`, `kontrol.admin_tetap_dua_orang` (daftar aksi yang selalu dua orang). Berlapis
grup → PT.
"""
import logging
from typing import Any, Dict, Iterable, List, Optional

from fastapi import HTTPException

import config_registry as registry
from config_catalog_kontrol import (AKSI_BY_ID, BAGIAN, K_ADMIN_BOLEH, K_ADMIN_TETAP, K_SATU_PEMEGANG, KONTROL_AKSI,
                                    izin_putus, kunci_batas, kunci_min_orang)
from services.config_resolver import value_of

logger = logging.getLogger(__name__)

#: Jejak sebelum G2-C1 (pengecualian nama peran Admin). Baris lama di `approval_matrix_log` tetap memakai teks ini.
OUTCOME_ADMIN = "diputuskan sendiri oleh admin"
#: G2-C1 — dua jalan memutus sendiri, dicatat apa adanya di jejak persetujuan (`outcome`, `reasons[0].code`).
ALASAN_IZIN, ALASAN_SATU = "izin_putus_sendiri", "satu_pemegang"
OUTCOME_IZIN = "diputuskan sendiri — izin putus sendiri"
OUTCOME_SATU = "diputuskan sendiri — satu-satunya pemegang izin"
_SEBAB = {ALASAN_IZIN: "memegang izin memutuskan dokumen sendiri",
          ALASAN_SATU: "satu-satunya pemegang izin memutus di PT ini"}
LETAK_PENGATURAN = "Pengaturan › Persetujuan › Kontrol dua orang"


def _aksi(aksi: str) -> Dict[str, Any]:
    if aksi not in AKSI_BY_ID:
        raise KeyError(f"Aksi kontrol dua orang tidak dikenal: {aksi!r}")
    return AKSI_BY_ID[aksi]


async def _nilai(key: str, entity_id: str) -> Any:
    """Nilai efektif berlapis grup → PT. Galat baca = bawaan registry (`02` §2.2, KF-06)."""
    try:
        return await value_of(key, {"entity_id": entity_id or ""})
    except Exception as exc:  # noqa: BLE001 — kontrol tidak boleh mati karena galat baca; bawaan registry
        logger.warning("[dual_control] %s gagal dibaca, pakai bawaan: %s", key, exc)
        return registry.require(key)["default"]


def _angka(v: Any) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


async def butuh_orang_kedua(aksi: str, entity_id: str, nominal: float = 0.0, *,
                            batas: Optional[float] = None) -> bool:
    """True bila `kontrol.<aksi>.min_orang` untuk PT itu = "2", atau `batas_nominal` > 0 dan `nominal` di atasnya.

    PK-38 — `batas` (opsional) = batas nominal yang sudah dibaca pemanggil (mis. `ar_reduction_guard.batas`, yang
    memakai kunci lama sebagai cadangan selama kunci baru belum diisi); tanpa itu dibaca dari `kontrol.<aksi>.batas_nominal`.
    Aksi tak dikenal → `KeyError` (salah ketik di titik pasang harus ketahuan, bukan diam-diam lolos)."""
    a = _aksi(aksi)
    if str(await _nilai(kunci_min_orang(aksi), entity_id)).strip() == "2":
        return True
    if a["punya_nominal"]:
        nilai_batas = _angka(batas) if batas is not None else _angka(await _nilai(kunci_batas(aksi), entity_id))
        if nilai_batas > 0 and _angka(nominal) > nilai_batas:
            return True
    return False


async def nilai_aksi(aksi: str, entity_id: str) -> Dict[str, Any]:
    """Nilai efektif satu aksi untuk satu PT — untuk layar yang memberi tahu SEBELUM dikirim (mis. catatan "Di atas
    Rp …" di form kas). Keputusan tetap `butuh_orang_kedua`. → `{"min_orang": "1"|"2", "batas_nominal": float | None}`
    (`None` = aksi tanpa nominal). Kas & Bank 2 (Tugas 4)."""
    a = _aksi(aksi)
    min_orang = str(await _nilai(kunci_min_orang(aksi), entity_id)).strip()
    batas = _angka(await _nilai(kunci_batas(aksi), entity_id)) if a["punya_nominal"] else None
    return {"min_orang": min_orang, "batas_nominal": batas}


#: G2-D (4c) — sebab keputusan "butuh orang kedua" di potret: jumlah orang "2" · nominal di atas batas · aturan tambahan
#: yang dinilai pemanggil (mis. `batas_harian` kas keluar manual). "" = tidak butuh orang kedua.
SEBAB_JUMLAH, SEBAB_BATAS = "jumlah_orang", "batas_nominal"


async def potret_keputusan(aksi: str, entity_id: str, nominal: float = 0.0, *, dua_orang: Optional[bool] = None,
                           sebab: str = "") -> Dict[str, Any]:
    """G2-D (4c; audit 09-NL-04) — POTRET keputusan "butuh orang kedua" untuk disimpan dokumen SAAT DIAJUKAN
    (`02_STANDAR.md` §2.3 "Potret keputusan"). Pemutus memakai `dua_orang_dari(potret)` sebagai `dua_orang=` pada
    `periksa`/`tolak_bila_pelaku_sama`, jadi mengubah jumlah orang atau batas sesudahnya tidak menggeser dokumen itu.

    `dua_orang` (opsional) = penilaian pemanggil yang memakai aturan tambahan (wajib menyebut `sebab`); tanpa itu dinilai
    `butuh_orang_kedua` (logika tidak berubah). → `{aksi, dua_orang, min_orang, batas_nominal (None = aksi tanpa
    nominal), nominal, sebab, dinilai_pada}`."""
    from core_utils import now_iso
    n = await nilai_aksi(aksi, entity_id)
    dua = bool(dua_orang) if dua_orang is not None else await butuh_orang_kedua(aksi, entity_id, nominal)
    if dua and not sebab:
        sebab = SEBAB_JUMLAH if n["min_orang"] == "2" else SEBAB_BATAS
    return {"aksi": aksi, "dua_orang": dua, "min_orang": n["min_orang"], "batas_nominal": n["batas_nominal"],
            "nominal": round(_angka(nominal), 2), "sebab": sebab if dua else "", "dinilai_pada": now_iso()}


def dua_orang_dari(potret: Optional[Dict[str, Any]]) -> Optional[bool]:
    """Keputusan "butuh orang kedua" dari potret dokumen; None bila dokumen tidak berpotret (dokumen lama → pemutus
    menilai dari pengaturan sekarang, seperti sebelum G2-D)."""
    if isinstance(potret, dict) and "dua_orang" in potret:
        return bool(potret["dua_orang"])
    return None


def _milik(aktor: Dict[str, Any]) -> set:
    return {str((aktor or {}).get(k) or "").strip().lower() for k in ("id", "name", "email")} - {""}


def pelaku_sama(dokumen: Dict[str, Any], aktor: Dict[str, Any],
                pengaju: Optional[Iterable[str]] = None) -> bool:
    """Apakah aktor = pengaju dokumen. Dengan `pengaju` (id, nama, atau email): dicocokkan dengan id/nama/email aktor.
    Tanpa itu: kolom pengaju baku dokumen (`approval_matrix_service.is_requester`)."""
    if pengaju is None:
        from services import approval_matrix_service as amx  # impor lokal: amx.guard memanggil modul ini
        return amx.is_requester(dokumen or {}, aktor or {})
    mine = _milik(aktor)
    theirs = {str(p).strip().lower() for p in pengaju if p is not None and str(p).strip()}
    return bool(mine and theirs and (mine & theirs))


def pesan_tolak(aksi: str, sebab: str = "") -> str:
    """`sebab` — kenapa orang ini tidak boleh memutus, bila bukan karena ia yang mengajukan (mis. ia yang menaikkan nilainya)."""
    return (f"{_aksi(aksi)['label']} harus diputuskan orang lain: {sebab or 'Anda yang mengajukannya'}. Minta rekan yang "
            f"berwenang. Admin dapat mengubah aturan ini di {LETAK_PENGATURAN}.")


#: G2-C1 (M7 b) — sumber daya izin "memutuskan dokumen sendiri"; satu aksi per aksi kontrol (`permissions_config`).
IZIN_PUTUS_SENDIRI = "putus_sendiri"


async def punya_izin_putus_sendiri(aktor: Dict[str, Any], aksi: str) -> bool:
    """G2-C1 — apakah PERAN aktor memegang izin `putus_sendiri.<aksi>` (bawaan Admin; bisa diberikan ke peran lain di
    Peran & Hak Akses). Satu-satunya pemeriksa izin ini (penjaga INV-PERM-01 `DINAMIS`)."""
    from dependencies import has_permission
    _aksi(aksi)
    return await has_permission(aktor or {}, "putus_sendiri", aksi)


async def selalu_dua_orang(aksi: str, entity_id: str) -> bool:
    """Aksi di daftar `kontrol.admin_tetap_dua_orang` (label: "Aksi yang selalu dua orang") untuk PT itu."""
    tetap = await _nilai(K_ADMIN_TETAP, entity_id) or []
    return aksi in {str(x).strip() for x in (tetap if isinstance(tetap, list) else [])}


async def pemegang_lain(aksi: str, entity_id: str, aktor: Dict[str, Any], izin: Optional[Iterable[Any]] = None) -> int:
    """G2-C1 (O0-1) — jumlah orang SELAIN aktor yang berwenang memutus `aksi` di PT `entity_id`: akun aktif yang
    perannya memegang salah satu izin `izin_putus(aksi)` (matriks izin yang berlaku) dan PT itu termasuk PT yang boleh
    ia operasikan (`entity_scope.allowed_entities_for`; peran lintas PT terhitung di semua PT). `entity_id` kosong =
    semua PT. `izin` (PP-14) = izin pintu yang sedang dipakai, bila aksinya punya beberapa pintu berizin lain (bayar hutang)."""
    from db import db
    from dependencies import permission_matrix
    from entity_scope import allowed_entities_for
    pairs = tuple(izin) if izin else izin_putus(aksi)
    roles = []
    for rid, perms in ((await permission_matrix()) or {}).items():
        for res, act in pairs:
            acts = (perms or {}).get(res) or []
            if act in acts or "*" in acts:
                roles.append(str(rid))
                break
    if not roles:
        return 0
    saya = str((aktor or {}).get("id") or "")
    rows = await db.users.find({"role": {"$in": roles}, "status": "active", "id": {"$ne": saya}},
                               {"_id": 0, "id": 1, "role": 1, "home_entity_id": 1,
                                "allowed_entity_ids": 1}).to_list(2000)
    if not entity_id:
        return len(rows)
    n = 0
    for u in rows:
        if entity_id in await allowed_entities_for(u):
            n += 1
    return n


async def alasan_putus_sendiri(aksi: str, entity_id: str, aktor: Dict[str, Any], izin: Optional[Iterable[Any]] = None) -> str:
    """G2-C1 — jalan yang membolehkan aktor memutus dokumen yang ia ajukan sendiri walau aksi butuh orang kedua:
    `"izin_putus_sendiri"` (izin `putus_sendiri.<aksi>` + `kontrol.admin_boleh_sendiri` ya), `"satu_pemegang"`
    (`kontrol.satu_pemegang_boleh_sendiri` ya + `pemegang_lain` = 0), atau `""` (tidak boleh). Aksi di
    `kontrol.admin_tetap_dua_orang` selalu `""`."""
    if await selalu_dua_orang(aksi, entity_id):
        return ""
    if await punya_izin_putus_sendiri(aktor, aksi) and bool(await _nilai(K_ADMIN_BOLEH, entity_id)):
        return ALASAN_IZIN
    if bool(await _nilai(K_SATU_PEMEGANG, entity_id)) and await pemegang_lain(aksi, entity_id, aktor, izin) == 0:
        return ALASAN_SATU
    return ""


async def periksa(aksi: str, dokumen: Dict[str, Any], aktor: Dict[str, Any], entity_id: str = "", *,
                  nominal: float = 0.0, pengaju: Optional[Iterable[str]] = None,
                  kecualikan_admin: bool = True, batas: Optional[float] = None,
                  dua_orang: Optional[bool] = None, sebab: str = "", izin: Optional[Iterable[Any]] = None) -> Dict[str, Any]:
    """Penilaian tanpa efek samping (dipakai layar antrean untuk menonaktifkan tombol dengan alasan jujur).

    Kas & Bank 2 (C6) — `dua_orang` (opsional) = penilaian "butuh orang kedua" yang sudah DIBEKUKAN pemanggil (pengajuan
    kas keluar manual dinilai saat diajukan; batas tidak dinilai ulang saat disetujui — spesifikasi §7.8.3). None =
    dinilai sekarang dari pengaturan. `sebab` / `izin` (PP-14) = lihat `pesan_tolak` / `pemegang_lain`."""
    eid = entity_id or (dokumen or {}).get("entity_id") or ""
    dua = (bool(dua_orang) if dua_orang is not None
           else await butuh_orang_kedua(aksi, eid, nominal, batas=batas))   # PK-38 — `batas` dari pemanggil
    sendiri = pelaku_sama(dokumen or {}, aktor or {}, pengaju)
    # G2-C1 — `admin_sendiri` (nama lama, dipakai layar & pemanggil) = boleh memutus sendiri lewat salah satu jalan;
    # jalannya di `alasan_sendiri`.
    out = {"dua_orang": dua, "sendiri": sendiri, "admin_sendiri": False, "alasan_sendiri": "", "ditolak": False,
           "pesan": ""}
    if not dua or not sendiri:
        return out
    alasan = await alasan_putus_sendiri(aksi, eid, aktor or {}, izin) if kecualikan_admin else ""
    if alasan:
        out.update({"admin_sendiri": True, "alasan_sendiri": alasan})
        return out
    out.update({"ditolak": True, "pesan": pesan_tolak(aksi, sebab)})
    return out


#: G1-A (09-CC-04) — kata kerja jejak "putus sendiri" menurut aksi sebenarnya (dulu selalu "approve").
_KATA_PUTUS = {"approve": "menyetujui", "reject": "menolak", "cancel": "membatalkan"}


async def tolak_bila_pelaku_sama(aksi: str, dokumen: Dict[str, Any], aktor: Dict[str, Any],
                                 entity_id: str = "", *, nominal: float = 0.0,
                                 pengaju: Optional[Iterable[str]] = None,
                                 kecualikan_admin: bool = True,
                                 batas: Optional[float] = None,
                                 dua_orang: Optional[bool] = None,
                                 tindakan: str = "approve", sebab: str = "",
                                 izin: Optional[Iterable[Any]] = None) -> Dict[str, Any]:
    """(1) tidak butuh orang kedua, atau pelaku berbeda → lolos. (2) pelaku sama dan boleh memutus sendiri
    (`alasan_putus_sendiri`: izin `putus_sendiri.<aksi>` dengan `kontrol.admin_boleh_sendiri` ya, atau satu-satunya
    pemegang izin dengan `kontrol.satu_pemegang_boleh_sendiri` ya; aksi tidak di `kontrol.admin_tetap_dua_orang`) →
    lolos, dicatat di jejak persetujuan (`OUTCOME_IZIN` / `OUTCOME_SATU`, alasan di `reasons`). (3) selain itu 403.

    `kecualikan_admin=False` (nama lama) mematikan KEDUA jalan — dipakai titik yang hanya bisa dijalankan pemegang izin
    sempit (buka kembali tutup buku): di sana pengecualian akan membuat aturan dua orang tidak pernah berlaku.
    `dua_orang` — lihat `periksa`. `tindakan` (G1-A, 09-CC-04) = aksi yang sebenarnya diputus (`approve` · `reject` ·
    `cancel`), dicatat apa adanya di jejak (bawaan `approve` untuk pemanggil lama).
    Jawaban: `{"dua_orang", "sendiri", "admin_sendiri"}` (`admin_sendiri` = boleh memutus sendiri, nama lama)."""
    eid = entity_id or (dokumen or {}).get("entity_id") or ""
    res = await periksa(aksi, dokumen, aktor, eid, nominal=nominal, pengaju=pengaju,
                        kecualikan_admin=kecualikan_admin, batas=batas, dua_orang=dua_orang, sebab=sebab, izin=izin)
    if res["ditolak"]:
        raise HTTPException(status_code=403, detail=res["pesan"])
    if res["admin_sendiri"]:
        try:
            from services import approval_matrix_service as amx
            kata = _KATA_PUTUS.get(tindakan, "memutuskan")
            alasan = res.get("alasan_sendiri") or ALASAN_IZIN
            sebab = _SEBAB.get(alasan, "")
            siapa = str((aktor or {}).get("name") or "").strip() or "Pengguna"
            await amx.record(stage=aksi, action=tindakan or "approve", actor=aktor or {}, doc=dokumen or {},
                             entity_id=eid, level_label=_aksi(aksi)["label"],
                             outcome=OUTCOME_SATU if alasan == ALASAN_SATU else OUTCOME_IZIN,
                             note=f"{siapa} {kata} sendiri “{_aksi(aksi)['label']}” (kontrol dua orang): {sebab}.",
                             enforced=False, violation=False, reasons=[{"code": alasan, "message": sebab}])
        except Exception as exc:  # noqa: BLE001 — jejak tidak boleh menggagalkan keputusan
            logger.warning("[dual_control] jejak putus sendiri gagal dicatat: %s", exc)
    return {k: res[k] for k in ("dua_orang", "sendiri", "admin_sendiri")}


# ── Layar: aturan berlaku untuk satu lapisan ──────────────────────────────────────────────────────────────────────
_SUMBER = {"entity": "entity", "legacy_entity": "entity", "global": "global", "legacy_global": "global",
           "code_default": "default"}


def _batas_per_lokasi(a: Dict[str, Any]) -> bool:
    import config_registry as registry
    if not a.get("punya_nominal"):
        return False
    k = registry.get(kunci_batas(a["aksi"])) or {}
    return "location" in (k.get("scopes") or ())


async def aturan(entity_id: str = "") -> Dict[str, Any]:
    """Tabel aturan untuk tab Kontrol dua orang. `entity_id` kosong/"all" = lapisan "Semua PT"."""
    from services import config_resolver as resolver
    eid = "" if (entity_id or "") in ("", "all") else entity_id
    ctx = {"entity_id": eid} if eid else {}
    keys: List[str] = []
    for a in KONTROL_AKSI:
        keys.append(kunci_min_orang(a["aksi"]))
        if a["punya_nominal"]:
            keys.append(kunci_batas(a["aksi"]))
    keys += [K_ADMIN_BOLEH, K_SATU_PEMEGANG, K_ADMIN_TETAP, "kontrol.batas_dihitung", "kontrol.pengubah_po_dihitung"]
    # Satu kali baca penyimpanan untuk semua kunci (pola `config_resolver.resolve_group`).
    pre: Dict[str, Any] = {"rows": await resolver._stored_rows(keys, ctx),
                           "legacy:global": await resolver._legacy_doc("global")}
    if eid:
        pre[f"legacy:{eid}"] = await resolver._legacy_doc(eid)
    res = {k: await resolver.resolve(k, ctx, preloaded=pre) for k in keys}
    rows = []
    for a in KONTROL_AKSI:
        m = res[kunci_min_orang(a["aksi"])]
        b = res.get(kunci_batas(a["aksi"])) if a["punya_nominal"] else None
        rows.append({"aksi": a["aksi"], "label": a["label"], "kelompok": a["kelompok"], "bagian": a["bagian"],
                     "punya_nominal": a["punya_nominal"], "min_orang": str(m["value"]),
                     "batas_nominal": _angka(b["value"]) if b else None,
                     "sumber": _SUMBER.get(m["source_layer"], "default"),
                     "sumber_batas": _SUMBER.get(b["source_layer"], "default") if b else None,
                     "kunci_min_orang": kunci_min_orang(a["aksi"]),
                     "kunci_batas": kunci_batas(a["aksi"]) if a["punya_nominal"] else None,
                     # G5-C R1 (T2 M3) — batas berlapis lokasi (mis. pengeluaran kas kecil): tab menautkan panel per
                     # lokasi di kartu Pusat Pengaturan (tab ini hanya lapisan semua PT / satu PT).
                     "batas_per_lokasi": _batas_per_lokasi(a)})
    # PK-38 — batas pengurang piutang yang DIPAKAI mesin (L6): selama kunci baru belum diisi, nilai kunci lama.
    from services import ar_reduction_guard as _arg
    for r in rows:
        if r["aksi"] == _arg.AKSI and r["sumber_batas"] == "default":
            r["batas_tersimpan"], r["batas_nominal"] = r["batas_nominal"], await _arg.batas(eid)   # P1-C — pembanding saat disimpan
    tetap = res[K_ADMIN_TETAP]["value"]
    return {"rows": rows, "bagian": list(BAGIAN), "entity_id": eid,
            "admin_boleh_sendiri": bool(res[K_ADMIN_BOLEH]["value"]),
            "satu_pemegang_boleh_sendiri": bool(res[K_SATU_PEMEGANG]["value"]),   # G2-C1 (O0-1)
            "batas_dihitung": str(res["kontrol.batas_dihitung"]["value"]), "pengubah_po_dihitung": bool(res["kontrol.pengubah_po_dihitung"]["value"]),   # PP-14
            "admin_tetap_dua_orang": [str(x) for x in (tetap if isinstance(tetap, list) else [])],
            "sumber_admin": {"admin_boleh_sendiri": _SUMBER.get(res[K_ADMIN_BOLEH]["source_layer"], "default"),
                             "satu_pemegang_boleh_sendiri": _SUMBER.get(res[K_SATU_PEMEGANG]["source_layer"],
                                                                        "default"),
                             "admin_tetap_dua_orang": _SUMBER.get(res[K_ADMIN_TETAP]["source_layer"], "default")}}


# ── Migrasi sekali jalan: sakelar lama → kontrol.* (serah-terima (b)) ─────────────────────────────────────────────
#: Lima aksi yang dulu diatur `approval.matrix_sod` (bersama `approval.matrix_enforcement`).
AKSI_SAKELAR_MATRIKS = ("acc_desain", "acc_sample", "po_custom", "permintaan_pembelian", "harga_khusus")
MARKER_MIGRASI = "kft6_kontrol"
ALASAN_MIGRASI = "Pindahan dari sakelar pemisahan tugas"
PELAKU_MIGRASI = "Sistem (pindahan KF-T6)"


def _ya(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if v is None or v == "":
        return True
    return str(v).strip().lower() in ("1", "true", "yes", "y", "on", "aktif", "ya")


async def _sakelar_lama(ctx: Dict[str, Any]) -> Dict[str, bool]:
    """Apakah pemisahan tugas LAMA melarang (True) pada konteks ini: matriks dan amandemen."""
    sod = _ya(await value_of("approval.matrix_sod", ctx))
    mode = str(await value_of("approval.matrix_enforcement", ctx) or "enforce").strip().lower()
    return {"matriks": sod and mode != "off",   # ASUMSI unit: mode `warn` dipindahkan sebagai "2"
            "amandemen": _ya(await value_of("amendment.dual_control", ctx))}


async def migrasi_sakelar_lama() -> Dict[str, int]:
    """KF-T6 — sekali jalan (penanda `system_settings{scope: "__migrations__"}.kft6_kontrol`).

    Lapisan grup: sakelar lama tidak melarang → `kontrol.<aksi>.min_orang = "1"` di lapisan grup. Tiap PT: hanya bila
    PT itu BERBEDA dari grupnya (dulu diatur khusus di PT) → nilai PT ditulis di lapisan PT ("1" atau "2"); PT yang
    mengikuti grup tetap mengikuti grup. Tanpa sakelar yang dimatikan tidak ada baris yang ditulis (bawaan "2").
    Sakelar lama sendiri kini `not_used` (katalog) dan `approval_matrix_service.settings()["sod"]` /
    `amendment_service.policy_snapshot()["dual_control"]` dihitung dari `butuh_orang_kedua`."""
    from core_utils import now_iso
    from db import db
    from services import config_resolver as resolver
    marker = {"scope": "__migrations__"}
    done = await db.system_settings.find_one(marker, {"_id": 0, MARKER_MIGRASI: 1})
    if done and done.get(MARKER_MIGRASI):
        return {"ditulis": 0}
    ditulis = 0

    async def _tulis(aksi_list, nilai, scope_type, scope_id):
        nonlocal ditulis
        for aksi in aksi_list:
            await resolver.set_value(kunci_min_orang(aksi), nilai, scope_type=scope_type, scope_id=scope_id,
                                     actor=PELAKU_MIGRASI, reason=ALASAN_MIGRASI)
            ditulis += 1

    grup = await _sakelar_lama({})
    if not grup["matriks"]:
        await _tulis(AKSI_SAKELAR_MATRIKS, "1", "global", "")
    if not grup["amandemen"]:
        await _tulis(("amandemen",), "1", "global", "")
    ents = await db.business_entities.find({}, {"_id": 0, "id": 1}).to_list(1000)
    for e in ents:
        eid = e.get("id") or ""
        if not eid or eid == "all":
            continue
        pt = await _sakelar_lama({"entity_id": eid})
        if pt["matriks"] != grup["matriks"]:
            await _tulis(AKSI_SAKELAR_MATRIKS, "2" if pt["matriks"] else "1", "entity", eid)
        if pt["amandemen"] != grup["amandemen"]:
            await _tulis(("amandemen",), "2" if pt["amandemen"] else "1", "entity", eid)
    await db.system_settings.update_one(marker, {"$set": {MARKER_MIGRASI: now_iso()}}, upsert=True)
    if ditulis:
        logger.warning("[KF-T6] sakelar pemisahan tugas lama dipindahkan: %s nilai kontrol.* ditulis", ditulis)
    return {"ditulis": ditulis}
