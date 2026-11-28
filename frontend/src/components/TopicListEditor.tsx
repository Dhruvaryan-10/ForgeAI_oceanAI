import { Plus, X } from "@/components/icons"
import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"

/** Editable list of short topics: edit in place, remove, add. */
export function TopicListEditor({ label, items, onChange, highlight, placeholder }: {
  label: string
  items: string[]
  onChange: (items: string[]) => void
  highlight?: (item: string) => string | null
  placeholder: string
}) {
  const [draft, setDraft] = useState("")
  const add = () => {
    const value = draft.trim()
    if (value && !items.some((i) => i.toLowerCase() === value.toLowerCase())) onChange([...items, value])
    setDraft("")
  }
  return (
    <fieldset className="space-y-2">
      <legend className="text-sm font-medium">{label}</legend>
      <ul className="space-y-2">
        {items.map((item, i) => {
          const note = highlight?.(item)
          return (
            <li key={i} className="flex items-center gap-2">
              <Input
                value={item}
                onChange={(e) => onChange(items.map((x, j) => (j === i ? e.target.value : x)))}
                aria-label={`${label} ${i + 1}`}
                className={note ? "border-partial/50" : undefined}
              />
              {note && <span className="hidden shrink-0 text-xs text-partial sm:inline">{note}</span>}
              <Button variant="ghost" size="icon" onClick={() => onChange(items.filter((_, j) => j !== i))} aria-label={`Remove ${item}`}>
                <X />
              </Button>
            </li>
          )
        })}
      </ul>
      <div className="flex gap-2">
        <Input
          value={draft}
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault()
              add()
            }
          }}
          placeholder={placeholder}
          aria-label={`Add to ${label}`}
        />
        <Button variant="outline" onClick={add} disabled={!draft.trim()}>
          <Plus /> Add
        </Button>
      </div>
    </fieldset>
  )
}
