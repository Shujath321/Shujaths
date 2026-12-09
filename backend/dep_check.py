"""Find missing DLL dependencies of PostGIS on Windows.
Usage:  python dep_check.py "C:\\Program Files\\PostgreSQL\\18"
Needs:  pip install pefile
"""
import os, sys
import pefile

root = sys.argv[1] if len(sys.argv) > 1 else r"C:\Program Files\PostgreSQL\18"
BIN = os.path.join(root, "bin")
START = os.path.join(root, "lib", "postgis-3.dll")
sysroot = os.environ.get("SystemRoot", r"C:\Windows")
SEARCH = [BIN, os.path.join(sysroot, "System32"), sysroot] + [
    p for p in os.environ.get("PATH", "").split(os.pathsep) if p]

def find(name):
    for d in SEARCH:
        p = os.path.join(d, name)
        if os.path.isfile(p):
            return p
    return None

seen, missing, bad = set(), {}, []

def walk(path):
    try:
        pe = pefile.PE(path, fast_load=True)
        pe.parse_data_directories(
            directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
        machine = pe.FILE_HEADER.Machine
        if machine != 0x8664:
            bad.append((path, f"not 64-bit (machine=0x{machine:x})"))
    except Exception as e:
        bad.append((path, f"cannot parse: {e}"))
        return
    for imp in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
        name = imp.dll.decode()
        low = name.lower()
        if low.startswith(("api-ms-win-", "ext-ms-")):
            continue
        p = find(name)
        if p is None:
            missing.setdefault(name, set()).add(os.path.basename(path))
            continue
        if low in seen:
            continue
        seen.add(low)
        if os.path.dirname(p).lower() == BIN.lower():
            walk(p)

if not os.path.isfile(START):
    sys.exit(f"Not found: {START}")
walk(START)
print(f"Checked {len(seen)} dependent DLLs starting from {START}\n")
if missing:
    print("MISSING DLLs (name  <-  needed by):")
    for n, who in sorted(missing.items()):
        print(f"  {n}  <-  {', '.join(sorted(who))}")
else:
    print("No missing DLLs found.")
if bad:
    print("\nPROBLEM FILES:")
    for p, why in bad:
        print(f"  {p}: {why}")