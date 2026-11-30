# G7 diparkir (30 Nov 2026)

Pemilik menghentikan G7 di titik aman ("kerjakan saja dulu sampai g6 saja … untuk g7 berhenti di titik aman"). Kodenya
BELUM ditinjau dan TIDAK digabung ke cabang sesi atau `main`. Supaya tidak hilang, kedua cabang lokal disimpan sebagai
bundle git (basis `8287c67`):

| Jalur | Bundle | Kepala | Keadaan |
|---|---|---|---|
| G7-A komisi KB-1 + KB-2 + N1-b | `g7-a-komisi.bundle` | `848858a` | T1–T8 selesai; belum ditinjau per tugas |
| G7-B showroom | `g7-b-showroom.bundle` | `09c3d15` | T1–T7 selesai; T8 jual langsung & T9 rekap per lokasi belum |

Laporan pelaksana: `g7-a-laporan.md`, `g7-b-laporan.md` (bagian "Titik henti"); brief: `g7-*-brief.md`.

Memulihkan (dari akar repo yang memuat `8287c67`):

```bash
git fetch docs/superpowers/plans/2026-11-29-g6-hasil/g7-parkir/g7-a-komisi.bundle worktree-agent-a39413ca30ed59b89:g7-a-komisi
git fetch docs/superpowers/plans/2026-11-29-g6-hasil/g7-parkir/g7-b-showroom.bundle worktree-agent-a21009a9374d86d0f:g7-b-showroom
```
