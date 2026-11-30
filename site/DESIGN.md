# Course design

The site reads like a field guide. A reader can follow the numbered lessons
in order, look up a protocol fact while reading, or return to the exact
source behind an observation.

## Paper and ink

| Role | Light | Dark | Use |
| --- | --- | --- | --- |
| Paper | `#f8f7f1` | `#161d19` | Page and navigation background |
| Inset | `#eeeee4` | `#222c25` | Table headings and quiet controls |
| Ink | `#1e2c23` | `#f0f1e6` | Titles and body text |
| Pencil | `#505d52` | `#b5c2b5` | Metadata and supporting text |
| Rule | `#c9cdc0` | `#435148` | Section and row boundaries |
| Accent | `#176247` | `#a6dfb5` | Links, focus and the current lesson |

The course diagram uses a fixed dark print plate in both themes. A solid
line traces the public chain. A dashed branch connects the selected block
to the local simulation. Matching light faces identify their shared state.
The drawing is schematic and carries no measured values.

## Type and spacing

Self-hosted Instrument Serif sets English display titles. Local Song or
Ming faces set Chinese titles. The reader's system sans serif sets prose
and navigation. Monospace is reserved for code, lesson numbers and figure
labels. Numbers in tables use tabular figures.

The scale runs from 0.8125rem metadata and 1rem text to 1.5–2rem row and
section headings. The course title scales with the viewport. Body text
uses a 1.65 line height. Spacing steps are 0.25, 0.5, 0.75, 1, 1.5, 2 and
3rem. Rules separate entries. A small 0.25rem radius marks controls.

## Pages

- The home page introduces the course alongside the fork diagram. Its primary
  link opens the first available lesson. An ordered list shows each lesson's
  source title, opening paragraph and tools. The margin holds the working
  rules and links to the available reference pages.
- Starlight supplies navigation, the language and theme selectors, search,
  article outlines and the edit link. The course mark links to the current
  language's home page. Underlined article links and focus outlines remain
  visible against the paper.
- On phones the diagram follows the introduction and the working rules
  precede the lesson list. Wide tables scroll inside focusable regions.
  Figures keep their aspect ratio and code scrolls within its own block.
