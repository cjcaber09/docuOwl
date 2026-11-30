import { Trash2 } from "lucide-react"
import { ConfirmDialog } from "@/components/ConfirmDialog"
import { Button } from "@/components/ui/button"

type ConfirmDeleteDialogProps = {
  itemName: string
  description: string
  onConfirm: () => void
  triggerClassName?: string
}

/** A trash button that deletes only after the user confirms. Used for documents and conversations. */
export function ConfirmDeleteDialog({ itemName, description, onConfirm, triggerClassName }: ConfirmDeleteDialogProps) {
  return (
    <ConfirmDialog
      trigger={
        <Button variant="ghost" size="icon" className={triggerClassName} aria-label={`Delete ${itemName}`}>
          <Trash2 />
        </Button>
      }
      title={`Delete ${itemName}?`}
      description={description}
      confirmLabel="Delete"
      onConfirm={onConfirm}
    />
  )
}
