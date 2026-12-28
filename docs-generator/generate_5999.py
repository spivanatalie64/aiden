#!/usr/bin/env python3
"""generate_5999 — 5999 grounded PDFs from the shipped AcreetionOS 1.0 system.

Runs on the local build server (where the ISO and the extracted rootfs
live). Every PDF is generated from the system's own files — pacman
metadata, desktop entries, unit files, gschema keys, rendered man/info
text, metadata.json, file listings. Nothing is invented: where a fact
is not in a file, the PDF says what is not there instead of filling
the gap.

Where the PDFs live: ~/acreetionos-docs-5999/pdfs/<category>/ on the
server, with manifest.json beside them (relative paths, page counts,
PDF sha256). The PDFs themselves are deliberately NOT committed to
git (200-500 MB does not belong in history); this generator and the
manifest are what the repo carries.

Recipe v2 (all counts verified as DISTINCT paths in the extracted
rootfs tree; the raw squashfs listing contains duplicate lines for
some directories and must not be counted directly):
  packages 859, desktop apps 93, systemd services (regular files
  only; symlink aliases excluded) 332, Cinnamon settings modules
  (cs_*.py in BOTH cinnamon-settings trees) 62, applets (applet.js)
  34, desklets (desklet.js) 3, gschema files 104, doc dirs 173,
  info pages 88, icon themes 11, sound themes 1, fonts 18,
  wallpapers (recursive files under usr/share/backgrounds,
  excluding the stray Thumbs.db cache file) 84,
  man pages sections 1/4/5/7/8 (.gz regular files) 3937
  (2185+11+298+382+1061; sections 2/3 are C-library API docs and
  are excluded by principle, not padding), udev rules 91,
  sysusers entries 26, systemd sockets 79, xsessions 2,
  Cinnamon theme css (Arc, Arc-Dark) 2.
  TOTAL 5999.
The script asserts these counts against the extracted rootfs before
rendering. If the ISO changes, it fails loudly instead of padding.

"""

from __future__ import annotations

import ast
import configparser
import gzip
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HOME = Path.home()
WORK = Path(os.environ.get("ACRE5999_ROOT", HOME / "acreetionos-docs-5999"))
ISO = Path(os.environ.get("ACRE5999_ISO", HOME / "ISO/AcreetionOS-1.0-x86_64.iso"))
SFS_CACHE = Path(os.environ.get("ACRE5999_SFS", "/tmp/acre-count/arch/x86_64/airootfs.sfs"))
ROOTFS = WORK / "rootfs"
PDFS = WORK / "pdfs"
MANIFEST = WORK / "manifest.json"
SOURCE_ISO_NAME = "AcreetionOS-1.0-x86_64.iso"
WORKERS = int(os.environ.get("ACRE5999_WORKERS", "16"))

EXPECTED = {
    "packages": 859,
    "apps": 93,
    "services": 332,
    "settings_modules": 62,
    "applets": 34,
    "desklets": 3,
    "gschemas": 104,
    "doc_dirs": 173,
    "info": 88,
    "icon_themes": 11,
    "sound_themes": 1,
    "fonts": 18,
    "wallpapers": 84,
    "man1": 2185,
    "man4": 11,
    "man5": 298,
    "man7": 382,
    "man8": 1061,
    "udev_rules": 91,
    "sysusers": 26,
    "sockets": 79,
    "xsessions": 2,
    "cinnamon_themes": 2,
}
assert sum(EXPECTED.values()) == 5999, sum(EXPECTED.values())

EXTRACT_PATHS = [
    "var/lib/pacman/local",
    "usr/share/applications",
    "usr/lib/systemd/system",
    "usr/share/cinnamon/applets",
    "usr/share/cinnamon/desklets",
    "usr/share/cinnamon/cinnamon-settings/modules",
    "usr/share/glib-2.0/schemas",
    "usr/share/doc",
    "usr/share/info",
    "usr/share/backgrounds",
    "usr/share/fonts",
    "usr/share/man/man1",
    "usr/share/man/man4",
    "usr/share/man/man5",
    "usr/share/man/man7",
    "usr/share/man/man8",
    "usr/lib/udev/rules.d",
    "usr/lib/sysusers.d",
    "usr/share/cinnamon-settings/modules",
    "usr/share/xsessions",
]


# ---------------------------------------------------------------- text utils

def sanitize(text: str) -> str:
    repl = {
        "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
        "\u2014": "-", "\u2015": "-", "\u2212": "-",
        "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
        "\u201c": '"', "\u201d": '"', "\u201e": '"',
        "\u2026": "...", "\u00a0": " ", "\u200b": "", "\ufeff": "",
        "\u2192": "->", "\u00b7": ".", "\u2022": "-",
    }
    for k, v in repl.items():
        text = text.replace(k, v)
    return text.encode("latin-1", "replace").decode("latin-1")


def safe_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._@+-]+", "_", name).strip("._")
    return cleaned or "item"


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def strip_overstrike(text: str) -> str:
    # groff -Tascii bold is X<BS>X, underline is _<BS>X. Popping the
    # previous char on BS leaves exactly the intended character.
    out: list[str] = []
    for ch in text:
        if ch == "\b":
            if out:
                out.pop()
        else:
            out.append(ch)
    return "".join(out)


# ---------------------------------------------------------------- extraction

def ensure_sfs() -> Path:
    if SFS_CACHE.is_file():
        return SFS_CACHE
    cache = WORK / "cache"
    cache.mkdir(parents=True, exist_ok=True)
    sfs = cache / "airootfs.sfs"
    if not sfs.is_file():
        print(f"[extract] {ISO} -> {sfs}", flush=True)
        subprocess.run(["bsdtar", "-xf", str(ISO), "-C", str(cache),
                        "arch/x86_64/airootfs.sfs"], check=True)
    return cache / "arch/x86_64/airootfs.sfs"


def ensure_rootfs() -> None:
    # Marker lives in WORK, not the extracted tree: squashfs dirs keep
    # their image permissions and may not be writable by this user.
    marker = WORK / ".extracted-ok"
    extras_ok = (
        (ROOTFS / "usr/share/cinnamon-settings/modules").is_dir()
        and (ROOTFS / "usr/share/xsessions").is_dir()
        and (ROOTFS / "usr/share/themes/Arc/cinnamon/cinnamon.css").is_file()
    )
    if marker.is_file() and extras_ok:
        return
    if (ROOTFS / "var/lib/pacman/local").is_dir():
        # Core tree already extracted by an earlier run; top up only
        # the paths added later (v2 recipe) instead of re-extracting all.
        if not extras_ok:
            print("[extract] topping up v2 paths", flush=True)
            subprocess.run(
                ["unsquashfs", "-quiet", "-f", "-d", str(ROOTFS), str(ensure_sfs()),
                 "usr/share/cinnamon-settings/modules", "usr/share/xsessions",
                 "usr/share/themes/Arc/cinnamon/cinnamon.css",
                 "usr/share/themes/Arc-Dark/cinnamon/cinnamon.css"],
                check=True)
        marker.write_text("ok\n")
        return
    sfs = ensure_sfs()
    # Icon/sound theme index files only — whole icon themes are
    # hundreds of MB and the PDFs only need the theme metadata.
    listing = WORK / "listing.txt"
    if not listing.is_file():
        print("[extract] building squashfs listing", flush=True)
        with open(listing, "w") as fh:
            subprocess.run(["unsquashfs", "-ll", str(sfs)], stdout=fh, check=True)
    theme_files = []
    for line in listing.read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.search(r"(usr/share/(?:icons|sounds)/[^/]+/index\.theme"
                      r"|usr/share/themes/[^/]+/cinnamon/cinnamon\.css)$", line)
        if m:
            theme_files.append(m.group(1))
    print(f"[extract] surgical unsquashfs -> {ROOTFS} ({len(EXTRACT_PATHS)} dirs, "
          f"{len(theme_files)} theme files)", flush=True)
    ROOTFS.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        ["unsquashfs", "-quiet", "-d", str(ROOTFS), str(sfs), *EXTRACT_PATHS, *theme_files],
        check=True)
    marker.write_text("ok\n")


# ---------------------------------------------------------------- pdf render

def render_pdf(out_path: Path, category: str, title: str,
               meta: list[tuple[str, str]], body: str, mono: bool = False) -> int:
    from fpdf import FPDF

    class Doc(FPDF):
        def header(self):
            self.set_font("helvetica", "", 8)
            self.set_text_color(110, 110, 110)
            self.cell(0, 6, sanitize(f"AcreetionOS 1.0 inventory — {category}"), align="L")
            self.ln(8)
            self.set_draw_color(160, 160, 160)
            self.line(self.l_margin, self.get_y(), self.w - self.r_margin, self.get_y())
            self.ln(4)
            self.set_text_color(0, 0, 0)

        def footer(self):
            self.set_y(-12)
            self.set_font("helvetica", "", 8)
            self.set_text_color(120, 120, 120)
            self.cell(0, 8, sanitize(f"page {self.page_no()}"), align="C")
            self.set_text_color(0, 0, 0)

    pdf = Doc(orientation="P", unit="mm", format="A4")
    pdf.set_margins(15, 18, 15)
    pdf.set_auto_page_break(True, 15)
    pdf.set_title(sanitize(title))
    pdf.set_author("AcreetionOS 1.0 inventory generator")
    pdf.set_subject(sanitize(f"AcreetionOS 1.0 — {category}: {title}"))
    pdf.set_creator("generate_5999.py (local server)")
    pdf.add_page()
    pdf.set_font("helvetica", "B", 16)
    pdf.multi_cell(0, 8, sanitize(title), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_font("helvetica", "", 9.5)
    for key, val in meta:
        pdf.multi_cell(0, 4.6, sanitize(f"{key}: {val}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)
    pdf.set_draw_color(160, 160, 160)
    y = pdf.get_y()
    pdf.line(pdf.l_margin, y, pdf.w - pdf.r_margin, y)
    pdf.ln(4)
    if mono:
        pdf.set_font("courier", "", 8)
        pdf.multi_cell(0, 3.9, sanitize(body), new_x="LMARGIN", new_y="NEXT")
    else:
        pdf.set_font("helvetica", "", 9.5)
        pdf.multi_cell(0, 4.6, sanitize(body), new_x="LMARGIN", new_y="NEXT")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(out_path))
    return pdf.page_no()


def meta_base(category: str, source_rel: str) -> list[tuple[str, str]]:
    return [
        ("Category", category),
        ("Source in OS", source_rel),
        ("Source ISO", SOURCE_ISO_NAME),
    ]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------- harvesters
# Each returns (name, source_rel, title, meta, body, mono).

def parse_pacman_desc(text: str) -> dict[str, list[str]]:
    fields: dict[str, list[str]] = {}
    current = None
    for line in text.splitlines():
        m = re.match(r"%([A-Z]+)%$", line.strip())
        if m:
            current = m.group(1)
            fields[current] = []
        elif current is not None and line.strip() != "":
            fields[current].append(line)
    return fields


def do_package(pkg_dir: Path):
    fields = parse_pacman_desc(read_text(pkg_dir / "desc"))
    name = (fields.get("NAME") or [pkg_dir.name])[0]
    files = []
    in_files = False
    for ln in read_text(pkg_dir / "files").splitlines():
        if re.match(r"%[A-Z]+%$", ln.strip()):
            if in_files:
                break  # %BACKUP% and friends are not the file list
            in_files = (ln.strip() == "%FILES%")
            continue
        if in_files and ln.strip():
            files.append(ln)
    meta = meta_base("packages", f"var/lib/pacman/local/{pkg_dir.name}/")
    for key in ("VERSION", "BASE", "DESC", "ARCH", "BUILDDATE", "PACKAGER",
                "CSIZE", "ISIZE"):
        if fields.get(key):
            meta.append((key.title().replace("Builddate", "Build date").replace("Csize", "Compressed size").replace("Isize", "Installed size"),
                         ", ".join(fields[key])[:500]))
    for key in ("GROUPS", "LICENSE", "URL", "REPLACES", "CONFLICTS", "PROVIDES"):
        if fields.get(key):
            meta.append((key.title(), ", ".join(fields[key])[:500]))
    body = (f"Files ({len(files)} total):\n" + "\n".join(files)) if files else \
        "No file list recorded in the pacman database for this package."
    for key in ("DEPENDS", "OPTDEPENDS"):
        if fields.get(key):
            body += f"\n\n{key.title()}:\n" + "\n".join(fields[key])
    return name, f"var/lib/pacman/local/{pkg_dir.name}/", name, meta, body, True


def parse_desktop(text: str) -> dict[str, str]:
    entry: dict[str, str] = {}
    in_entry = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            in_entry = (s == "[Desktop Entry]")
            continue
        if in_entry and "=" in s and not s.startswith("#"):
            k, v = s.split("=", 1)
            entry.setdefault(k.strip(), v.strip())
    return entry


def do_app(path: Path, category: str = "apps", source_rel: str | None = None):
    e = parse_desktop(read_text(path))
    name = e.get("Name", path.name)
    rel = source_rel or str(path.relative_to(ROOTFS))
    meta = meta_base(category, rel)
    for key in ("GenericName", "Comment", "Type", "Exec", "Icon", "Categories",
                "MimeType", "Keywords", "Terminal", "StartupWMClass", "Version"):
        if e.get(key):
            meta.append((key, e[key][:500]))
    body = "Full desktop entry:\n" + read_text(path)
    return name, rel, name, meta, body, True


def do_service(path: Path):
    text = read_text(path)
    meta = meta_base("services", f"usr/lib/systemd/system/{path.name}")

    def grab(key):
        m = re.search(rf"^{key}=(.*)$", text, re.M)
        return m.group(1).strip() if m else ""

    for key in ("Description", "Type", "ExecStart", "WantedBy"):
        v = grab(key)
        if v:
            meta.append((key, v[:500]))
    meta.append(("Lines", str(len(text.splitlines()))))
    return path.name, f"usr/lib/systemd/system/{path.name}", path.name, meta, \
        "Full unit file:\n" + text, True


def do_settings_module(path: Path):
    text = read_text(path)
    try:
        tree = ast.parse(text)
        doc = ast.get_docstring(tree) or ""
        classes = [n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    except SyntaxError:
        doc, classes = "", []
    rel = str(path.relative_to(ROOTFS))
    meta = meta_base("settings_modules", rel)
    meta.append(("Classes defined", ", ".join(classes[:20]) if classes else "(none)"))
    meta.append(("Lines", str(len(text.splitlines()))))
    body = doc if doc.strip() else \
        "No module docstring in this settings module. Facts above are from its AST."
    return path.name, rel, path.name, meta, body, False


def do_gschema(path: Path):
    try:
        root = ET.parse(path).getroot()
    except ET.ParseError as e:
        meta = meta_base("gschemas", f"usr/share/glib-2.0/schemas/{path.name}")
        meta.append(("Parse error", str(e)))
        return path.name, f"usr/share/glib-2.0/schemas/{path.name}", path.name, meta, \
            "Schema file did not parse as XML.", True
    schemas = root.findall("schema")
    meta = meta_base("gschemas", f"usr/share/glib-2.0/schemas/{path.name}")
    meta.append(("Schemas", str(len(schemas))))
    total_keys = 0
    chunks = []
    for sch in schemas:
        sid = sch.get("id", "?")
        spath = sch.get("path", "")
        keys = sch.findall("key")
        total_keys += len(keys)
        meta.append((f"schema {sid}", f"path={spath} keys={len(keys)}"))
        lines = [f"Schema: {sid}  path: {spath}  keys: {len(keys)}"]
        for k in keys:
            dflt = k.find("default")
            dtext = (dflt.text or "").strip() if dflt is not None else ""
            summ = k.find("summary")
            stext = (summ.text or "").strip() if summ is not None else ""
            lines.append(
                f"- {k.get('name')} ({k.get('type')})"
                + (f" default: {dtext[:120]}" if dtext else "")
                + (f" — {stext[:160]}" if stext else ""))
        chunks.append("\n".join(lines))
    meta.append(("Total keys", str(total_keys)))
    return path.name, f"usr/share/glib-2.0/schemas/{path.name}", path.name, meta, \
        "\n\n".join(chunks), False


def do_doc_dir(path: Path):
    files = sorted(str(p.relative_to(path)) for p in path.rglob("*") if p.is_file())
    total = sum(p.stat().st_size for p in path.rglob("*") if p.is_file())
    meta = meta_base("doc_dirs", f"usr/share/doc/{path.name}")
    meta.append(("Files", str(len(files))))
    meta.append(("Total bytes", str(total)))
    body = "Files:\n" + ("\n".join(files[:1000]) if files else "(empty directory)")
    if len(files) > 1000:
        body += f"\n... ({len(files) - 1000} more files not listed)"
    readme = None
    for cand in sorted(path.iterdir(), key=lambda p: p.name.lower()):
        if cand.is_file() and re.search(r"readme|changelog|news|txt$|md$", cand.name, re.I):
            readme = cand
            break
    if readme is not None:
        body += f"\n\n--- {readme.name} (first 6000 chars) ---\n" + \
            read_text(readme)[:6000]
    return path.name, f"usr/share/doc/{path.name}", path.name, meta, body, True


def do_applet_like(path: Path, category: str, root_rel: str, script_name: str):
    # One PDF per applet.js/desklet.js file (v2 definition). Metadata
    # sits beside the script or in a versioned subdir; say so plainly
    # when an applet ships none.
    rel_dir = path.parent.relative_to(ROOTFS / root_rel)
    name = str(rel_dir).replace("/", "-")
    source = f"{root_rel}/{rel_dir}/{script_name}"
    meta = meta_base(category, source)
    meta.append(("Script bytes", str(path.stat().st_size)))
    meta.append(("Script lines", str(len(read_text(path).splitlines()))))
    meta_path = path.parent / "metadata.json"
    if not meta_path.is_file():
        nested = sorted(path.parent.rglob("metadata.json"))
        meta_path = nested[0] if nested else meta_path
    if meta_path.is_file():
        meta.append(("Metadata", str(meta_path.relative_to(ROOTFS))))
        body = read_text(meta_path)
    else:
        meta.append(("Metadata", "none shipped for this applet/desklet"))
        body = "(no metadata.json shipped)"
    return name, source, name, meta, body, True


def do_cinnamon_theme(path: Path):
    theme = path.parent.parent.name
    source = f"usr/share/themes/{theme}/cinnamon/cinnamon.css"
    meta = meta_base("cinnamon_themes", source)
    text = read_text(path)
    meta.append(("Theme", theme))
    meta.append(("Lines", str(len(text.splitlines()))))
    return theme, source, theme, meta, text, True


def render_info(path: Path) -> tuple[str, str]:
    import shutil
    info_bin = shutil.which("info")
    if info_bin:
        try:
            proc = subprocess.run([info_bin, "-o", "-", "-f", str(path)],
                                  capture_output=True, text=True, timeout=30)
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout, "rendered with texinfo info binary"
        except Exception:
            pass
    try:
        raw = gzip.open(path, "rt", encoding="utf-8", errors="replace").read()
    except Exception:
        raw = read_text(path)
    nodes = []
    for chunk in raw.split("\x1f"):
        lines = [ln for ln in chunk.splitlines()
                 if not re.match(r"^(File:|Node:|Next:|Prev:|Up:)", ln)]
        text = "\n".join(lines).strip()
        if text:
            nodes.append(text)
    return "\n\n".join(nodes), "raw info text (node headers stripped; no info binary on host)"


def do_info(path: Path):
    body, how = render_info(path)
    meta = meta_base("info", f"usr/share/info/{path.name}")
    meta.append(("Render", how))
    meta.append(("Bytes", str(path.stat().st_size)))
    return path.name, f"usr/share/info/{path.name}", path.name, meta, body, False


def do_theme(path: Path, category: str, root: str):
    cp = configparser.ConfigParser(interpolation=None)
    cp.optionxform = str
    try:
        cp.read(path, encoding="utf-8", errors="replace")
    except Exception:
        pass
    meta = meta_base(category, f"{root}/{path.parent.name}/index.theme")
    for section in cp.sections():
        for k, v in cp.items(section):
            meta.append((f"{section}/{k}", v[:300]))
    name = path.parent.name
    return name, f"{root}/{name}/index.theme", name, meta, \
        "Full index.theme:\n" + read_text(path), True


def image_size(path: Path) -> str:
    try:
        data = path.read_bytes()[:64 * 1024]
        if data[:8] == b"\x89PNG\r\n\x1a\n" and len(data) >= 24:
            w, h = struct.unpack(">II", data[16:24])
            return f"{w}x{h} PNG"
        if data[:2] == b"\xff\xd8":
            i = 2
            while i + 9 < len(data):
                if data[i] != 0xFF:
                    i += 1
                    continue
                marker = data[i + 1]
                if marker in (0xC0, 0xC1, 0xC2):
                    h, w = struct.unpack(">HH", data[i + 5:i + 9])
                    return f"{w}x{h} JPEG"
                seg = struct.unpack(">H", data[i + 2:i + 4])[0]
                i += 2 + seg
    except Exception:
        pass
    return "unknown"


def do_wallpaper(path: Path):
    rel = str(path.relative_to(ROOTFS))
    meta = meta_base("wallpapers", rel)
    meta.append(("Format/size", image_size(path)))
    meta.append(("Bytes", str(path.stat().st_size)))
    return path.name, rel, path.name, meta, \
        "Wallpaper image shipped in usr/share/backgrounds. Facts above are from the file header.", False


def do_font(path: Path):
    meta = meta_base("fonts", f"usr/share/fonts/{path.relative_to(ROOTFS/'usr/share/fonts')}")
    meta.append(("Bytes", str(path.stat().st_size)))
    family = full = ""
    try:
        from fontTools.ttLib import TTFont
        font = TTFont(str(path), fontNumber=0, lazy=True)
        name_table = font["name"]
        for rec in name_table.names:
            txt = None
            try:
                txt = rec.toUnicode()
            except Exception:
                continue
            if rec.nameID == 16 and not family:
                family = txt
            elif rec.nameID == 1 and not family:
                family = txt
            elif rec.nameID == 4 and not full:
                full = txt
        font.close()
    except Exception:
        pass
    if family:
        meta.append(("Family", family))
    if full:
        meta.append(("Full name", full))
    if not family and not full:
        meta.append(("Name table", "not read (not a TTF/OTF sfnt, or no name records)"))
    return path.name, f"usr/share/fonts/{path.relative_to(ROOTFS/'usr/share/fonts')}", \
        path.name, meta, "Font file facts above come from the font name table where readable.", False


def render_man(path: Path, section: str) -> str:
    try:
        raw = gzip.decompress(path.read_bytes())
    except Exception:
        raw = path.read_bytes()
    try:
        proc = subprocess.run(["groff", "-man", "-Tascii", "-ww", "-"],
                              input=raw, capture_output=True, timeout=60)
        text = proc.stdout.decode("utf-8", errors="replace")
        if text.strip():
            return strip_overstrike(text)
    except Exception:
        pass
    # Fallback: roff-stripped text (macros removed; still the page's words).
    lines = [ln for ln in raw.decode("utf-8", errors="replace").splitlines()
             if not ln.startswith(".")]
    return "\n".join(lines)


def do_man(path: Path, section: str):
    cat = f"man{section}"
    body = render_man(path, section)
    meta = meta_base(cat, f"usr/share/man/man{section}/{path.name}")
    meta.append(("Section", section))
    meta.append(("Bytes (compressed)", str(path.stat().st_size)))
    lines = body.splitlines()
    meta.append(("Rendered lines", str(len(lines))))
    return path.name, f"usr/share/man/man{section}/{path.name}", path.name, meta, body, True


def do_textfile(path: Path, category: str, root: str):
    text = read_text(path)
    rel = f"{root}/{path.name}"
    meta = meta_base(category, rel)
    meta.append(("Lines", str(len(text.splitlines()))))
    return path.name, rel, path.name, meta, text, True


# ---------------------------------------------------------------- job building

def build_jobs() -> list[dict]:
    jobs: list[dict] = []

    def add(category, kind, path, extra=""):
        jobs.append({"category": category, "kind": kind, "path": str(path), "extra": extra})

    for p in sorted((ROOTFS / "var/lib/pacman/local").iterdir()):
        if (p / "desc").is_file():
            add("packages", "package", p)
    apps_root = ROOTFS / "usr/share/applications"
    for p in sorted(apps_root.rglob("*.desktop")):
        if p.is_file():
            add("apps", "app", p)
    for p in sorted((ROOTFS / "usr/lib/systemd/system").glob("*.service")):
        if p.is_file() and not p.is_symlink():
            add("services", "service", p)
    for p in sorted((ROOTFS / "usr/lib/systemd/system").glob("*.socket")):
        if p.is_file() and not p.is_symlink():
            add("sockets", "socket", p)
    for tree in ("usr/share/cinnamon/cinnamon-settings/modules",
                 "usr/share/cinnamon-settings/modules"):
        for p in sorted((ROOTFS / tree).glob("cs_*.py")):
            if p.is_file() and not p.is_symlink():
                add("settings_modules", "settings", p)
    for p in sorted((ROOTFS / "usr/share/cinnamon/applets").rglob("applet.js")):
        if p.is_file() and not p.is_symlink():
            add("applets", "applet", p, "applets")
    for p in sorted((ROOTFS / "usr/share/cinnamon/desklets").rglob("desklet.js")):
        if p.is_file() and not p.is_symlink():
            add("desklets", "desklet", p, "desklets")
    for p in sorted((ROOTFS / "usr/share/glib-2.0/schemas").glob("*.gschema.xml")):
        add("gschemas", "gschema", p)
    for p in sorted((ROOTFS / "usr/share/doc").iterdir()):
        if p.is_dir():
            add("doc_dirs", "docdir", p)
    for p in sorted((ROOTFS / "usr/share/info").glob("*.info.gz")):
        if p.is_file() and not p.is_symlink():
            add("info", "info", p)
    for p in sorted((ROOTFS / "usr/share/icons").glob("*/index.theme")):
        add("icon_themes", "theme", p, "usr/share/icons")
    for p in sorted((ROOTFS / "usr/share/sounds").glob("*/index.theme")):
        add("sound_themes", "theme", p, "usr/share/sounds")
    wall_root = ROOTFS / "usr/share/backgrounds"
    for p in sorted(wall_root.rglob("*")):
        # Thumbs.db is a stray Windows thumbnail cache, not a wallpaper.
        if p.is_file() and p.name != "Thumbs.db":
            add("wallpapers", "wallpaper", p)
    font_root = ROOTFS / "usr/share/fonts"
    for p in sorted(font_root.rglob("*")):
        if p.is_file() and p.suffix.lower() in (".ttf", ".otf"):
            add("fonts", "font", p)
    for section in ("1", "4", "5", "7", "8"):
        man_dir = ROOTFS / f"usr/share/man/man{section}"
        for p in sorted(man_dir.glob("*.gz")):
            if p.is_file() and not p.is_symlink():
                add(f"man{section}", "man", p, section)
    for p in sorted((ROOTFS / "usr/lib/udev/rules.d").glob("*.rules")):
        if p.is_file() and not p.is_symlink():
            add("udev_rules", "udev", p)
    for p in sorted((ROOTFS / "usr/lib/sysusers.d").glob("*.conf")):
        if p.is_file() and not p.is_symlink():
            add("sysusers", "sysusers", p)
    for p in sorted((ROOTFS / "usr/share/xsessions").glob("*.desktop")):
        if p.is_file() and not p.is_symlink():
            add("xsessions", "xsession", p)
    for p in sorted((ROOTFS / "usr/share/themes").glob("*/cinnamon/cinnamon.css")):
        if p.is_file():
            add("cinnamon_themes", "cinnamon_theme", p)
    return jobs


def run_job(job: dict) -> dict:
    path = Path(job["path"])
    kind = job["kind"]
    if kind == "package":
        name, source, title, meta, body, mono = do_package(path)
    elif kind == "app":
        name, source, title, meta, body, mono = do_app(path)
    elif kind == "service":
        name, source, title, meta, body, mono = do_service(path)
    elif kind == "settings":
        name, source, title, meta, body, mono = do_settings_module(path)
    elif kind == "applet":
        name, source, title, meta, body, mono = do_applet_like(
            path, "applets", "usr/share/cinnamon/applets", "applet.js")
    elif kind == "desklet":
        name, source, title, meta, body, mono = do_applet_like(
            path, "desklets", "usr/share/cinnamon/desklets", "desklet.js")
    elif kind == "socket":
        name, source, title, meta, body, mono = do_textfile(path, "sockets", "usr/lib/systemd/system")
    elif kind == "xsession":
        name, source, title, meta, body, mono = do_app(
            path, "xsessions", f"usr/share/xsessions/{path.name}")
    elif kind == "cinnamon_theme":
        name, source, title, meta, body, mono = do_cinnamon_theme(path)
    elif kind == "gschema":
        name, source, title, meta, body, mono = do_gschema(path)
    elif kind == "docdir":
        name, source, title, meta, body, mono = do_doc_dir(path)
    elif kind == "info":
        name, source, title, meta, body, mono = do_info(path)
    elif kind == "theme":
        name, source, title, meta, body, mono = do_theme(path, job["category"], job["extra"])
    elif kind == "wallpaper":
        name, source, title, meta, body, mono = do_wallpaper(path)
    elif kind == "font":
        name, source, title, meta, body, mono = do_font(path)
    elif kind == "man":
        name, source, title, meta, body, mono = do_man(path, job["extra"])
    elif kind == "udev":
        name, source, title, meta, body, mono = do_textfile(path, "udev_rules", "usr/lib/udev/rules.d")
    elif kind == "sysusers":
        name, source, title, meta, body, mono = do_textfile(path, "sysusers", "usr/lib/sysusers.d")
    else:
        raise ValueError(f"unknown kind {kind}")

    # Hash suffix from the source path: display names collide in the
    # wild (two apps both named "Files", the same cs_* module shipped
    # in both cinnamon-settings trees). Source paths never collide,
    # and the suffix is deterministic across runs and threads.
    suffix = hashlib.sha256(source.encode()).hexdigest()[:10]
    out = PDFS / job["category"] / f"{safe_name(name)}__{suffix}.pdf"
    if out.is_file() and out.stat().st_size > 0:
        # Resume after an interruption: keep valid work, redo the rest.
        try:
            from pypdf import PdfReader
            existing_pages = len(PdfReader(str(out)).pages)
            if existing_pages > 0:
                return {
                    "category": job["category"],
                    "name": name,
                    "source": source,
                    "pdf": str(out.relative_to(WORK)),
                    "pages": existing_pages,
                    "bytes": out.stat().st_size,
                    "sha256": sha256_file(out),
                }
        except Exception:
            pass  # truncated/corrupt partial write: re-render below
    pages = render_pdf(out, job["category"], title, meta, body, mono)
    return {
        "category": job["category"],
        "name": name,
        "source": source,
        "pdf": str(out.relative_to(WORK)),
        "pages": pages,
        "bytes": out.stat().st_size,
        "sha256": sha256_file(out),
    }


# ---------------------------------------------------------------- validate

def validate() -> int:
    from pypdf import PdfReader

    manifest = json.loads(MANIFEST.read_text())
    entries = manifest["entries"]
    print(f"manifest entries: {len(entries)} (expected 5999)")
    failures: list[str] = []
    for i, e in enumerate(entries):
        p = WORK / e["pdf"]
        if not p.is_file():
            failures.append(f"missing: {e['pdf']}")
            continue
        if sha256_file(p) != e["sha256"]:
            failures.append(f"sha mismatch: {e['pdf']}")
            continue
        try:
            reader = PdfReader(str(p))
            if len(reader.pages) != e["pages"]:
                failures.append(f"page count {e['pdf']}: manifest {e['pages']} actual {len(reader.pages)}")
                continue
            text = reader.pages[0].extract_text() or ""
            if len(text.strip()) < 30:
                failures.append(f"empty first page: {e['pdf']}")
        except Exception as ex:
            failures.append(f"unreadable {e['pdf']}: {ex}")
        if (i + 1) % 1000 == 0:
            print(f"  checked {i + 1}... failures so far: {len(failures)}", flush=True)
    print(f"VALIDATION: {len(entries) - len(failures)}/{len(entries)} ok, "
          f"{len(failures)} failures")
    for f in failures[:20]:
        print("  FAIL:", f)
    return 1 if failures or len(entries) != 5999 else 0


# ---------------------------------------------------------------- main

def main() -> int:
    if "--validate" in sys.argv:
        return validate()

    ensure_rootfs()
    jobs = build_jobs()
    from collections import Counter
    counts = Counter(j["category"] for j in jobs)
    print("harvested counts:", dict(sorted(counts.items())), flush=True)
    mismatches = {k: (counts.get(k, 0), v) for k, v in EXPECTED.items()
                  if counts.get(k, 0) != v}
    if mismatches or len(jobs) != 5999:
        print(f"COUNT MISMATCH (aborting, nothing rendered): {mismatches} "
              f"total={len(jobs)}", file=sys.stderr)
        return 1
    print("counts match recipe exactly; rendering...", flush=True)

    entries: list[dict] = []
    errors: list[str] = []
    def done(entry):
        entries.append(entry)
        if len(entries) % 500 == 0:
            print(f"  rendered {len(entries)}/5999", flush=True)

    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        futures = {pool.submit(run_job, j): j for j in jobs}
        for fut in futures:
            j = futures[fut]
            try:
                done(fut.result())
            except Exception as e:
                errors.append(f"{j['category']}/{j['path']}: {type(e).__name__}: {e}")
                print("ERROR:", errors[-1], flush=True)

    if errors:
        print(f"FAILED with {len(errors)} errors (no manifest written)", file=sys.stderr)
        return 1

    pdf_paths = [e["pdf"] for e in entries]
    if len(set(pdf_paths)) != len(pdf_paths):
        print(f"OUTPUT COLLISION: {len(pdf_paths)} entries but "
              f"{len(set(pdf_paths))} distinct pdf paths (no manifest written)",
              file=sys.stderr)
        return 1
    entries.sort(key=lambda e: (e["category"], e["name"]))
    manifest = {
        "source_iso": SOURCE_ISO_NAME,
        "total": len(entries),
        "counts": dict(sorted(counts.items())),
        "entries": entries,
    }
    MANIFEST.write_text(json.dumps(manifest, indent=1))
    print(f"MANIFEST: {MANIFEST} ({len(entries)} entries)", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
