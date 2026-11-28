/**
 * The forge glow: three soft gradient fields (ember, glow, kiln) drifting behind every page on long,
 * never-ending loops. Pure CSS (styles in index.css); only transform animates, so it costs the
 * compositor, not the page. Reduced motion freezes it in place.
 */
export function Backdrop() {
  return (
    <div aria-hidden className="forge-backdrop">
      <div className="forge-field forge-field-1" />
      <div className="forge-field forge-field-2" />
      <div className="forge-field forge-field-3" />
    </div>
  )
}
