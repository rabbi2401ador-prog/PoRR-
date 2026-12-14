"""Build a clean ZIP of PoRR to hand over (no secrets, no data, no environments).

    .venv\\Scripts\\python.exe deploy\\build_handover_package.py
    -> dist\\PoRR_handover_<YYYY-MM-DD>.zip

Excluded on purpose: .env (secrets), db.sqlite3 (personal data, password hashes,
sessions), storage/ (uploaded policy PDFs), virtual environments, logs, caches,
backups, DEV_CREDENTIALS.md, .git and build output. The receiver creates a fresh
database and their own .env by following docs/deployment/PoRR_Deployment_Guide.pdf.
"""
import fnmatch
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXCLUDE_DIRS = {".git", ".venv", "venv", "storage", "logs", ".cache", "backups", "dist", "staticfiles",
                "__pycache__", ".playwright-mcp", ".idea", ".vscode", "node_modules"}
EXCLUDE_DIR_PATTERNS = [".venv*"]
EXCLUDE_FILES = {".env", "db.sqlite3", "DEV_CREDENTIALS.md", "Thumbs.db", ".DS_Store"}
EXCLUDE_FILE_PATTERNS = ["*.sqlite3", "*.sqlite3-journal", "*.pyc", "*.log", "*.bak", ".env.*"]
KEEP_FILES = {".env.example"}


def excluded(path):
    rel = path.relative_to(ROOT)
    for part in rel.parts[:-1] if path.is_file() else rel.parts:
        if part in EXCLUDE_DIRS or any(fnmatch.fnmatch(part, p) for p in EXCLUDE_DIR_PATTERNS):
            return True
    if path.is_file():
        name = path.name
        if name in KEEP_FILES:
            return False
        if name in EXCLUDE_FILES or any(fnmatch.fnmatch(name, p) for p in EXCLUDE_FILE_PATTERNS):
            return True
    return False


def main():
    out_dir = ROOT / "dist"
    out_dir.mkdir(exist_ok=True)
    target = out_dir / f"PoRR_handover_{date.today():%Y-%m-%d}.zip"
    count = 0
    with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in sorted(ROOT.rglob("*")):
            if path.is_file() and not excluded(path):
                archive.write(path, Path("PoRR") / path.relative_to(ROOT))
                count += 1
    print(f"Wrote {target} ({count} files, {target.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
