# APCC Gerador de Equipas — desktop

Native desktop version of the team builder, built with PySide6 (Qt 6). No
browser engine and no web server — real Qt widgets, native file dialogs, native
drag-and-drop, and a local SQLite database for camps and saved teams.

## Running

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./run.sh
```

`./run.sh --database /path/to/other.db` opens a different database, which is
handy for trying things out without touching your real camps.

### The icon in the taskbar (Linux)

```bash
./install-desktop.sh
```

This puts a desktop entry in `~/.local/share/applications`, which is what gives
the app its name and its icon in the applications list and the dock.

A Linux shell does not take the taskbar icon from the running window: GNOME reads
the window's app id (Wayland) or `WM_CLASS` (X11), finds the `.desktop` file that
claims it and draws *that* file's `Icon=`. Without the entry the window is simply
unrecognised and gets the generic placeholder — `main.install_icon` can load
`assets/icon.png` perfectly and it changes nothing. The entry points at this
checkout, so re-run the script if you move it. Windows and macOS need none of
this; they use the icon Qt sets.

## Tests

```bash
./run-tests.sh
```

428 checks covering the generators, their conflict separation and their
indifference to friendships, the search matching rules, CSV import,
PDF export, the `.equipas` round trip and the files it refuses, the database layer,
the camarata derivation and its colour ramp, and the window itself — including
the participant card's right-click menu and the `⋯` control, real drop events,
inline renaming of camps, saved teams and teams on the board, the menu bar and
generation mode, and the full save/load/switch-camp flows. They run on Qt's
offscreen platform, so no display is needed.

## Saving your work

Everything lives in one SQLite file, created on first run:

```
~/.local/share/APCC Gerador de Equipas/camps.db     # Linux
~/Library/Application Support/APCC Gerador de Equipas/camps.db   # macOS
%APPDATA%\APCC Gerador de Equipas\camps.db          # Windows
```

A **camp** holds a roster of participants and any number of named **team
arrangements** — "Equipas dia 1", "Jogos da tarde", and so on. Generating teams
again never overwrites one that was saved.

Saving is explicit. Nothing is written until you ask:

| Action | What it writes |
| --- | --- |
| `Guardar` (Ctrl+S, or the toolbar button) | the camp's participant roster |
| `Guardar ▾ → Guardar equipas…` (also in `Ficheiro`) | the current teams, under a name you choose (and the roster, since the teams reference it) |
| clicking saved teams in the sidebar | nothing — loads that arrangement back onto the board |
| `+ Novo campo` / `Renomear` / `Eliminar` | the camp record itself, immediately |
| renaming a camp or a saved arrangement | that record's name, immediately |
| F2 on a sidebar row | renames it in place, once the new name is legal |
| renaming a team | nothing on its own — the name is written by `Guardar equipas` |

## Levar os dados para outro computador

`Ficheiro → Exportar dados…` writes every camp to a single `.equipas` file;
right-click a camp in the sidebar → `Exportar…` writes just that one.
`Ficheiro → Importar dados…` reads either back. Unlike the CSV, this carries
everything: alcunhas, flags, conflicts, friendships and every saved arrangement
with its team names.

It is JSON, not a copy of the database. A `.db` can only be swapped in wholesale,
never merged with camps you already have — and an older app opening a newer one
misreads it in silence, since migrations only ever run forward. Reading a foreign
`.db` would also mean migrating the user's own source file just by looking at it.
The format keys participants by uid rather than by row, so a future migration
doesn't invalidate the files you exported today. You can open one in a text
editor and read it.

**Importing only ever adds.** Nothing already in the database is overwritten or
deleted, the camp on screen is left exactly as it is — unsaved work included —
and a name already taken comes in as `Campo Verão (2)`. There is no "replace"
and no merge into an existing camp: reconciling two edited copies of the same
roster needs a person, not a rule. A file that fails to read is rejected before
anything is written, and a write that fails partway takes back the camps that
run created.

What doesn't travel: the `created_at`/`updated_at` timestamps, which the import
stamps afresh, and the UI preferences in `app_state` — those describe a window,
not a camp. Exporting writes what is *stored*, so exporting the open camp with
unsaved changes asks whether to save first.

## Where the actions are

The toolbar holds how many teams, how to build them, which name the cards carry,
`Gerar`, `Guardar`, and the search box. Everything else is in the menu bar, on
the same argument the camps sidebar already made: the things you reach for twice
a session shouldn't crowd the things you reach for all day. Search is on the
toolbar rather than behind its shortcut because the people who most need to find
one name on a full board are the least likely to know a shortcut exists.

**`Guardar` is a split button.** Its body saves the roster (`Ctrl+S`); its arrow
offers `Guardar equipas…`, the named team arrangement. Saving here is explicit
and there are two different things to save, so both live in the place you'd look
for saving rather than one of them a menu away.

| Menu | Holds |
| --- | --- |
| `Ficheiro` | Novo campo · Guardar (Ctrl+S) · Guardar equipas… · Exportar PDF… (Ctrl+P) · Exportar dados… · Importar dados… · Sair |
| `Equipas` | Gerar (Ctrl+G) · Modo ▸ · Ordenar por idade ▸ · Limpar equipas |
| `Participantes` | Adicionar participante… (Ctrl+Shift+N) · Importar CSV… · Procurar participante… (Ctrl+F) · Mostrar alcunhas |

**Balanced or by age is a mode, not a second button.** The pair beside the team
count picks how `Gerar` builds them; `Equipas → Modo` is the same setting.

**Both modes try to keep conflicting participants apart, and both treat it as
best effort.** Separating everybody is graph colouring, and a roster can simply
make it impossible — three people who all conflict cannot be split across two
teams. What neither mode will do is bend its own rule to manage it: team sizes
stay within one of each other, and the repair pass only ever *swaps* people, so
the sizes it was handed are the sizes it returns. Age-grouped pays for it in a
different currency — a resolved conflict means one pair traded across a band
boundary, so the bands are no longer strictly ascending. The swap is restricted
to adjacent teams and prefers the closest match in age, which bounds the damage
to roughly one inversion per swap. When a pair can't be separated they are left
together, the status bar says how many, and the red stripes show which.

Actions that need teams — `Guardar equipas`, `Exportar PDF`, `Limpar equipas` —
grey out until there are some, rather than appearing and disappearing.

**Sorting belongs to the view**, so its control sits on the board it sorts, not
in the toolbar. It cycles ↑ → ↓ → off; the off state puts the teams back in the
order they were built. Team membership never changes either way.

**Adding a participant happens in the unassigned panel**, where the new person
will land — the `＋` beside its heading. **Flagging, recording conflicts and
friendships, and removing a participant live on the card's right-click menu**, so a roster of
thirty doesn't read as thirty standing invitations to delete somebody, and a
mis-aimed click can't. The card itself only ever shows its stripes: those are a
state, not a button.

## Flags on a card

A card carries up to three coloured bars down its left edge, stacked outwards in
a fixed order so one that has several still reads at a glance. They can't reuse the
card's fill or border — the fill is the camarata age ramp and the border is
gender — and the left edge has the advantage that every card's bars land on the
same x, so a column of thirty is one glance rather than thirty.

**Amber is `Marcar como problemático`**, the standing per-person flag. It is a
property of the person, true wherever the card is, so it goes outermost.

**Red is a conflict**, and it only appears while the pair are *actually sharing a
team*. `Conflitos…` opens a checkbox list of the rest of the roster; ticking
someone records it on both people at once, and the relation is symmetric
everywhere after that — there is no "Ana's list" and "Bruno's list" to disagree.
Recording a conflict lights nothing up on its own. Drag the two onto the same
team and both cards take the stripe; drag one away and it clears. That is the
distinction worth keeping: the amber flag is about a person, the red one is about
the board you are currently looking at, which is why it sits inside.

Red here is a step darker than the mixed-camarata border below, on purpose — a
mixed camarata already draws a dashed red border *around* the stripe, and the
same red inside it reads as one smeared shape rather than two marks.

Both generators try to keep conflicting people apart (see below), so the stripe
usually only shows up after you have moved somebody by hand.

**Blue is a brother or a friend**, recorded through `Irmãos e amigos…` — the same
checkbox list, symmetric in the same way, kept on the roster in the same way. It
shows under exactly the same condition as red: only while the pair are actually
sharing a team.

What it does *not* do is affect the draw. Neither generator reads it — it never
pulls a pair together and never keeps them apart, and generating twice from the
same roster gives the same boards whether or not anyone is recorded as friends.
Pulling friends together would quietly undo the mixing the app exists for, and
the thing the user is watching for is whether a pair *did* land together, which
is what the mark answers. It sits innermost because it is the one bar that isn't
a warning; a card can carry all three at once — brothers who still shouldn't be
left together.

## Finding somebody

The toolbar's search box answers "where is Inês?" on a board of thirty. It
matches the **full name and the alcunha**, ignoring case *and* accents — typing
`ines` finds `Inês`, which on a Portuguese roster is the difference between a
search that works and one only the person who typed the names can use. It is a
plain substring test, not a fuzzy one: a typo finding nobody is a result you can
read and correct, while a typo finding three near-misses reads as if the app has
an opinion. `Ctrl+F` jumps to the box and `Escape` leaves.

**The board fades and the sidebar filters** — two treatments, because the two
lists answer different questions. On the board, matching cards keep their normal
appearance and every other card is painted washed out; nothing is hidden, because
the answer you came for is *which team she is in*, and that needs the teams left
standing. Fading is also the only channel the card had left — the fill is the
camarata ramp, the border is gender, the left edge is all three flag stripes —
and it is the only one that composes with all of them, since a faded card keeps
every mark it had, just quietly. The unassigned list is a flat lookup list with
no such context to preserve, so it drops the non-matches outright and its heading
counts both: `Não Atribuídos (2 de 12)`.

Beside the box, `2 de 12` says how many were found. It earns its place on the
empty result: `0 de 12` is the difference between a search that found nobody and
a board that has gone grey for no reason you can see.

Searching is view state, like the age sort. It never edits a participant, never
moves anybody between teams, and never counts as unsaved work. It is dropped when
you switch camps, since a name from one camp means nothing in the next.

## The camps sidebar

The left sidebar lists every camp, with its participant count and how many team
arrangements it has saved. Click a camp to open it; expand it to see its saved
teams and click one to load it. Renaming, exporting and deleting are deliberately
one level down — **right-click a row**, or click the `⋯` that appears while the
pointer is over it. The same menu on a saved arrangement loads, renames or
deletes it.

**Renaming happens in place** on the row — camps and saved teams alike
(`Renomear`, or F2 on the selected row). A blank name, or one that is already
taken, turns the box red and simply will not commit: Enter does nothing until
the name is legal, and Escape backs out. What counts as taken differs by scope —
a camp name must be unique across the database
(`MainWindow._camp_name_error`), a saved-teams name only within its own camp
(`_arrangement_name_error`) — and the prompts behind `+ Novo campo` and
`Guardar equipas` use those same two checks, so they can never drift apart.

Renaming a camp or a saved arrangement is written immediately, like the rest of
those records.

## Camaratas

**The app never assigns a camarata.** It is typed on the add-participant form or
imported from the CSV's `room` column, and it stays exactly as written. What the
app does is read the structure back out of the roster, in the `Camaratas` panel
above the unassigned list: how many camaratas are in use, and for each one its
gender, how many people are in it and their age range.

**A camarata is single-gender.** Within each gender its camaratas are ordered by
the average age of their members, youngest first — and that order is what the
participant cards are shaded by. Pink still means a girl and blue still means a
boy; what changes is the strength, from palest for the gender's youngest
camarata to fullest for its oldest. Girls' camaratas are listed first, then
boys', each in that same age order.

Shade encodes *order*, not identity: with ten camaratas in one gender, two
neighbours look nearly alike. The panel's swatches are the key that makes the
ramp readable, which is most of why the panel exists. The ramp stops short of
the darkest tones on purpose — past roughly the Tailwind 400 weight a card is
too dark for the near-black text and still too light for white, so *neither*
foreground stays readable. The span given up at the dark end is taken back at
the light end, where contrast only improves. `test_shades` asserts every rank of
every roster size clears 4.5:1 rather than leaving it to the eye.

**A camarata holding both a boy and a girl is a fault in the data.** It is
counted, listed last with a ⚠, and totalled on the panel's heading so it is
visible even with the panel collapsed. Its cards keep their own gender's hue —
still true information — and take a dashed red border. It sits in neither
gender's age order, so it never silently ranks between two sound camaratas. This
is deliberately *not* the `⚠` flag on a participant card: that one is a state the
user set, and dismissable; this one is the app reporting something to fix. The
derivation never writes to the roster.

Someone with no camarata typed is in no camarata at all, rather than filed under
a "Sem camarata" one — that bucket will nearly always hold both genders, so
counting it would mean reporting a mixed-gender fault forever. Their card falls
back to the plain gender colour. The unassigned list still groups them under a
`Sem camarata` heading; that is a different question.

Nothing here is stored. Camarata, gender, size, average age and rank are all a
function of rows the database already holds, and are recomputed on every render.

## Naming teams

Teams are `Equipa 1`…`Equipa N` until you name them. **Double-click a team's
name on its card** (or right-click it → `Renomear`) and type; the same rules
apply as for camps — no blank names, no two teams alike, Escape backs out.

A name belongs to the *slot*, not to whoever is standing in it: generating
again, grouping by age, clearing the board or changing the team count all keep
`Leões` as team one. Names are part of the teams, so they're unsaved work until
`Guardar equipas`, they come back with a loaded arrangement, and opening another
camp starts again from the defaults.

The `Camaratas` panel collapses to its heading with `▾`, for the same reason —
on a short window the unassigned list underneath needs the room. That choice is
remembered between runs, and the ⚠ total stays on the heading while collapsed.

`«` collapses the sidebar to a narrow strip, which is worth doing on a small
screen since the unassigned panel already claims the right-hand side. The
collapsed state is remembered between runs.

The window title shows a `•` while anything is unsaved, and so does the open
camp's row in the sidebar. Switching camps or
closing the window asks before discarding. On first launch the app creates
"Campo 1" with the sample roster already loaded but **not** saved — press
`Guardar` to keep it, or import your own CSV over it.

## Layout

| File | Purpose |
| --- | --- |
| `team_builder/main.py` | entry point, `--database` flag, theme and translations |
| `team_builder/models.py` | `Participant`, `Team`, the pair helpers (conflicts, friends), sample roster |
| `team_builder/database.py` | SQLite schema, migrations, camps / rosters / arrangements |
| `team_builder/generator.py` | balanced (random) and age-grouped team generation, and the conflict-separation pass |
| `team_builder/csv_io.py` | roster import, with per-line error messages |
| `team_builder/transfer.py` | the `.equipas` file: whole camps out, and back in |
| `team_builder/pdf_export.py` | two-column PDF via `QTextDocument` + `QPrinter` |
| `team_builder/grouping.py` | groups the sidebar by room |
| `team_builder/search.py` | what counts as a match when searching for a participant |
| `team_builder/camaratas.py` | reads the camaratas back out of the roster: gender, size, average-age ranking |
| `team_builder/shading.py` | the card colour ramp, and the contrast rule behind its endpoints |
| `team_builder/style.py` | Fusion style, light palette, stylesheet |
| `team_builder/widgets/main_window.py` | owns all state; every action lives here |
| `team_builder/widgets/camp_sidebar.py` | list of camps and their saved teams, with the per-row menu |
| `team_builder/widgets/inline_edit.py` | the in-place rename shared by camp rows and team cards |
| `team_builder/widgets/team_board.py` | grid of team cards, each a drop target |
| `team_builder/widgets/participant_list.py` | participant card painting, drag start, drop handling |
| `team_builder/widgets/unassigned_panel.py` | sidebar of unassigned participants |
| `team_builder/widgets/camarata_panel.py` | the camaratas report, and the legend for the card colours |
| `team_builder/widgets/add_participant_form.py` | inline add-participant form |
| `team_builder/widgets/segmented.py` | segmented control (Qt has no such widget) |
| `team_builder/widgets/prompts.py` | confirmations and name prompts, in Portuguese |
| `team_builder/widgets/conflict_dialog.py` | the checkbox picker behind `Conflitos…` and `Irmãos e amigos…` |
| `team_builder/widgets/drop_frame.py` | panel that accepts drops over its whole surface |
| `team_builder/widgets/flow_layout.py` | wrapping toolbar layout (Qt has no `flex-wrap`) |
| `team_builder/widgets/toast.py` | the fading full-screen overlay the easter egg shows |
| `team_builder/resources.py` | finds files in `team_builder/assets`, in a source tree or a bundle |
| `team_builder/easter_egg.py` | the rare Henrique interruption; see below |

State lives in `MainWindow` and nowhere else. Child widgets report intent via
signals; handlers mutate state and re-render. Re-renders are deferred one tick,
because a handler can fire from inside a child's own drop or mouse event and
refilling a list mid-event would delete the item being handled.

### The easter egg

Every so often an action is answered by **PARA** over a portrait of Henrique and
the verdict *O HENRIQUE NÃO APROVA O QUE ESTÁS A FAZER*, filling the whole
screen. It fades itself out after a couple of seconds and never takes focus or
the mouse, so whatever you were doing carries on underneath it.

How often is `easter_egg.PROBABILITY`, a per-action chance. The type and text
are sized off the screen it lands on, and shrunk if the verdict would otherwise
be wider than the screen is — a full-screen overlay that does not fit the screen
is the one way this could go visibly wrong.

Because there is no controller to hook, `easter_egg.install()` wraps the action
handlers on the `MainWindow` instance — which is why it runs before `_build_ui`,
where those handlers get connected to signals. Set `easter_egg.PROBABILITY = 0.0`
to switch it off; the tests do that in `install_stubs()` so they stay
deterministic, and turn it back up in `test_easter_egg`.

### Database notes

- Schema changes are additive migrations in `database.MIGRATIONS`, tracked with
  `PRAGMA user_version`. Append a script; never edit an existing one.
- Participants are matched across saves by their in-memory uuid, so saving a
  roster updates rows in place and leaves saved arrangements intact.
- Removing a participant from a camp deletes the row, and the cascade drops them
  from every saved arrangement. That is deliberate: someone who left the camp
  should not still appear in its teams.
- Conflicting pairs live in `participant_conflict`, one row per pair rather than
  two: the relation is symmetric, and storing both directions is an invitation
  for the halves to drift apart. `CHECK (a_id < b_id)` is what makes the row
  canonical; the load expands it back to both sides. It is keyed on
  `participant.id` rather than `(camp_id, uid)` so the foreign keys clean the
  pairs up on their own — on a removal, a deleted camp, or a stale row dropped by
  `save_roster`. In memory the pair lives as ids in `Participant.conflicts`, not
  as object references: `Participant` is a dataclass, so two people pointing at
  each other would send the generated `__eq__` and `__repr__` into infinite
  recursion. Only the helpers in `models.py` should touch that set.
- Camarata structure is derived, never persisted, so it cannot drift from
  `participant.room`. Storing it would mean invalidating it on every roster edit,
  every CSV import and every camp switch — a class of bug the app currently
  cannot have. The only new stored value is whether the panel is collapsed, which
  is a UI preference and lives in `app_state` beside `camps_sidebar_collapsed`.

## CSV format

Header row required, columns `name,room,gender,age`. Gender accepts
`male`/`female` as well as `masculino`/`feminino`/`m`/`f`. See
`sample_participants.csv`.

Conflicts are deliberately not part of the format. They reference people by
identity and a CSV has no stable ids, so an import starts everyone with none.
To move a roster *with* its conflicts, friendships and saved teams, export a
`.equipas` file instead — see above.

## Packaging a standalone binary

```bash
.venv/bin/pip install pyinstaller
.venv/bin/pyinstaller --noconfirm --windowed --name "GeradorDeEquipas" \
  --collect-submodules team_builder \
  --add-data "team_builder/assets:team_builder/assets" \
  --icon team_builder/assets/icon.ico \
  run_app.py
```

The entry point is `run_app.py`, not `team_builder/main.py`: running the module
file directly makes it the top-level script, and its relative imports then have
no package to resolve against.

`--add-data` carries `team_builder/assets` into the bundle; `resources.asset_path`
finds it there via `sys._MEIPASS`. On Windows the separator is `;`, not `:`.

`--icon` only sets the icon baked into the executable (Windows `.exe`, macOS
`.app`); the icon the running window shows comes from `assets/icon.png`, which
`main.install_icon` loads at startup on every platform. On Linux the taskbar
reads neither — it needs the desktop entry, so a bundle wants one too, with
`Exec=` pointing at the built binary instead of `run.sh`.

The bundle lands in `dist/GeradorDeEquipas/`. Build on each OS you want to ship
to — PyInstaller does not cross-compile.

## Differences from the web version

Behaviour that changed deliberately, all of it noted here rather than hidden:

- **Work is saved.** The web app lost everything on reload; this one keeps camps
  and named team arrangements in a local database.
- **"Limpar Equipas" no longer resurrects removed participants.** In the web app
  it reset the roster to its initial state, which brought back anyone removed
  from a card. Now it only empties the teams — removals are undone by not saving, or
  by reopening the camp.
- **Changing the team count keeps the roster.** In the web app a `useEffect` on
  `numTeams` reset `allParticipants` to the hard-coded demo list, so changing the
  count silently discarded an imported CSV and any participant added by hand.
- **Teams can be renamed**, on the card itself. The web app had no way to name a
  team; it also named them `Equipa N` on load but `Team N` after generating or
  clearing, which this version does not.
- **PDF export writes a file** through a native save dialog, instead of opening a
  print dialog in a pop-up window.
- **Importing a CSV asks before replacing** a roster that already has people in it.
- **The demo roster starts unflagged.** The web app's demo data had
  `isProblematic: true` on all nine participants.
- **Cards are shaded by camarata, not just coloured by gender.** The web version
  painted one flat pink and one flat blue; here the strength of the colour says
  where the camarata falls in its gender's age order, and a camarata holding both
  genders is surfaced as a fault instead of passing unnoticed. The demo roster's
  camaratas were rearranged to be single-gender so the app doesn't open flagging
  its own sample data.
- **Shuffling is unbiased.** `random.shuffle` replaces
  `sort(() => Math.random() - 0.5)`, which is not a uniform shuffle.
- **The toolbar wraps** onto extra rows on narrow windows instead of clipping
  button labels.
- **Secondary actions live in a menu bar.** The web app put nine buttons in one
  row, each a different colour, so importing a CSV looked as urgent as
  generating teams. Here the toolbar keeps four controls and one filled button,
  and the rest is under `Ficheiro` / `Equipas` / `Participantes` — the same
  argument the camps sidebar made for its per-row menu. The app uses three
  button colours in total: indigo for the one action that matters on a screen,
  red for destroying something, grey for the way out.
- **Grouping by age is a mode of generating, not a separate button**, so naming
  a team arrangement doesn't depend on which of two buttons you pressed.
- **Camps live in a sidebar, not a dropdown.** All of them are visible at once,
  with their saved teams nested underneath, and the destructive actions are in a
  per-row menu rather than permanent toolbar buttons. Renaming is inline on the
  row instead of a modal prompt.
- **The app pins its own light theme** (Fusion + an explicit palette). Otherwise
  a dark desktop theme paints combo-box popups and dialogs dark, leaving them
  unreadable against this light stylesheet.
