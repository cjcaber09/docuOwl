"""Remove stored files that no document points to.

    uv run python -m scripts.cleanup_storage --dry-run
    uv run python -m scripts.cleanup_storage
"""

import sys

from app.database import SessionLocal
from app.documents.cleanup import find_orphans
from app.documents.storage import get_file_store


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    dry_run = args == ["--dry-run"]
    if args and not dry_run:
        print("Usage: uv run python -m scripts.cleanup_storage [--dry-run]")
        return 2
    store = get_file_store()
    if store is None:
        print("Storage is off. Set the STORAGE_* settings in backend/.env first.")
        return 1
    with SessionLocal() as session:
        orphans = find_orphans(session, store)
    if not dry_run:
        for key in orphans:
            store.delete(key)
    print(f"{'Would remove' if dry_run else 'Removed'} {len(orphans)} file(s) that no document points to.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
