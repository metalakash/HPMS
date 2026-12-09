"""Take a snapshot of a government data source and suggest links to projects.

    python -m backend.scripts.sync_gov_source                         fetch DoED's licence table now
    python -m backend.scripts.sync_gov_source --file saved-page.html  load a page saved earlier instead

A page that does not agree with its own totals is kept as a failed snapshot with the reason, and changes
nothing else. Links are only suggested: a person confirms them in Data sources.
"""

import argparse
import asyncio
from pathlib import Path
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.services import gov_sources


async def main(key: str, file: Optional[Path] = None, actor: str = "sync-script") -> int:
    from backend.app.database import engine

    content = file.read_text(encoding="utf-8") if file else None
    async with AsyncSession(engine, expire_on_commit=False) as session:
        snapshot = await gov_sources.take_snapshot(session, key, actor=actor, content=content)
        await session.commit()
        print(f"{gov_sources.source(key).label}: {snapshot.status}")
        if snapshot.error:
            print(f"  {snapshot.error}")
        if snapshot.status == "ok":
            print(f"  {snapshot.row_count} records, {snapshot.parsed_capacity_mw} MW, "
                  f"as published {snapshot.source_updated_text or 'undated'}")
            changes = snapshot.changes or {}
            print("  first copy kept" if changes.get("first_copy") else
                  "  " + ", ".join(f"{len(changes.get(k, []))} {k}" for k in ("added", "removed", "changed")))
    await engine.dispose()
    return 0 if snapshot.status in ("ok", "unchanged") else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--source", default="doed_hydro_licence", choices=sorted(gov_sources.SOURCES))
    parser.add_argument("--file", type=Path, help="a saved copy of the page, instead of fetching it")
    args = parser.parse_args()
    raise SystemExit(asyncio.run(main(args.source, args.file)))
