# Credits and licences

## Design references (inspiration only, nothing copied)

Checked on 27 November 2026. No code, asset, image, logo, brand name, copy or exact layout
from these sites is used in ForgeAI.

| Source | Licence / terms found | What we used |
|---|---|---|
| HorizonX, horizonx.so | Paid subscription UI library | Nothing. Layout ideas only, rebuilt from scratch |
| Grainient, grainient.supply | Paid assets ("Pro access"); its licence agreement page needs a sign-in, so the terms could not be read | Nothing |
| Arc UI, uiarc.dev | Free components MIT (© 2026 Elia Kuratli); Pro components under a paid licence that forbids redistribution | No code. The sliding-tab idea is reimplemented with Framer Motion `layoutId` |
| uberdesigner, uberdesigner.ai | Template licence: personal use on the free plan, commercial use needs a paid plan, no redistribution | Nothing. Hero composition idea only |
| Bencho, bencho.dev | Free blocks MIT; Pro blocks under the Bencho Pro licence (no passing on as blocks); site, name and mark all rights reserved | No code. Rolling-counter and hover ideas reimplemented |
| @uisabor post on X, status 2125154776019296658 (20 landing pages) | Public post, no licence granted | No images or layouts copied; general direction only (light pages, product visual beside the headline, a coloured band) |
| @UTD_CLIFF post on X, status 2125925208716411388 (colour combinations) | Public post, no licence granted. Colour values are not copyrightable | The six ember hex values, plus gold #8A6200/#B78400 and crimson #A83D5A for scores. No images used |
| The "design kit" list (Google Fonts, Typescale, Realtime Colors, Happy Hues, Coolors, UI Colors, Radix Colors, Lucide, Phosphor, Tabler, Icônes, uizze) | Tools, not assets | Used Google Fonts' Bricolage Grotesque (via Fontsource) and Phosphor icons; nothing else bundled |

## Bundled software

From each package's `package.json` in `frontend/node_modules`.

| Package | Licence |
|---|---|
| Bricolage Grotesque font (`@fontsource-variable/bricolage-grotesque`) | SIL Open Font License 1.1 |
| Geist Mono font, code only (`@fontsource-variable/geist-mono`) | SIL Open Font License 1.1 |
| @phosphor-icons/react (app icons) | MIT |
| react, react-dom | MIT |
| framer-motion | MIT |
| recharts | MIT |
| @tanstack/react-query | MIT |
| react-router, react-router-dom | MIT |
| tailwindcss, @tailwindcss/vite, tw-animate-css | MIT |
| radix-ui (via shadcn/ui components, copied into `src/components/ui`) | MIT |
| shadcn | MIT |
| sonner | MIT |
| clsx, tailwind-merge | MIT |
| class-variance-authority | Apache-2.0 |
| lucide-react (icons inside shadcn/ui components) | ISC |
| diff | BSD-3-Clause |

The favicon and logo mark (three stacked pills) are original to this project.
