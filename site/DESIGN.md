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

Lesson plots use the page's paper and ink. The site embeds each plot as an
external image with the README's localized alt text. Both languages share
the same file. The build reserves each SVG's intrinsic dimensions so a
plot can load as it approaches the viewport without moving the text. The
shared palette is added to the SVG copy. The image inherits the page's selected color
scheme, including when it differs from the operating system. Data marks
keep the shapes and colors used in the lesson.

## Type and spacing

Self-hosted Instrument Serif sets English display titles. Local Song or
Ming faces set Chinese titles. The reader's system sans serif sets prose
and navigation. Monospace is reserved for code, lesson numbers and figure
labels. Numbers in tables use tabular figures.

The scale runs from 0.8125rem metadata and 1rem text to 1.5–2rem row and
section headings. The course title scales with the viewport. Body text
uses a 1.65 line height. Chinese uses 1.8 for prose, local Song faces for
headings and the system UI, PingFang, Microsoft YaHei or Noto Sans CJK for
text. Strict punctuation breaks and native mixed-script spacing keep numbers
and Latin words together. Code preserves literal spacing. Spacing steps are 0.25, 0.5, 0.75, 1, 1.5, 2 and
3rem. Rules separate entries. A small 0.25rem radius marks controls.

## Pages

- The home page introduces the course alongside the fork diagram. Its primary
  link opens the first available lesson. The introduction describes the
  independent review and repairs after writing, and the block or observation
  window behind a result. A corrections link appears there when the record is available.
  Jump links lead to venue groups.
  Each group keeps the original lesson numbers, titles and opening paragraphs.
  A quiet line names the tools, figure availability and languages. A lesson
  keeps its place in the numbered reading sequence across groups. A comparison
  names both markets, including Binance market data where it supplies the
  price benchmark. A shared tool such as Multicall3 does not add a venue.
  The margin holds the working rules and links to the available reference pages.
- Starlight supplies navigation, the language and theme selectors,
  article outlines and the edit link. The course mark links to the current
  language's home page. Underlined article links and focus outlines remain
  visible against the paper.
- The search button and keyboard shortcut open a native dialog. Pagefind
  loads its search interface on first open. The search field takes focus,
  and Escape returns the reader to the page.
- Below each lesson title, readers see the tools used by the run instructions,
  a source-directory link and the available translation. Previous and next
  use the adjacent published numbers, including across gaps. Tables scroll
  as a grid. Bare addresses and transaction hashes use the same unbroken
  type as inline code. Long tokens can scroll within
  the prose when they exceed its width.
- Reference pages take their title from the source H1. Both menus keep the
  short names and order of the three original references, followed by new
  documents in filename order. A Chinese menu marks an English fallback.
  Article headings have a small `#` permalink, visible on touch screens,
  hover and keyboard focus. The heading text and outline stay readable.
  Protocol facts open with a row of section jump links that wraps on phones.
  Fact numbers in prose lead directly to the cited entries. Translated
  section headings also accept the English fragments used by lessons.
  The literature outline lists major sections. Evidence labels stay beside
  the figure they qualify, set in pencil ink, and citations can wrap.
- Sharing uses the source title and a short description in the article's
  language. A single 1200 × 630 PNG carries the course mark and fork diagram
  on the dark print plate. The build renders it locally. Pages has one error
  document, with direct links to both lesson indexes even from nested URLs.
- Name each scrollable table by number and section. Blank key/value table
  headings become row headers; a source title over the two columns becomes
  a caption. Wide code can be reached with the keyboard. The search
  control's accessible name includes its visible shortcut. The opening
  mainnet fact entries sit under a venue heading like the later sections.
- On phones the diagram follows the introduction and the working rules
  precede the lesson list. At the narrowest widths the rules and references
  share the row equally to fit both Chinese headings. Wide tables scroll inside focusable regions.
  Figures keep their aspect ratio and code scrolls within its own block.
- Colors, type and navigation use the common stylesheet. The course index,
  table layout, lesson navigation, evidence labels, fact index and heading
  links load their own styles where needed. Only articles with code run the
  overflow observer. Readers fetch another page by navigating to it.
