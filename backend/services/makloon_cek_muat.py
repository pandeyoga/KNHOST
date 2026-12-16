"""GRG — sesi cek muat C5 untuk kirim bahan makloon (`rfid_verify_sessions` kind `makloon_loading`)
(`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §8). Task 3 membuat berkas ini dengan kait
`segarkan_harapan` kosong; Task 4 mengisi sesi (mulai, hasil, batal, segarkan harapan)."""
from typing import Any, Dict


async def segarkan_harapan(plan: Dict[str, Any]) -> None:
    """Roll daftar berubah saat `loading` → harapan sesi terbuka ikut berubah. Diisi Task 4."""
    return None
