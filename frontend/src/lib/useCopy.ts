import { useState } from "react"

/** Copy text to the clipboard; `copied` stays true for 1.5 s for feedback. */
export function useCopy(): [boolean, (text: string) => void] {
  const [copied, setCopied] = useState(false)
  const copy = (text: string) => {
    void navigator.clipboard?.writeText(text).then(() => {
      setCopied(true)
      window.setTimeout(() => setCopied(false), 1500)
    })
  }
  return [copied, copy]
}
