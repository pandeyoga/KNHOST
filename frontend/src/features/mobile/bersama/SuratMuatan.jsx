/**
 * SuratMuatan — surat jalan satu muatan di HP: nomor, jumlah roll, dan barangnya. Truk yang membawa kiriman gagal sekaligus barang yang baru siap
 * memuat dua surat jalan; keduanya disebut, dengan tanda mana yang dikirim ulang dan mana yang barang baru.
 */
import StatusBadge from "../../../components/StatusBadge";
import { formatQty } from "../../../utils/formatters";
import { suratMuatan } from "../../logistics/rencana/berangkat";
import { barangTeks } from "../../logistics/rencana/rencanaApi";
import { ukuran } from "../../wms/alur/alurKirim";

function Baris({ nomor, roll, tanda, ulang, isi, testId }) {
  return (
    <span className="mt-1 block border-t border-kn-divider pt-1" data-testid={testId}>
      <span className="flex flex-wrap items-center justify-between gap-x-2 kn-hp-info font-semibold"><span>{nomor}{roll ? `, ${formatQty(roll)} roll` : ""}</span>
        {tanda && <StatusBadge tone={ulang ? "warning" : "info"} label={tanda} />}</span>
      {isi && <span className="block kn-hp-support">{isi}</span>}
    </span>
  );
}

/** `dicek` = roll surat baru yang sudah dicek naik truk (layar gudang). */
export default function SuratMuatan({ m, dicek = 0, testId = "surat" }) {
  const { ada, siap, tanda } = suratMuatan(m);
  return (
    <>
      {ada.map((s) => <Baris key={s.id} nomor={s.shipment_no} roll={s.qty_rolls} tanda={tanda(s)} ulang={s.dikirim_ulang} isi={barangTeks(s.barang)} testId={`${testId}-${s.id}`} />)}
      {siap && <Baris nomor={siap.nomor} roll={siap.roll} tanda={tanda(siap)} testId={`${testId}-baru`}
        isi={[siap.jumlah?.length ? ukuran(siap.jumlah) : "", dicek > 0 && dicek < (m.rolls || []).length ? `${dicek} sudah dicek` : ""].filter(Boolean).join(", ")} />}
    </>
  );
}
