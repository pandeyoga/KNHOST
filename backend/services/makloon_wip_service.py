"""G2-F (MK-4 dimajukan) — stok WIP di mitra makloon: tenggat langkah, catatan progres, posisi di mitra, rantai lintas
SPK, dan pengingat tenggat.

Sumber: `docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md` §3 (N10-03, N10-05, N10-06) dan §2 (nilai WIP
akrual); keputusan O10-1/O10-2 + tambahan pemilik 4 (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`).

Tidak ada koleksi, akun, atau jurnal baru:
* **tenggat** = field langkah SPK (`steps[].due_date` WIB, `due_lead_days`, `due_basis`) yang dipasang saat bahan dikirim
  (`makloon_order_service.issue_step`, juga lewat teruskan mitra → mitra) dari lead time langkah > kontrak > mitra —
  pembantu G1-D `_lead_days`. Langkah tanpa lead time tetap tanpa tenggat (perilaku sebelum paket ini);
* **progres** = `steps[].progress_notes[]` + ringkasan (`progress_pct`, `promised_date`, `progress_at`) + `timeline` SPK;
* **posisi di mitra** = roll `status: subcon` per `bucket_ref.id` langkah — sumber yang sama dengan jurnal kirim
  (Dr WIP makloon / Cr Persediaan), nilai per roll dari `roll_service.roll_value_cents`;
* **rantai** lintas SPK diturunkan dari roll: hasil SPK A (`acquired.via = subcon_receipt`, `acquired.ref_id = A`) yang
  dikirim ke langkah SPK B (`bucket_ref.type = subcon`, `bucket_ref.mko_id = B`). Keduanya ber-indeks (`ROLL_REF_FIELDS`).
"""
import datetime as _dt
from typing import Any, Dict, List, Optional

from db import db

#: Dasar tenggat langkah — dari mana lead time-nya diambil (urutan G1-D `_lead_days`).
DASAR_TENGGAT = {"langkah": "lead time langkah", "kontrak": "lead time kontrak", "mitra": "lead time mitra"}


def _hari(v: Any) -> int:
    try:
        n = int(float(v or 0))
    except (TypeError, ValueError):
        return 0
    return n if n > 0 else 0


def tenggat_untuk(step: Dict[str, Any], contracts: Dict[str, Dict[str, Any]], partners: Dict[str, Dict[str, Any]],
                  issued_at: str) -> Dict[str, Any]:
    """`{due_date, due_lead_days, due_basis}` langkah yang dikirim pada `issued_at` (ISO; tanggal kirim WIB).

    Lead time: langkah > kontrak > mitra — urutan yang sama dengan perkiraan tiba G1-D (`makloon_order_service.
    _lead_days`), supaya tenggat dan ETA "barang akan datang" tidak pernah memakai angka berbeda. Tanpa lead time →
    semua kosong (tidak ada tenggat yang dikarang)."""
    from services.book_date import tanggal_buku
    kandidat = (("langkah", step.get("lead_time_days")),
                ("kontrak", (contracts.get(step.get("contract_id") or "") or {}).get("lead_time_days")),
                ("mitra", (partners.get(step.get("makloon_id") or "") or {}).get("lead_time_days")))
    for dasar, nilai in kandidat:
        n = _hari(nilai)
        if n:
            kirim = tanggal_buku(issued_at)
            return {"due_date": (_dt.date.fromisoformat(kirim) + _dt.timedelta(days=n)).isoformat(),
                    "due_lead_days": n, "due_basis": dasar}
    return {"due_date": "", "due_lead_days": 0, "due_basis": ""}


async def pasang_tenggat(step: Dict[str, Any]) -> None:
    """Tulis tenggat ke dict langkah yang BARU dikirim (dipanggil `issue_step` sebelum tulisan CAS-nya, jadi tenggat
    tersimpan dalam tulisan yang sama dengan status `issued`)."""
    from services import makloon_order_service as _mos
    contracts, partners = await _mos.lead_time_maps([{"steps": [step]}])
    step.update(tenggat_untuk(step, contracts, partners, step.get("issued_at") or ""))
