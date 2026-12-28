# docs-generator — 5999 grounded PDFs from AcreetionOS 1.0

`generate_5999.py` produces exactly **5999 PDFs**, one per real
inventory item in the shipped `AcreetionOS-1.0-x86_64.iso` rootfs.
Every fact in every PDF comes from the system's own files (pacman
metadata, desktop entries, unit files, gschema XML, rendered man/info
text, `metadata.json`, file listings). Nothing is model-invented:
where a file holds no fact, the PDF says so.

The PDFs live on the local build server at
`~/acreetionos-docs-5999/pdfs/<category>/` with `manifest.json`
(category, source path, page count, byte size, PDF sha256) beside
them. **The PDFs are not committed to git** — 5999 files do not belong
in history. This repo carries the generator and the manifest.

## Recipe (v2, distinct paths verified in the extracted tree)

| Category | Count |
|---|---|
| packages | 859 |
| apps | 93 |
| services (regular files) | 332 |
| settings_modules (both cinnamon-settings trees) | 62 |
| applets (applet.js) | 34 |
| desklets (desklet.js) | 3 |
| gschemas | 104 |
| doc_dirs | 173 |
| info | 88 |
| icon_themes | 11 |
| sound_themes | 1 |
| fonts | 18 |
| wallpapers (recursive, excl. Thumbs.db) | 84 |
| man1 / man4 / man5 / man7 / man8 | 2185 / 11 / 298 / 382 / 1061 |
| udev_rules | 91 |
| sysusers | 26 |
| sockets | 79 |
| xsessions | 2 |
| cinnamon_themes | 2 |
| **Total** | **5999** |

Man sections 2/3 (C-library API docs) are excluded by principle and
say so in the generator. Symlink aliases (service/menu aliases) are
excluded; counts are distinct real files. The first recipe draft was
built from raw squashfs listing lines, which contain duplicates for
some directories — v2 counts are distinct paths verified against the
extracted tree, and the generator asserts them before rendering.

## Boot verification

Before harvesting, `AcreetionOS-1.0-x86_64.iso` was booted under
QEMU/KVM on the local server: ISOLINUX auto-boot in the serial log
(`boot-evidence-serial.log` beside the PDFs), then a 1280×800
graphical framebuffer (416 colours, monitor screendump). The vision
MCP could not be used to read the screen — its image path currently
returns upstream `503 content safety screening is temporarily
unavailable` — so no visual claims are made beyond the framebuffer
evidence. Harvesting is from files, which is exact regardless.

## Run / validate (on the local server)

```sh
cd ~/acreetionos-docs-5999
venv/bin/python3 generate_5999.py            # extract (once) + render all 5999
venv/bin/python3 generate_5999.py --validate # sha256 + pypdf page/text check, all 5999
```

## Honest limitations

- FPDF core fonts are Latin-1: text is normalized (dashes/quotes
  folded, other characters replaced) so PDFs are valid. `--validate`
  proves every file opens, page counts match the manifest, and
  sha256s match — it does not prove character-perfect glyphs.
- Man/info bodies are the pages' own rendered text (groff / info),
  not summaries. Package PDFs carry the full pacman file list.
- Settings modules shipped in both cinnamon-settings trees are
  documented as two entries with their two source paths; the hash
  suffix in each PDF filename keeps them distinct.
