# Icons and Settings Study — Hermes Desktop, omher and KAI

Status: design input for the KAI-native icon and settings batch. No code, copy,
icons, tokens, prompts or assets from either reference project are reused; KAI
keeps its own brand, palette, Arabic-first wording and Apache-2.0 code.

## What was examined

- `NousResearch/hermes-agent` — desktop design documentation and settings /
  appearance / command-palette structure (`apps/desktop/DESIGN.md`,
  `apps/desktop/src/app/settings`, `app/command-palette`).
- Installed Hermes desktop package on this machine, inspected with REA
  (`inspect_desktop_application`): an Electron application identified by
  `resources/app.asar`. The directory evidence id is retained in the session
  log; full JavaScript analysis of the 1.7 GB MSIX bundle exceeded the 60-second
  REA MCP host window and was not counted as evidence. Functional findings below
  rely on the public design document and source layout only.
- `rlaope/oh-my-hermes` — `apps/omher` design document, `src/pages/icons.tsx`,
  `src/settings/*` and theme tokens.

## Observed patterns (facts only)

### Icons

- omher uses a small, monochrome line-icon set for pages and category tiles
  instead of emoji, with one tile component mapping a category to a glyph.
- Hermes desktop uses one visual primitive per concern, glyph sizes around
  16–20 px, labelled icon-only buttons, and tokenised colour roles.
- Both keep status communication redundant: icons and labels accompany colour.

### Settings

- Hermes desktop groups settings into a dedicated navigation rail plus a content
  body; Appearance offers Light / Dark / System previews, text size, language and
  sidebar view density, with immediate preview and persisted preferences.
- Hermes desktop provides a command palette and a keyboard-shortcut surface;
  actions have one home and are reachable from keyboard, palette and visible UI.
- omher offers selectable colour sets for the whole UI, message font sizing,
  independent scroll regions, and a settings search/shortcut registry.
- Both respect reduced motion and WCAG AA contrast in both themes.

## KAI-native implementation

- **Icon system:** Lucide line icons only in navigation, headings and actions;
  a shared `IconTile` for section and category headers; no emoji in controls;
  icon-only buttons always carry accessible names and tooltips.
- **Settings layout:** grouped navigation (general, appearance, agent, security,
  data, shortcuts, about) inside the existing Settings panel, with the current
  fields preserved and the same save/dirty/error behaviour.
- **Appearance:** KAI-owned palettes (cyan default, azure, emerald, amber) built
  from KAI tokens; dark / light / system mode; small / medium / large message
  text; comfortable / compact sidebar; reduced-motion switch. All persisted in
  KAI settings and applied immediately with rollback on failure.
- **Command palette:** Ctrl/Cmd+K, real KAI commands only (new chat, open an
  existing panel, toggle theme, switch language, open settings, show shortcuts),
  arrow/Enter/Escape navigation and ARIA combobox/listbox semantics.
- **Shortcuts:** visible shortcut reference in Settings and a dialog, matching
  the actual handlers (Ctrl/Cmd+N, Ctrl/Cmd+K, Ctrl/Cmd+comma, Ctrl/Cmd+B,
  Escape to stop/close).
