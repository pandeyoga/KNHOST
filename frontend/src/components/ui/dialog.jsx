import * as React from "react"
import * as DialogPrimitive from "@radix-ui/react-dialog"
import { X } from "lucide-react"

import { cn } from "@/lib/utils"
import { useEscapeClose } from "@/utils/escapeLayers"
import { useZLapis } from "@/utils/lapisan"

// Jendela bawaan pustaka memakai tumpukan yang sama dengan FormModal, DetailModal, dan DetailPopup: lapisannya dari `useZLapis`,
// Esc dan Kembali di HP dari `useEscapeClose`. Dulu keduanya diurus pustaka sendiri, jadi jendelanya tertutup form yang membukanya
// dan satu Esc menutup keduanya sekaligus (T-29).
const KeadaanDialog = React.createContext({ terbuka: true, tutup: undefined })

function Dialog({ open, defaultOpen = false, onOpenChange, ...props }) {
  const [sendiri, setSendiri] = React.useState(defaultOpen)
  const terbuka = open === undefined ? sendiri : open
  const ubah = (v) => { if (open === undefined) setSendiri(v); onOpenChange?.(v) }
  return (
    <KeadaanDialog.Provider value={{ terbuka, tutup: () => ubah(false) }}>
      <DialogPrimitive.Root open={terbuka} onOpenChange={ubah} {...props} />
    </KeadaanDialog.Provider>
  )
}

const DialogTrigger = DialogPrimitive.Trigger

const DialogPortal = DialogPrimitive.Portal

const DialogClose = DialogPrimitive.Close

// Latar dan isi masing-masing mengambil lapisan saat dipasang (latar dulu), jadi latarnya di atas jendela di bawahnya dan isinya di
// atas latarnya. Keduanya hanya dipasang selama jendelanya tampil.
const DialogOverlay = React.forwardRef(({ className, style, ...props }, ref) => (
  <DialogPrimitive.Overlay
    ref={ref}
    style={{ ...style, zIndex: useZLapis() }}
    className={cn(
      "kn-latar-jendela fixed inset-0 data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0",
      className
    )}
    {...props} />
))
DialogOverlay.displayName = DialogPrimitive.Overlay.displayName

const IsiDialog = React.forwardRef(({ style, sibuk, onEscapeKeyDown, ...props }, ref) => {
  const { terbuka, tutup } = React.useContext(KeadaanDialog)
  const z = useZLapis()
  useEscapeClose(terbuka, tutup, sibuk)
  return (
    <DialogPrimitive.Content
      ref={ref}
      data-isi-dialog=""
      style={{ ...style, zIndex: z }}
      onEscapeKeyDown={(e) => { onEscapeKeyDown?.(e); e.preventDefault() }}   // Esc dijawab tumpukan bersama, bukan pustaka
      {...props} />
  )
})
IsiDialog.displayName = "IsiDialog"

const DialogContent = React.forwardRef(({ className, children, closeTestId, closeDisabled, overlayClassName, ...props }, ref) => (
  <DialogPortal>
    <DialogOverlay className={overlayClassName} />
    <IsiDialog
      ref={ref}
      sibuk={closeDisabled}
      className={cn(
        "fixed left-[50%] top-[50%] grid w-full max-w-lg translate-x-[-50%] translate-y-[-50%] gap-4 kn-modal-card p-[18px] duration-200 data-[state=open]:animate-in data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:fade-in-0 data-[state=closed]:zoom-out-95 data-[state=open]:zoom-in-95 data-[state=closed]:slide-out-to-left-1/2 data-[state=closed]:slide-out-to-top-[48%] data-[state=open]:slide-in-from-left-1/2 data-[state=open]:slide-in-from-top-[48%] sm:rounded-lg",
        className
      )}
      {...props}>
      {children}
      <DialogPrimitive.Close
        data-testid={closeTestId} disabled={closeDisabled}
        className="absolute right-4 top-4 rounded-sm opacity-70 ring-offset-background transition-opacity hover:opacity-100 focus:outline-none focus:ring-2 focus:ring-ring focus:ring-offset-2 disabled:pointer-events-none data-[state=open]:bg-accent data-[state=open]:text-muted-foreground">
        <X className="h-4 w-4" />
        <span className="sr-only">Tutup</span>
      </DialogPrimitive.Close>
    </IsiDialog>
  </DialogPortal>
))
DialogContent.displayName = DialogPrimitive.Content.displayName

const DialogHeader = ({
  className,
  ...props
}) => (
  <div
    className={cn("kn-modal-head kn-kepala-dialog flex-col !justify-start !gap-1 text-left", className)}
    {...props} />
)
DialogHeader.displayName = "DialogHeader"

const DialogFooter = ({
  className,
  ...props
}) => (
  <div
    className={cn("kn-modal-foot kn-kaki-dialog kn-modal-actions", className)}
    {...props} />
)
DialogFooter.displayName = "DialogFooter"

const DialogTitle = React.forwardRef(({ className, ...props }, ref) => (
  <DialogPrimitive.Title
    ref={ref}
    className={cn("kn-modal-title", className)}
    {...props} />
))
DialogTitle.displayName = DialogPrimitive.Title.displayName

const DialogDescription = React.forwardRef(({ className, ...props }, ref) => (
  <DialogPrimitive.Description
    ref={ref}
    className={cn("text-sm text-muted-foreground", className)}
    {...props} />
))
DialogDescription.displayName = DialogPrimitive.Description.displayName

export {
  Dialog,
  DialogPortal,
  DialogOverlay,
  DialogTrigger,
  DialogClose,
  DialogContent,
  DialogHeader,
  DialogFooter,
  DialogTitle,
  DialogDescription,
}
