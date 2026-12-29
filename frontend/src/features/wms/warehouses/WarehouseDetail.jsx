/** Rincian satu gudang: aturan simpan, gerbang, isi per PT dengan satuannya, dan daftar raknya. */
import { useEffect, useState } from "react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import KNSelect from "../../../components/KNSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { formatQty } from "../../../utils/formatters";
import { warehouseOccupancy } from "./warehouseApi";
import { beraturan, gateSummary, jalurKirim, rulesSummary } from "./warehouseProfileUtils";

/** Zona → jumlah lemari dan kode bin; rak lama menyimpan bin langsung di lemarinya. */
const zonaRak = (w) => (w.zones || []).map((z) => ({ id: z.id, name: z.name, racks: (z.racks || []).length,
  bins: (z.racks || []).flatMap((r) => (r.levels?.length ? r.levels.flatMap((l) => l.bins || []) : r.bins || [])).map((b) => b.code || "tanpa kode") }));

export default function WarehouseDetail({ warehouse: w, site, owners, entityNames, onClose, onProfile, onMode, cekMuat }) {
  const zones = zonaRak(w);
  const [luar, setLuar] = useState(0);
  useEffect(() => {
    let hidup = true;
    setLuar(0);
    if (beraturan(w.storage_rules) && owners !== null) warehouseOccupancy(w.id).then((d) => hidup && setLuar(Number(d?.roll_di_luar_aturan) || 0)).catch(() => {});
    return () => { hidup = false; };
  }, [w, owners]);
  const isi = [
    ["Lokasi", site || "Belum diatur"],
    ["Dipakai oleh", w.sharing_mode === "dedicated" ? (w.entity_names || []).join(", ") || "PT tertentu" : "Semua PT"],
    ["Barang yang boleh disimpan", rulesSummary(w.storage_rules, entityNames), `wh-profile-summary-${w.id}`],
    ["Bentuk simpan", w.storage_form === "floor" ? "Petak lantai" : "Rak bertingkat"],
    ["Cara catat gerak", gateSummary(w)],
    ["Barang pesanan dikirim", jalurKirim(w), `wh-jalur-${w.id}`],
  ];
  return (
    <DetailPopup open onClose={onClose} testId="wh-detail" title={w.name} subtitle={w.code} badges={<StatusBadge status={w.active === false ? "inactive" : "active"} />}
      footer={(onProfile || onMode) && (
        <>
          {onMode && <Button testId="wh-detail-mode" onClick={onMode}>Atur PT yang boleh memakai</Button>}
          {onProfile && <Button jenis="utama" testId="wh-detail-profile" onClick={onProfile}>Ubah profil</Button>}
        </>
      )}>
      <div className="space-y-4 text-fs-13">
        <dl className="grid gap-x-6 gap-y-2 sm:grid-cols-2">
          {isi.map(([k, v, tid]) => <div key={k}><dt className="text-kn-text-2">{k}</dt><dd data-testid={tid}>{v}</dd></div>)}
          <div>
            <dt className="text-kn-text-2">Cek muat sebelum kirim</dt>
            <dd>{cekMuat ? (
              <KNSelect data-testid={`wh-lc-policy-${w.id}`} value={w.loading_check_policy || "optional"} aria-label="Cek muat sebelum kirim" onValueChange={cekMuat} className="field w-full"
                options={[{ value: "optional", label: "Opsional" }, { value: "required", label: "Wajib sebelum kirim" }]} />
            ) : (w.loading_check_policy === "required" ? "Wajib" : "Opsional")}
              <span className="mt-1 block text-fs-12 text-kn-text-2">Berlaku untuk pesanan, bahan makloon, dan pindah gudang. Perbaikan dan retur ke pemasok belum memakai cek muat.</span></dd>
          </div>
        </dl>
        <section>
          <h4 className="mb-1 font-bold">Isi gudang</h4>
          {luar > 0 && <p data-testid="wh-detail-luar-aturan" className="notice-bar warning"><span>{formatQty(luar)} roll di sini tidak sesuai aturan gudangnya. Barangnya tidak dipindah sendiri; pindahkan lewat Pindah Gudang bila perlu.</span></p>}
          {owners === null ? <p className="text-kn-text-2">Di luar lokasi kerja Anda.</p> : (
            <ResponsiveTable testId="wh-detail-isi" rows={owners || []} rowKey={(o) => o.entity_id || "none"} what="isi gudang" empty="Gudang ini kosong." columns={[
              { key: "entity_name", header: "PT" },
              { key: "rolls", header: "Roll", align: "right", mobile: "amount", render: (o) => (o.rolls ? `${formatQty(o.rolls)} roll` : `${formatQty(o.balances || 0)} saldo stok`) },
              { key: "qty", header: "Jumlah", align: "right", wrap: true, mobile: "subtitle", render: (o) => Object.entries(o.qty_by_unit || {}).map(([u, v]) => <span key={u} className="block">{formatQty(v)} {u}</span>) },
            ]} />
          )}
        </section>
        <section data-testid="wh-detail-rak">
          <h4 className="mb-1 font-bold">Rak</h4>
          <ResponsiveTable testId="wh-detail-zona" rows={zones} what="zona" empty="Belum ada rak. Susun di Lokasi Rak, tab Denah gudang." columns={[
            { key: "name", header: "Zona" },
            { key: "racks", header: "Lemari", align: "right", render: (z) => formatQty(z.racks) },
            { key: "count", header: "Alamat rak", align: "right", mobile: "amount", render: (z) => `${formatQty(z.bins.length)} rak` },
            { key: "bins", header: "Kode bin", wrap: true, mobileWrap: true, lebar: 420, render: (z) => z.bins.join(", ") },
          ]} />
        </section>
      </div>
    </DetailPopup>
  );
}
