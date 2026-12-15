"""No renamed id may still appear anywhere.

Reads the old->new table in docs/tables/RENAMED-IDS.md and fails if any
old id is still cited anywhere in the product. A citation is an id carrying a
marker -- an introducing word, bold, or a table cell of its own. A bare token
is not: C1 and E8 occur all over C code and pin tables. This is the only thing that
can catch a missed rename: P7 compares two name lists with each other and P9
checks that paths resolve, so an id left behind in prose or in a source comment
is invisible to both.

    python3 tools/check_no_stale_ids.py            # judge, exit 1 on a hit
    python3 tools/check_no_stale_ids.py --list     # print the ids it is looking for

Exit codes: 0 no old id survives, 1 at least one does, 2 the table is missing.

Not part of selfcheck until the renumbering is actually done -- before that it
would report the ids that have not been changed yet, which is not a defect.
"""

import argparse
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _doccheck_common import (cfg, Section, Ok, Fail, Warn, read_text)  # noqa: E402

# The mapping is the single source of what got renamed. Nothing is hardcoded
# here, so adding a rename to the table is all it takes to have it enforced.
TABLES = ("docs/tables/RENAMED-IDS.md",)  # requirement and test case ids

# Where an id-shaped string is legitimately something else. Kept narrow and
# justified one by one, because a broad exclusion silently stops enforcing.
ALLOW = {
    # SHA-256's own working variables are literally called T1, T2, S0, S1.
    "sha256.c", "sha256_ref.py", "sha256.h",
    # The rename table and the id registry quote the old ids on purpose.
    "RENAMED-IDS.md", "ID-MIGRATION.md", "ID-MAP.md",
    # P6 here is the release-notes selfcheck step, not M2's T2-06.
    "RELEASE-NOTES.md",
    # Terminal-block labels collide exactly with the old ids: relays on
    # B01+B02..B11+B12, RS485 on C10/C11, ground on C02/C11/C12, low-side
    # gates on Lower Deck T2-T7, and PE2 -> terminal A2. Every file here was
    # read once; what is excluded is hardware naming, not unread files.
    "HARDWARE-FACTS.md", "FIXTURE-INTERFACE.md", "PORTTOOL-FLOW.md",
    "PROD-CONFIG-ITEMS.md", "PRODUCTION-FRAMEWORK.md",
    # "any C11 compiler" -- the language standard, not requirement C11.
    "HOST-C-TESTS.md",
    # D1 / D2 / D3 are the STM32H7's RAM domains, where the linker script puts each section.
    "BOOTLOADER-PROJECT-LAYOUT.md",
    # G1/G2/G3 here are owner-record generations, not the staging case.
    "M2-ownership.md",
    # This file quotes the ambiguous tokens in its own ALLOW comments.
    "check_no_stale_ids.py",
    # Its range expander is documented with the old K1-K7 ids it was written for.
    "check_status_sync.py",
    # A dated run record. It quotes the board's own log verbatim, and the
    # sketch that was installed prints "[M5] ready" -- a sketch name taken
    # from the old case id, not a document citing one. Quoting the log is
    # the evidence; rewording it would be rewriting what the board said.
    "2026-09-18-boot-iap-full-run.md",
    # Third-party OpenAMP sources; A7 is a register field there.
    "mbox_ipcc.c", "mbox_ipcc_template.c",
}
# Same reason as the terminal-label entries above, for files whose name is too
# common to allow outright: the port tables name RS485 terminals C10 / C11.
ALLOW_PATHS = {
    "libraries/OpenPLC_Ports/README.md", "libraries/OpenPLC_Ports/README.zh-CN.md",
    "libraries/OpenPLC_KNX/README.md", "libraries/OpenPLC_KNX/README.zh-CN.md",
}
ALLOW_DIRS = {".git", "node_modules", "__pycache__", ".venv", "artifacts",
              # build products, regenerated from sources that are scanned
              "Output",
              # Vendor trees: their docs carry tokens like "flash=C8" and
              # "F1|l4", and nothing in them is ours to rename.
              "Middlewares", "CMSIS", "CI",
              # PortTool's browser tests name terminals (RS485 on C10/C11), which
              # collide with the old requirement ids exactly.
              "porttool_panel"}

SCAN_EXT = {".md", ".go", ".c", ".h", ".py", ".ino", ".json", ".sh", ".txt", ".yml", ".ld"}


def old_ids(table_paths):
    """Every old id named in the mapping tables' 老编号 column."""
    ids = set()
    lines = []
    for p in table_paths:
        lines += read_text(p).split("\n")
    for line in lines:
        if not line.startswith("|"):
            continue
        cells = [c.strip().strip("*` ") for c in line.split("|")]
        if len(cells) < 3:
            continue
        cand = cells[2]
        if re.fullmatch(r"[A-Z]{1,3}\d{1,2}[a-z]*(?:-(?:neg|attack))?", cand):
            ids.add(cand)
    return ids


def roots():
    out = []
    # HW_REPO is left out: it is the schematic and terminal-naming authority,
    # so every id-shaped token in it is a Klemmblock label (C10 = RS485 A),
    # never a requirement id.
    for key in ("BOOT_REPO", "CORE_REPO", "DOCS_REPO", "REF_REPO",
                "TOOL_REPO", "PORTTOOL_REPO", "TEST_REPO"):
        p = getattr(cfg, key, "")
        if p and Path(p).is_dir():
            out.append(Path(p))
        elif not _SKIP_SAID.get(key):
            _SKIP_SAID[key] = True
            Warn("  SKIP %s: not cloned beside OpenPLC_Instruction" % key)
    return out


_SKIP_SAID = {}


def patterns(ids):
    """Two patterns: prose is scanned wide, source narrow.

    In a .md a bare id is a reference -- that is how tree annotations and
    headings write them, and those are exactly the ones a marker-only pattern
    missed. In source the same token is usually a variable or a register name,
    so there it still has to carry a marker to count.

    The guards keep T1 from matching inside T1-07, and A1 from matching
    inside the acceptance-checklist id CHK-A1.
    """
    alt = "|".join(sorted(ids, key=len, reverse=True))
    prose = re.compile(r"(?<![-\w\u2013])(%s)(?![-\w\u2013])" % alt)
    # Marker words match in any case ("Case H5", "Requirement A5" slipped
    # through when they were lowercase only). A docstring opening with an id,
    # and a run of two old ids ("K1-K7", "H1/H3"), are citations too.
    source = re.compile(
        r"(?i:需求|用例|测试|requirement|case)\s*\*{0,2}(%s)(?![-\w])"
        r"|\*\*(%s)\*\*"
        r"|\|\s*`?(%s)`?\s*\|"
        r"|^\s*(?:\"\"\"|''')\s*(%s)(?![-\w])"
        r"|(?<![-\w])(%s)[-/](?:%s)(?![-\w])" % (alt, alt, alt, alt, alt, alt))
    return prose, source


def scan(ids):
    """Yield (path, lineno, id, line) for every surviving old id."""
    if not ids:
        return
    prose, source = patterns(ids)
    seen = set()
    for root in roots():
        for dirpath, dirnames, filenames in os.walk(str(root)):
            dirnames[:] = [d for d in dirnames if d not in ALLOW_DIRS]
            for fn in filenames:
                suffix = Path(fn).suffix
                if suffix not in SCAN_EXT or fn in ALLOW:
                    continue
                p = Path(dirpath) / fn
                if any(p.as_posix().endswith(a) for a in ALLOW_PATHS):
                    continue
                if str(p) in seen:
                    continue
                seen.add(str(p))
                try:
                    text = read_text(p)
                except Exception:
                    continue
                pattern = prose if suffix == ".md" else source
                for i, line in enumerate(text.split("\n"), 1):
                    m = pattern.search(line)
                    if m:
                        which = next(g for g in m.groups() if g)
                        yield p, i, which, line.strip()[:110]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--list", action="store_true", help="print the ids and stop")
    args = ap.parse_args()

    Section("no renamed id survives")
    tables = [Path(cfg.DOCS_REPO) / rel for rel in TABLES]
    missing = [p for p in tables if not p.is_file()]
    if missing:
        for p in missing:
            Fail("mapping table not found: %s" % p)
        return 2

    ids = old_ids(tables)
    if not ids:
        Fail("no old ids parsed out of the mapping tables -- has their shape changed?")
        return 2

    if args.list:
        print("  %d id(s): %s" % (len(ids), " ".join(sorted(ids))))
        return 0

    hits = list(scan(ids))
    print("  looking for %d renamed id(s) across %d repo(s)" % (len(ids), len(roots())))
    if not hits:
        Ok("no renamed id is still written anywhere")
        return 0

    by_id = {}
    for p, lineno, which, line in hits:
        by_id.setdefault(which, []).append((p, lineno, line))
    for which in sorted(by_id):
        Fail("  %s still appears %d time(s)" % (which, len(by_id[which])))
        for p, lineno, line in by_id[which][:4]:
            print("        %s:%d  %s" % (p, lineno, line))
        if len(by_id[which]) > 4:
            print("        ... and %d more" % (len(by_id[which]) - 4))
    Warn("a hit that is not a stale id means the name is ambiguous -- "
         "add the file to ALLOW with a reason, do not widen the pattern")
    return 1


if __name__ == "__main__":
    sys.exit(main())
