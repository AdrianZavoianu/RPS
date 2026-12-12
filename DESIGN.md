# RPS Design System

**Modern Minimalist Data Visualization Aesthetic**

---

## Design Philosophy

### SAS review surfaces

SAS workbook review reuses `WorkbookPreviewWidget` and the existing form text
styles. It shows package version, producer, digest state, warnings and raw
workbook SHA-256 in selectable plain text. Row counts are labelled **Workbook
rows (IMPORT_DATA)** and retain each normalized/cache category's granularity.
The window has no import action or project-name/catalog lookup. The ordinary
Import Project dialog shares the summary renderer and retains its import flow.

Receipt review opens the existing project-detail layout, expands and selects the
exact receipt result set, and synchronizes its analysis context. A persistent
selectable label below the header identifies the opened receipt D5, workbook
SHA-256 and actual receipt row counts. These describe the opened observation;
changing the selected set withdraws its Running association. Pending dialogs,
unsaved session changes and active workers refuse external close with an
actionable status message. Save/Cancel resolves dialogs explicitly; the app does
not discard pending edits to satisfy SAS Down.

### SAS suite header

In a SAS project launch only, `ProjectHeader` shows the SAS suite header after the
project title: a muted status word, then one flat tool button per loaded app in roster
order with the SAS strip's state shape (16-unit grid, 1.4 stroke, `muted`) and
`APP  State` text. The current app is checked with the accent underline used by the
NLTHA/Pushover tabs and is not focusable or clickable; the others take keyboard focus
(accent focus border) and activate on click or Space. Overflow scrolls horizontally
and focus reveals the focused entry. An activation shows its outcome word for 3 s.
When SAS is unreachable or unverified all entries are disabled and the status reads
"SAS unavailable", with the reason as tooltip.

### Core Principles
1. **Minimalist** - Remove unnecessary visual elements
2. **Data-First** - Let the data and content speak
3. **Tech-Forward** - Modern, technical aesthetic
4. **Subtle & Refined** - Gentle interactions, no harsh contrasts
5. **Consistent** - Predictable patterns across the entire app

### Visual Identity
- Clean geometric shapes over colorful icons
- Monochrome hierarchy with selective color accents
- Transparent layers that blend seamlessly
- Generous whitespace for breathing room
- Typography-focused with clear hierarchy

---

## Color Palette

### Background Layers
```css
--bg-primary:   #0a0c10  /* Main app background */
--bg-secondary: #161b22  /* Cards, panels, elevated surfaces */
--bg-tertiary:  #1c2128  /* Nested panels, input fields */
--bg-hover:     rgba(255, 255, 255, 0.03)  /* Subtle hover state */
--bg-caption-hover:   rgba(255, 255, 255, 0.08)  /* Window control hover */
--bg-caption-pressed: rgba(255, 255, 255, 0.05)  /* Window control pressed */
```

### Text & Foreground
```css
--text-primary:   #d1d5db  /* Main content text */
--text-secondary: #9ca3af  /* Secondary text, labels */
--text-muted:     #7f8b9a  /* Disabled, placeholder text */
--text-accent:    #67e8f9  /* Selected, highlighted text (cyan) */
```

### Accent & Interactive
```css
--accent-primary:   #4a7d89  /* Buttons, primary actions (teal) */
--accent-secondary: #67e8f9  /* Selection, highlights (cyan) */
--accent-hover:     rgba(74, 125, 137, 0.18)  /* Accent hover state */
--accent-selected:  rgba(74, 125, 137, 0.12)  /* Accent selection bg */
```

### Borders
```css
--border-default: #2c313a  /* Standard borders */
--border-subtle:  rgba(255, 255, 255, 0.05)  /* Barely visible dividers */
```

### Semantic Colors
```css
--success: #10b981  /* Success states */
--warning: #f59e0b  /* Warnings */
--error:   #ef4444  /* Errors */
--info:    #3b82f6  /* Info messages */
```

---

## Typography

### Font Stack
```css
font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
```

### Size Scale
```css
--text-xs:   12px  /* Metadata, tiny labels */
--text-sm:   13px  /* Secondary content, captions */
--text-base: 14px  /* Body text, standard content */
--text-md:   16px  /* Subheadlines */
--text-lg:   18px  /* Section headers */
--text-xl:   24px  /* Page titles */
--text-2xl:  32px  /* Page headlines */
```

### Font Weights
```css
--weight-normal:   400  /* Body text */
--weight-medium:   500  /* Subheaders, emphasis */
--weight-semibold: 600  /* Headers */
```

---

## Spacing System

### Scale (4px base)
```css
--space-1:  4px   /* Tight spacing within components */
--space-2:  8px   /* Standard component padding */
--space-3:  12px  /* Between related elements */
--space-4:  16px  /* Between sections */
--space-6:  24px  /* Between major sections */
--space-8:  32px  /* Between page sections */
```

### Component Padding
- **Buttons**: `12px 28px` (primary/secondary), `10px 20px` (ghost)
- **Input Fields**: `8px 12px`
- **Cards**: `16px` to `24px`
- **Panels**: `24px` (outer), `16px` (inner)

---

## Components

### Buttons

**Primary Button**
```css
background: #4a7d89;
color: #ffffff;
border: none;
border-radius: 999px;
padding: 12px 28px;
font-weight: 600;
font-size: 15px;

hover: background: rgba(74, 125, 137, 0.18);
```

**Secondary Button**
```css
background: #161b22;
color: #d1d5db;
border: 1px solid #2c313a;
border-radius: 999px;
padding: 12px 28px;
font-weight: 600;
font-size: 15px;

hover: background: rgba(255, 255, 255, 0.03);
       border-color: #4a7d89;
       color: #4a7d89;
```

**Ghost Button**
```css
background: transparent;
color: #d1d5db;
border: 1px solid #2c313a;
border-radius: 999px;
padding: 10px 20px;
font-weight: 500;
font-size: 14px;

hover: border-color: #4a7d89;
       color: #4a7d89;
```

### Input Fields
```css
background: #1c2128;
color: #d1d5db;
border: 1px solid #2c313a;
border-radius: 6px;
padding: 8px 12px;

focus: border-color: #4a7d89;
```

### Checkboxes
```css
/* Unchecked */
indicator: width: 18px; height: 18px;
           border: 2px solid #2c313a;
           border-radius: 3px;
           background: #0a0c10;

/* Checked */
indicator-checked: background: #4a7d89;
                   border-color: #4a7d89;
                   image: state.checkmark icon, tinted #ffffff (qss_icon_url);

/* Hover */
hover: border-color: #4a7d89;
       background: #161b22;
```

### Cards & Panels
```css
background: #161b22;
border: 1px solid #2c313a;
border-radius: 8px;
padding: 16px to 24px;
box-shadow: none;  /* No shadows in dark mode */
```
Note: project cards use a 12px radius for a softer appearance.

### Tree/Navigation Items
```css
/* Default */
background: transparent;
color: #9ca3af;
padding: 7px 10px;
border-radius: 5px;

/* Hover */
hover: background: rgba(255, 255, 255, 0.03);
       color: #d1d5db;

/* Selected */
selected: background: rgba(74, 125, 137, 0.12);
          color: #67e8f9;
```

**Engineering result hierarchy**

- Keep result families grouped by structural host. Wall shear hinges live under
  `Elements → Walls → Wall Shear Hinges`, not under beam hinges.
- Brace U1 axial hinges live under `Elements → Braces → Axial Hinges`, separate
  from brace axial forces, wall U2 shear hinges, and beam R3 rotation hinges.
- Put the aggregate view first (`All Displacements`), followed by each wall with
  `Displacement` and `Max/Min` children for over-height review.
- Show a result section only when that result type is available for the selected
  result set; retain the normal disabled placeholder when host elements are absent.
- Mirror the same wall hierarchy in comparison sets: `All Displacements` first,
  then each wall's displacement-over-height comparison.
- Mirror the brace axial-hinge hierarchy in comparison sets, with
  `All Displacements` before each brace's displacement-over-height comparison.
- Under comparison-set Joints, show joint reactions as two explicit entries:
  `Compression` and `Tension`; do not collapse the two envelopes into one plot.

### Tables

Beam hinge tables and exports lead with `Story`, `Frame/Wall`, `Unique Name`,
`Step Type`, `Hinge`, `Generated Hinge`, and `Rel Dist`, followed by each push/load
case value. Unique Name is the source frame identifier, never a repeated beam
label or generated hinge. Distinct hosts, hinges, and Max/Min steps remain
separate rows. Missing historical identifiers are blank. Table rotations use
percent; Excel exports retain radians.

```css
/* Header */
th: background: #161b22;
    color: #9ca3af;
    font-weight: 500;
    font-size: 13px;
    border-bottom: 1px solid #2c313a;

/* Cells */
td: color: #d1d5db;
    font-size: 14px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.05);

/* Row hover */
tr:hover: background: rgba(255, 255, 255, 0.02);
```

---

## Icon System

### Semantic identity

Use a stable semantic ID and a separate Qt icon slot for an action or engineering
quantity. Unicode diamonds, triangles and branch prefixes are legacy decoration,
not the policy for new result categories. Keep names, units, directions and
statistics as text. In particular, retain `Compression (Max)` and `Tension (Min)`;
an arrow or color does not establish the force sign or structural acceptance.

- Story drift describes relative offset across one storey; floor displacement
  describes offset from a fixed datum.
- Soil pressure is distributed contact response; a joint reaction is a discrete
  nodal force. Vertical displacement is a separate quantity.
- Plastic rotation is a local member-end response, not an object-rotation tool.
  Wall U2 and brace U1 plastic hinge **displacements** remain distinct from
  rotations and forces.
- Comparison profiles remain independent; envelopes are separate extrema, not
  simultaneous deformed shapes or probability intervals.
- Slower/Faster change playback rate: their glyphs use rate minus/plus,
  while Play, Pause and Reset remain separate commands.

### Artwork and rendering

- Use `gui.icons.qt_adapter.get_icon()` with canonical IDs declared in
  `resources/icons/manifest.json`. The same meaning uses the same core glyph in
  every context. Do not substitute a generic chart for an unknown quantity.
- Monochrome SVGs use a `0 0 24 24` viewBox and `currentColor` or `none` for both
  stroke and fill. New family target: 1.75-unit strokes, rounded caps, a 2-unit
  safe margin and at most one modest filled anchor. Simplified 16px optical
  masters may use 2-unit strokes. Inspect actual painted bounds and negative space.
- Set logical icon slots explicitly: normally 16px in trees/tabs, 18–20px in
  compact controls. The adapter renders for the actual DPR and control state.
  Existing Plot/Table/Delete vectors retain their original 2-unit geometry during
  the migration; they are conventional controls, not generated domain artwork.
- Foreground roles come from `design_tokens.PALETTE`. Result tabs use their teal
  selected foreground; tree selection uses cyan; filled buttons require explicit
  contrasting foregrounds. Hover, checked, selected and disabled are distinct.
- Native disclosure, report inclusion checkboxes (including mixed parents),
  semantic icons and labels occupy separate slots. Keep native interactions and
  keyboard behavior. Never strip prefixes from arbitrary user names.
- Preserve labels and tooltips; give icon-only controls explicit accessible names.
  Optional icons must fit the existing layout and are not required on every button.

### Migration state

The user approved the revised 12-concept pilot on 2026-10-15, retaining five
initial directions and approving seven replacements. The review and rejected
studies remain in `../RPS-evidence/input/icon-review/pilot-review.html`. Generated rasters stay
outside shipped resources; the native catalogue is `../RPS-evidence/input/icon-review/native/catalogue.png`.

The registry contains 58 IDs: 55 native glyphs with 16/24 optical masters and
three retained conventional vectors. All 47 current configured result keys resolve.
Results and comparison trees, report inclusion trees, playback, settings,
Plot/Table/Delete, import selection and warning controls use the shared system.
Disclosure and QSS marks use registry SVGs through Qt's native style engine.
Decorative heading prefixes are removed at construction sites; user names remain
untouched. Text-only optional actions remain text-only. Existing PNG wordmarks
remain branding; `RPS.ico` derives from the existing header mask.

Requested DPI/state rendering and isolated desktop fixtures are verified. Physical
monitor transfer and a human engineering-data review of the packaged client remain
manual acceptance checks. See `ARCHITECTURE.md` for implementation and evidence.

---

## Layout Patterns

### Window Chrome

The main and project windows have no native title bar. The header row is the
caption: drag it to move, double-click it to maximize/restore, Alt+Space for the
system menu. Buttons and tabs inside it keep their own clicks.

- Controls sit at the end of the header row: minimize, maximize/restore, close
  (`window.minimize`, `window.maximize` / `window.restore`, `core.close`).
- Buttons are 40x28 with 16px glyphs and 4px radius. Glyphs are `text_secondary`
  and brighten to `text_primary` on hover over `bg_caption_hover`. Close hovers
  `error_hover` with a white glyph. They are not tab stops, like native caption
  buttons.
- The project header separates the controls from Settings with a 1px border
  separator and uses a 4px right margin.
- The window keeps the native resize edges, snap, shadow and rounded corners.

**Dialogs** get the same treatment from one app-wide hook, with no per-dialog code:
- A 44px title row: the window title (14px, 600, `text_primary`) starting at the
  dialog's content margin, then close; message boxes included. It adds to the
  dialog's height rather than squeezing the content.
- No minimize: a minimized owned modal has no taskbar button to return from.
- Maximize/restore only on resizable dialogs of at least 640x480.
- The report window's settings bar is its title row: window title, separator, the
  report controls, then maximize/restore and close at the end.

### Dialog Layout

- **Footer**: right-aligned, Cancel (secondary) then the one primary action. In
  `QMessageBox`/`QDialogButtonBox` the default button is primary and the rest
  secondary. A destructive confirmation names the action ("Delete", `danger`) and
  makes Cancel the default.
- **Enter runs the primary action**: Enter pressed in a field runs the dialog's default
  button, which is its primary button. `create_styled_button` makes only the `primary`
  variant auto-default, so Enter never runs Cancel or Browse; another button still takes
  Enter while it has focus. A dialog with two primary buttons names its default with
  `setDefault`.
- **Sections** (`QGroupBox`): a heading above the content (`text_secondary`, 600,
  flush with the content edge) and no frame of its own. The list, table or log
  inside is the only framed surface; section layouts use `(0, 4, 0, 0)` margins.
- **Surfaces**: dialog background `bg_secondary`; inputs and lists `bg_primary`.
- **Inputs**: 1px border, 6px radius, `8px 12px` padding. Empty required fields
  are not highlighted; the disabled primary action marks what is missing.
- **Select all / none**: small secondary buttons "All" / "None".
- **Row actions**: `danger_outline` for a destructive action repeated per row; other row
  actions are `ghost` (Manage Results: History, Rename, Delete).
- **Read-only tables in dialogs** use `FormStyles.table()` (framed `bg_secondary`
  surface, quiet grid, muted 12px header), without selection or focus frame.
- **Import history** (Manage Results → History): plain sentences first, stating what the
  record does not say ("Not recorded" for imports before provenance, mixed code, orphaned
  or unverifiable events), then one row per import: local time, import, outcome, source
  file names (SHA-256 in the tooltip), code (version @ commit, "+ uncommitted changes",
  or "unknown"), environment (matches lock, differs, or not checked). Unknown is never
  shown as clean.
- Size dialogs to their content; no explanatory text that repeats the title.

### Panel Layouts

**Sidebar Navigation**
- Width: `200px` - `250px`
- Background: Transparent or `#0a0c10`
- Padding: `8px 4px`

**Content Area**
- Margin: `16px` from container edges
- Padding: `24px` for cards
- Spacing between elements: `16px`
- Empty and error states: the project window has no status bar, so a view with no data
  or a failed load replaces the views with one inline message (`ContentArea.show_message`):
  muted text for "no data", `danger` for a failure, which names what failed. The story
  selector stays so a story-scoped view can still switch story. Successful loads show no
  confirmation.

**Splitters**
- Handle width: `8px`
- Handle color: Transparent
- Hover: `rgba(255, 255, 255, 0.05)`

---

## Tables & Data Grids

### Styling & Geometry
- Background: `#0a0c10` (main table), `#161b22` (header)
- Gridlines: `#1e2329` (1px interior borders)
- Header Text: `#4a7d89` (default), `#67e8f9` (hover), `#ffffff` (selected)
- Cell Text: `#d1d5db` (default text) or dynamic result gradient color
- Selected Row: `#1f2937`
- Selected Column: `#1a2a30` (subtle teal tint)

### Value-Based Sorting & Header Interactions
- **Header Click Interaction**: Clicking any column header sorts table rows by value and toggles order (`AscendingOrder` ↔ `DescendingOrder`).
- **Default Order by Type**:
  - `Story` / Alphanumeric columns: Defaults to `AscendingOrder` (natural sort: e.g. Base → Roof, Story 1 → Story 10).
  - Numeric Value columns (load cases, `Avg`, `Max`, `Min`): Defaults to `DescendingOrder` (highest values at top).
- **Sort Indicators**:
  - Rendered cleanly via `SelectableHeaderView` with a geometric triangle (3.5px width, 3.0px height) on the right side of the header section.
  - Upward triangle for Ascending, downward triangle for Descending.
  - Matches current header state color (`#ffffff` selected, `#67e8f9` hovered, `#4a7d89` default).
- **Load Case Selection & Plot Sync**:
  - Clicking a load case column header sorts by that case and ensures that load case is highlighted in the accompanying plot and table.
- **Row Highlighting Persistence**:
  - Row highlighting by Story column click tracks story names across sorts, ensuring user-selected stories remain highlighted regardless of row repositioning.

### Summary Table
- The result set's Summary view ("Summary - Governing Values") is one table, one row per
  result type and direction: Result (label with unit), Governing Value, Location, Load Case,
  Mean at Location, Load Cases. Its empty state reads "No results stored for this result
  set"; a type that cannot be read shows the view's error message naming it.

### Copying Tables
- Right-click a result table for **Copy table** and **Copy column** (the column under the
  pointer); Ctrl+C copies the whole table once the table has been clicked. Tables take click
  focus for this only and draw no focus rectangle.
- The clipboard holds tab-separated text with the header row, in the displayed sort order,
  without hidden rows or columns; an absent value ("-" or an em dash) becomes an empty cell,
  so the text pastes into Excel cells.

---

## Keyboard and Context Menus

### Results Tree
- **Enter** loads the current item. Arrow keys move as usual; the item reached loads after a
  200ms pause, so holding a key loads only where it stops.
- **Filter**: a box under the Results title, placeholder "Filter results (Ctrl+F)". Ctrl+F
  focuses it, Esc clears it and returns to the tree, Enter or Down moves to the tree. Matching
  items stay with their ancestors (expanded) and subtrees; clearing restores the earlier
  expansion and keeps the selection. No match replaces the tree with the muted message
  `No matches for "<text>"`.

### Projects Page
- A filter box, "Filter projects (Ctrl+F)", matches name or description; Esc clears it,
  Enter or Down moves to the first card. A **Sort** combo offers "Newest first" (default) and
  "Name".
- Empty states: "No projects imported yet. Use the Home page to import results." and, while
  filtering, `No projects match "<text>".`
- Card kinds (`gui/project_grid_widget.py`), all the same size and filtered and sorted
  together:
  - **Project**: counts, **Open** (`cardPrimaryAction`) and the delete icon.
  - **Unreadable** (registered, database missing or unreadable): the reason in the danger
    colour (`cardError`) and only **Remove registration** (`cardSecondaryAction`, neutral
    outline), confirmed in a message box that says the files are kept. No Open, no Delete.
  - **Not registered** (a copied folder): a neutral `cardBadge` "Not registered" and the
    folder name under the title; **Register** (`cardPrimaryAction`) when it can be
    registered, else the reason (`cardError`) and no button.
  - **Register all (N)** (`secondaryAction`) appears beside Import Project while N > 0
    folders can be registered; refusals are listed in one warning box.
  - Enter or Down from the filter focuses the first card that has a button.

### Plots
- Every result plot has a context menu (right-click, Menu key or Shift+F10) with **Copy
  image** and **Save image as...** (PNG). The image includes the view's external legend and is
  rendered at twice the screen resolution or more, so it stays sharp in documents. A failed
  save or an empty plot is reported in a message box.

---

## Animations

### Timing
```css
--duration-fast:   100ms  /* Micro-interactions */
--duration-base:   200ms  /* Standard transitions */
--duration-slow:   300ms  /* Complex animations */
```

### Properties to Animate
- `background-color` - Hover, selection states
- `color` - Text color changes
- `opacity` - Show/hide elements

### Do NOT Animate
- Borders (usually)
- Width/height (causes layout shifts)
- Font properties

---

## Do's and Don'ts

### Do
- Use geometric shapes for icons
- Keep backgrounds transparent or minimal
- Use subtle hover states (3-5% opacity)
- Apply consistent spacing (4px base)
- Use cyan (#67e8f9) for selections
- Animate at 200ms
- Use 8-12px border radius for cards/actions, 6px for inputs

### Don't
- Use colorful emoji icons
- Use heavy box shadows in dark mode
- Use bright, saturated colors
- Use font-weight 700 unless necessary
- Add borders everywhere
- Animate width/height

---

## Implementation

**When creating new components:**
1. Start with transparency - Add background only if needed
2. Use the color palette - Don't introduce new colors
3. Follow spacing scale - Use 4px increments
4. Keep it minimal - Remove decoration until it looks wrong
5. Test hover states - Should be barely visible but noticeable

**Reference files:**
- `src/gui/design_tokens.py` - Palette, spacing, typography, form styles
- `src/gui/styles.py` - Global stylesheet
- `src/gui/ui_helpers.py` - Component creation utilities

---

**Last Updated**: 2026-12-11
**Status**: Active - Apply to all new components
