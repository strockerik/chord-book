#!/usr/bin/env python3
"""Type-checks the import-sheet Edge Function (modules and the one-file paste copy), then runs
import_layout_test.ts (chord placement and Track A). Needs Deno; skips without it."""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
deno = shutil.which("deno")
if not deno:
    print("import_layout_test: skipped (install Deno to run it: https://deno.com).")
    sys.exit(0)
# Supabase type-checks on deploy, so a type error here would block the deploy there.
check = subprocess.run(
    [deno, "check", str(ROOT / "supabase/functions/import-sheet/index.ts"), str(ROOT / "supabase/paste/import-sheet.ts")],
    capture_output=True, text=True,
)
if check.returncode != 0:
    print("[FAIL] import-sheet type-checks\n" + check.stderr[-3000:])
    print("\nimport_layout_test: type check failed.")
    sys.exit(1)
print("[PASS] import-sheet (modules and paste copy) type-checks")
test = Path(__file__).with_name("import_layout_test.ts")
sys.exit(subprocess.run([deno, "run", "--allow-read", "--allow-write", str(test)]).returncode)
