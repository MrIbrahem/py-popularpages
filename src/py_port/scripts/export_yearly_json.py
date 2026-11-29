"""
Export yearly JSON files from monthly SQLite pageviews caches.

Scans all ``data/views/<wiki>/<YYYY-MM>.sqlite3`` files, groups them by
wiki and year, and writes one JSON file per wiki per year containing every
page title's monthly view counts.

Output structure (per wiki per year)::

    {
      "Page_Title": {
        "07": 1234,
        "08": 5678
      },
      ...
    }

The output files are written to ``data/views/<wiki>/<YYYY>.json`` by default,
or to a custom output directory if ``--output-dir`` is given.

Usage examples
--------------
    # Export all wikis/years found under the default views directory:
    python -m src.py_port.scripts.export_yearly_json

    # Export only a specific wiki:
    python -m src.py_port.scripts.export_yearly_json --wiki ar.wikipedia

    # Export only a specific year:
    python -m src.py_port.scripts.export_yearly_json --year 2026

    # Write output to a different directory:
    python -m src.py_port.scripts.export_yearly_json --output-dir /tmp/json_output

    # Dry-run (log what would happen without writing anything):
    python -m src.py_port.scripts.export_yearly_json --dry-run
"""

from __future__ import annotations

import argparse
import json
import logging
import re
from collections import defaultdict
from pathlib import Path

from sqlalchemy import select

from popularpages.config import app_config
from popularpages.pageviews.pageviews_db import PageviewsDb
from popularpages.pageviews.pageviews_models import PageView

logger = logging.getLogger(f"popularpages.{__name__}")

# Regex matching the expected SQLite filename pattern: YYYY-MM.sqlite3
_DB_FILENAME_RE = re.compile(r"^(\d{4})-(\d{2})\.sqlite3$")


def _discover_db_files(
    views_dir: Path,
    wiki_filter: str | None = None,
    year_filter: int | None = None,
) -> dict[str, dict[int, list[Path]]]:
    """
    Walk the views directory and group SQLite files by wiki and year.

    Returns a nested dict: ``{wiki_code: {year: [sorted list of db paths]}}``.

    Only files matching the ``YYYY-MM.sqlite3`` pattern are included. Files
    that don't match are logged as warnings and skipped.

    Args:
        views_dir (Path): Root ``data/views`` directory containing per-wiki
            subdirectories.
        wiki_filter (str | None): If set, only include this wiki code.
        year_filter (int | None): If set, only include databases for this year.
    """
    result: dict[str, dict[int, list[Path]]] = defaultdict(lambda: defaultdict(list))

    if not views_dir.exists():
        logger.warning("Views directory does not exist: %s", views_dir)
        return result

    for wiki_dir in sorted(views_dir.iterdir()):
        if not wiki_dir.is_dir():
            continue

        wiki_code = wiki_dir.name

        if wiki_filter and wiki_code != wiki_filter:
            continue

        for db_file in sorted(wiki_dir.glob("*.sqlite3")):
            match = _DB_FILENAME_RE.match(db_file.name)
            if not match:
                logger.warning("Skipping unexpected filename: %s", db_file)
                continue

            year = int(match.group(1))

            if year_filter is not None and year != year_filter:
                continue

            result[wiki_code][year].append(db_file)

    # Sort the file lists within each (wiki, year) for deterministic ordering
    for wiki_code in result:
        for year in result[wiki_code]:
            result[wiki_code][year].sort()

    return dict(result)


def _read_monthly_views(db_path: Path, limit: int | None = None) -> dict[str, int]:
    """
    Read title -> views pairs from a single monthly SQLite cache.

    Uses the existing :class:`PageviewsDb` / :class:`PageView` model so the
    read path is identical to the rest of the application.

    Args:
        db_path (Path): Path to the ``YYYY-MM.sqlite3`` file.
        limit (int | None): If set, only return the top N titles by views
            (descending order). This significantly reduces memory usage for
            large databases.

    Returns:
        dict[str, int]: ``{title: views}`` for every row in the cache (or
            the top ``limit`` titles if specified).
    """
    db = PageviewsDb(db_path)
    try:
        with db._Session() as session:
            query = select(PageView.title, PageView.views)
            if limit is not None:
                limit = limit * 5
                # SQL-level filtering: ORDER BY views DESC LIMIT N
                # This avoids loading all titles into memory
                query = query.order_by(PageView.views.desc()).limit(limit)
            rows = session.execute(query).all()
            return {title.replace("_", " "): views for title, views in rows}
    finally:
        db.close_db()


def _extract_month_from_path(db_path: Path) -> str:
    """
    Extract the two-digit month string from a database filename.

    Args:
        db_path (Path): Path like ``.../2026-07.sqlite3``.

    Returns:
        str: The two-digit month, e.g. ``"07"``.
    """
    match = _DB_FILENAME_RE.match(db_path.name)
    assert match is not None, f"Expected YYYY-MM.sqlite3 filename, got: {db_path.name}"
    return match.group(2)


def _build_yearly_data(db_paths: list[Path], limit: int | None = None) -> dict[str, dict[str, int]]:
    """
    Combine multiple monthly SQLite caches into a single yearly structure.

    For each database file, reads title -> views pairs and merges them
    into a per-title dict keyed by two-digit month string. Titles that appear
    in multiple months accumulate their monthly counts under separate month
    keys.

    Args:
        db_paths (list[Path]): Sorted list of ``YYYY-MM.sqlite3`` paths for
            a single wiki and year.
        limit (int | None): If set, only keep the top N titles by views from
            each monthly database (SQL-level filtering to reduce memory).
            After merging all months, the final result is re-limited to the
            top N titles by total yearly views.

    Returns:
        dict[str, dict[str, int]]: ``{title: {month: views}}`` for the
            top ``limit`` titles (or all titles if ``limit`` is None).
    """
    yearly: dict[str, dict[str, int]] = defaultdict(dict)

    for db_path in db_paths:
        month = _extract_month_from_path(db_path)
        logger.info("  Reading %s (%s)...", db_path.name, month)

        # Pass limit to SQL query to avoid loading all titles into memory
        title_views = _read_monthly_views(db_path, limit=limit)
        logger.info("    %s titles loaded", f"{len(title_views):,}")

        for title, views in title_views.items():
            yearly[title][month] = views

    # After merging all months, re-limit by total yearly views
    if limit is not None and len(yearly) > limit:
        # Sort titles by their total views across all months (descending)
        titles_by_total = sorted(
            yearly.items(),
            key=lambda item: sum(item[1].values()),
            reverse=True,
        )
        # Keep only the top N titles
        yearly = dict(titles_by_total[:limit])
        logger.info("    Limited to top %s titles (from %s total)", f"{limit:,}", f"{len(titles_by_total):,}")

    return dict(yearly)


def _write_json(data: dict, output_path: Path, dry_run: bool = False) -> None:
    """
    Write the yearly data to a JSON file.

    Args:
        data (dict): The yearly data dict to serialize.
        output_path (Path): Destination file path.
        dry_run (bool): If True, log what would happen without writing.
    """
    if dry_run:
        logger.info(
            "[dry-run] Would write %s titles to %s",
            f"{len(data):,}",
            output_path,
        )
        return

    output_path.parent.mkdir(parents=True, exist_ok=True)

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    logger.info("Wrote %s titles to %s", f"{len(data):,}", output_path)


def export_yearly_json(
    views_dir: Path,
    output_dir: Path | None = None,
    wiki_filter: str | None = None,
    year_filter: int | None = None,
    limit: int | None = 1000,
    dry_run: bool = False,
) -> list[Path]:
    """
    Main entry point: discover monthly SQLite caches, combine by year, and
    write one JSON file per wiki per year.

    Args:
        views_dir (Path): Root ``data/views`` directory.
        output_dir (Path | None): Where to write the JSON files. Defaults to
            the same ``views_dir`` (alongside the SQLite files).
        wiki_filter (str | None): Only process this wiki code.
        year_filter (int | None): Only process this year.
        limit (int | None): Maximum number of titles to include per wiki/year,
            ranked by total views across all months. Defaults to 1000. Set to
            ``None`` to include all titles.
        dry_run (bool): If True, log what would happen without writing.

    Returns:
        list[Path]: List of JSON files written (or that would be written in
            dry-run mode).
    """
    out_dir = output_dir or views_dir

    wiki_year_dbs = _discover_db_files(views_dir, wiki_filter, year_filter)

    if not wiki_year_dbs:
        logger.info("No SQLite databases found to export. in %s", views_dir)
        return []

    written_files: list[Path] = []

    for wiki_code in sorted(wiki_year_dbs):
        years = wiki_year_dbs[wiki_code]
        logger.info(
            "Found %d year(s) for %s: %s",
            len(years),
            wiki_code,
            sorted(years.keys()),
        )

        for year in sorted(years):
            db_paths = years[year]
            logger.info(
                "[%s/%d] Processing %d monthly database(s)...",
                wiki_code,
                year,
                len(db_paths),
            )

            yearly_data = _build_yearly_data(db_paths, limit=limit)

            output_path = out_dir / wiki_code / f"{year}.json"
            _write_json(yearly_data, output_path, dry_run)
            written_files.append(output_path)

    return written_files


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export yearly JSON files from monthly SQLite pageviews caches.",
    )

    parser.add_argument(
        "--views-dir",
        type=Path,
        default=None,
        help=f"Root data/views directory (default: {app_config.data_paths.views_data_dir}).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Directory to write JSON output files (default: same as views-dir).",
    )
    parser.add_argument(
        "--wiki",
        type=str,
        default=None,
        metavar="WIKI_CODE",
        help="Limit export to this wiki code (e.g. ar.wikipedia).",
    )
    parser.add_argument(
        "--year",
        type=int,
        default=None,
        help="Limit export to this year (e.g. 2026).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=1000,
        metavar="N",
        help="Maximum number of titles to include per wiki/year, ranked by total views (default: 1000). Use 0 for no limit.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Log what would happen without writing any files.",
    )
    parser.add_argument(
        "--debug",
        "-v",
        action="store_true",
        help="Enable DEBUG-level logging (default: INFO).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    views_dir = args.views_dir or app_config.data_paths.views_data_dir

    # Convert --limit 0 to None (no limit)
    limit = None if args.limit == 0 else args.limit

    written = export_yearly_json(
        views_dir=views_dir,
        output_dir=args.output_dir,
        wiki_filter=args.wiki,
        year_filter=args.year,
        limit=limit,
        dry_run=args.dry_run,
    )

    if written:
        logger.info("Done. %d JSON file(s) %s.", len(written), "would be written" if args.dry_run else "written")
    else:
        logger.info("No data to export.")

    return 0


if __name__ == "__main__":
    import sys

    sys.exit(main())
