/**
 * PilihRollRetur — centang roll yang dikembalikan, dikelompokkan per barang (G6-C). Jumlah terisi seluruh sisanya; dikurangi =
 * sebagian sudah dipotong toko. Satu tanda opsional per roll: hangtag atau label hilang/rusak (penyetuju wajib memeriksanya).
 * Barang lama tanpa nomor roll tampil sebagai satu baris berisi jumlah. Roll tertentu bisa diberi alasan sendiri lewat tautan.
 */
import { useState } from "react";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import SearchInput from "../../../components/SearchInput";
import { formatQty } from "../../../utils/formatters";
import QrCameraScan from "../mobile/returns/QrCameraScan";
import { cocokRoll, jumlahSalah, namaBaris, perProduk, pilihanRoll, sudahDiretur, terpotong } from "./ajukanRetur";

const KOTAK = "h-5 w-5 shrink-0 sm:h-4 sm:w-4";
const CARI_MULAI = 9;   // daftar pendek tidak perlu kotak cari

export default function PilihRollRetur({ form, f, onPilih, hp = false, alasan, pilihAlasan }) {
  const [cari, setCari] = useState("");
  const [pesan, setPesan] = useState("");
  const kata = cari.trim().toLowerCase();
  const dipilih = Object.keys(f.pilih).length;
  const ubah = (id, p) => onPilih({ ...f.pilih, [id]: { ...f.pilih[id], ...p } });
  const centang = (rolls, nyala, cara = "pilih") => {
    const baru = { ...f.pilih };
    rolls.forEach((r) => { if (!nyala) delete baru[r.roll_id]; else if (!baru[r.roll_id]) baru[r.roll_id] = pilihanRoll(r, cara); });
    onPilih(baru);
  };
  const kode = (teks, cara) => {
    const r = cocokRoll(form.rolls, teks);
    if (!r) { setPesan(`Roll ${teks} tidak ada di pesanan ini.`); return; }
    centang([r], true, cara); setCari(""); setPesan(`Roll ${r.roll_no} dipilih.`);
  };
  if (!form.rolls.length) return <p className="text-fs-13 text-kn-text-2" data-testid="retur-roll-kosong">Tidak ada barang terkirim yang masih bisa diretur dari pesanan ini.</p>;
  return (
    <div className="grid gap-2">
      {form.rolls.length >= CARI_MULAI && (
        <div onKeyDown={(e) => { if (e.key === "Enter" && kata) { e.preventDefault(); kode(cari, "ketik"); } }}>
          <SearchInput value={cari} onChange={(v) => { setCari(v); setPesan(""); }} placeholder="Cari atau pindai nomor roll" testId="retur-roll-cari" />
        </div>)}
      {hp && <QrCameraScan onCode={(c) => kode(c, "qr")} ketik={false} testId="retur-roll-pindai" />}
      {pesan && <p className="text-fs-12 text-kn-text-2" role="status" data-testid="retur-roll-pesan">{pesan}</p>}
      {perProduk(form.rolls).map((p) => {
        const tampil = p.rolls.filter((r) => !kata || String(r.roll_no).toLowerCase().includes(kata));
        const n = p.rolls.filter((r) => f.pilih[r.roll_id]).length;
        if (!tampil.length) return null;
        return (
          <div key={p.product_id} className="rounded-md border border-kn-divider" data-testid={`retur-produk-${p.product_id}`}>
            <label className="flex min-h-[44px] cursor-pointer items-center gap-2.5 rounded-t-md bg-kn-neutral-soft px-3 py-1.5">
              <input type="checkbox" className={KOTAK} checked={n === p.rolls.length} ref={(el) => { if (el) el.indeterminate = n > 0 && n < p.rolls.length; }}
                onChange={(e) => centang(p.rolls, e.target.checked)} aria-label={`Semua roll ${p.product_name}`} data-testid={`retur-semua-${p.product_id}`} />
              <span className="min-w-0 flex-1">
                <span className="block truncate text-fs-14 font-semibold">{p.product_name}</span>
                <span className="block truncate text-fs-12 text-kn-text-2">{[p.sku, p.color].filter(Boolean).join(", ")}</span>
              </span>
              <span className="shrink-0 text-fs-12 tabular-nums text-kn-text-2">{p.rolls.every((r) => r.lepas) ? "" : `${n ? `${n} dari ${p.rolls.length}` : p.rolls.length} roll`}</span>
            </label>
            <div className="divide-y divide-kn-divider">
              {tampil.map((r) => {
                const x = f.pilih[r.roll_id]; const id = `retur-roll-${r.roll_id}`;
                const sudah = x && sudahDiretur(f, r);
                return (
                  <div key={r.roll_id} className="px-3 py-1">
                    <div className="flex min-h-[44px] items-center gap-2.5 sm:min-h-[40px]">
                      <label className="flex min-h-[44px] min-w-0 flex-1 sm:min-h-[40px] cursor-pointer items-center gap-2.5">
                        <input type="checkbox" className={KOTAK} checked={!!x} onChange={(e) => centang([r], e.target.checked)} data-testid={id} />
                        <span className="min-w-0">
                          <span className="block truncate text-fs-13 font-semibold">{r.lepas ? "Tanpa nomor roll" : r.roll_no}</span>
                          <span className="block truncate text-fs-12 text-kn-text-2">{r.lepas ? "Isi jumlah yang dikembalikan" : [r.lot && `Lot ${r.lot}`, r.shipment_no, r.lewat_batas && "lewat batas retur"].filter(Boolean).join(", ")}</span>
                        </span>
                      </label>
                      {x ? (
                        <div className="flex shrink-0 items-center gap-1.5">
                          <div className="w-24"><DecimalInput value={x.qty} onChange={(qty) => ubah(r.roll_id, { qty })} invalid={jumlahSalah(f, r)}
                            className="field text-right" aria-label={`Jumlah ${namaBaris(r)} (${r.unit})`} data-testid={`${id}-jumlah`} /></div>
                          <span className="text-fs-13 text-kn-text-2">{r.unit}</span>
                        </div>
                      ) : <span className="shrink-0 text-fs-13 tabular-nums text-kn-text-2">{formatQty(r.remaining)} {r.unit}</span>}
                    </div>
                    {x && (
                      <div className="flex flex-wrap items-center gap-x-4 pb-1 pl-7">
                        <label className="flex min-h-[44px] cursor-pointer items-center gap-2 text-fs-13 sm:min-h-[28px]">
                          <input type="checkbox" className={KOTAK} checked={x.hilang} onChange={(e) => ubah(r.roll_id, { hilang: e.target.checked })} data-testid={`${id}-label`} />
                          Hangtag atau label hilang/rusak
                        </label>
                        {dipilih > 1 && p.rolls.length > 1 && x.alasan === undefined && (
                          <Button jenis="teks" kecil onClick={() => ubah(r.roll_id, { alasan: "" })} testId={`${id}-alasan-lain`}>Alasan lain</Button>)}
                        {jumlahSalah(f, r) ? <span className="text-fs-12 text-kn-danger-text" role="alert">Paling banyak {formatQty(r.remaining)} {r.unit}</span>
                          : terpotong(f, r) && <span className="text-fs-12 text-kn-text-2" data-testid={`${id}-potong`}>Sudah dipotong, dikirim {formatQty(r.shipped_qty)} {r.unit}</span>}
                        {sudah && <p className="w-full text-fs-12 text-kn-warning-text" role="status" data-testid={`${id}-sudah`}>{sudah}</p>}
                        {x.alasan !== undefined && (
                          <div className="flex w-full items-center gap-2 pt-1">
                            <div className="min-w-0 flex-1 sm:max-w-xs">{pilihAlasan(x.alasan, (v) => ubah(r.roll_id, { alasan: v }), `${id}-alasan`, `Alasan ${namaBaris(r)}`, "Alasan roll ini")}</div>
                            <Button jenis="teks" kecil onClick={() => ubah(r.roll_id, { alasan: undefined })} testId={`${id}-alasan-samakan`}>Samakan</Button>
                          </div>)}
                      </div>)}
                  </div>);
              })}
            </div>
            {n > 0 && alasan?.(p)}
          </div>);
      })}
    </div>
  );
}
