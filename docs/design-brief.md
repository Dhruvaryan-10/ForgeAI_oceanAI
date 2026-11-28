# ForgeAI design brief (v2: the forge palette)

The first redesign looked generic: a dark blue page, a purple-blue gradient, glassy cards and hover effects on
everything. This version fixes the three things that most often make an app look machine-made: **colour, type
and icons**. Everything is rebuilt in our own code. Sources and licences are in [CREDITS.md](CREDITS.md).

## References

| Reference | What we took (as an idea only) |
|---|---|
| CLIFF's "Creative Colour Combinations" post on X | The ember palette, chosen by the project owner: Char `#2A0E00`, Rust `#5A1F00`, Kiln `#A63A00`, Ember `#FF6A00`, Glow `#FFB360`, Ash `#FFE2C2`. Also the stacked-pill swatch layout, which became the hero |
| Saboor's "20 landing page designs" post on X | Light pages by default; a product visual beside the headline; one full-bleed coloured band; a results section built from real numbers |
| The "design kit" list (Google Fonts, Typescale, Phosphor and others) | Use a typeface we chose ourselves, set a deliberate type scale, and use a different icon family from the default |

## Colour

- **Light first.** Canvas `#FBFAF9` (warm white, not cream), white cards, Char text.
- **Ember is the only accent.** It's used for primary buttons, the active-page bar and the closing call-to-action band. Ember fails contrast as text on white, so text links use Kiln (`#A63A00`, 6.5:1).
- **Score colours come from outside the palette** so a result never reads as branding: pass green `#2E7A4B`, partial gold `#8A6200` (taken from the gold palette in the same post) and fail crimson `#A83D5A` (from its crimson palette).
- **Dark mode** is "the forge at night": Char surfaces, Ash text and Glow links.

## Type

- **Bricolage Grotesque** (OFL) everywhere, using its optical-size axis: headings at the display end (tight, high contrast), body at text size. Geist Mono is kept for code only.
- **Major-third scale (1.25) from 16px:** display text is 4.77rem with −0.035em tracking, section titles 3.05rem, the lede 1.25rem.
- No all-caps labels, no single accented word in a headline, no mono data labels.

## Icons

**Phosphor** (MIT) across the app, with the duotone weight for the few feature icons. shadcn/ui's internal chevrons still use Lucide.

## Layout and the one bold element

- **The hero is left-aligned.** Beside the headline sits the **tempering stack**: seven pills, one per build stage, cooling from Char to Ash, each naming the file that stage writes. The last pill shows a real score from the API. It is the only motion that plays on its own: a single staggered settle on load, switched off for reduced motion.
- **A full-bleed Char band** shows a real, unedited exchange from the NorthwindBot (HR) showcase: a cited answer, then a refusal.
- **The "how it works" stages** are a numbered, ruled list. Numbers are used because they are a real sequence.
- **"What keeps the score honest"** is a definition list, not five identical cards.
- **Results** come from the API, with a pass/fail bar of one segment per test question.
- **The app dashboard** is a working tool: a summary strip, filters with counts, search, and a table that stacks into rows on smaller screens.

## Removed from v1

The v1 blue gradient, grain, cursor spotlight, hover lift and magnetic button. Later, at the owner's request,
motion came back in forge colours: a slow ember glow drifting behind every page (transform only, frozen for
reduced motion), scroll-driven reveals using CSS view timelines, an ember top strip, and a floating navigation
button in place of the sidebar.
Motion that answers an action stays: chat bubbles, the typing indicator, the tab pill, the build timeline and charts drawing once.
