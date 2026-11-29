"""
Manually regenerate a report for a single WikiProject.

Ported from bin/generateReport.php.

Example:
    - python3 src/py_port/generate_report.py --wiki en.wikipedia --project Dinosaurs
    - python3 py_port/generate_report.py --wiki ar.wikipedia --project عمارة
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import re
import sys
from datetime import datetime

from popularpages.report_updater import ReportUpdater

logger = logging.getLogger(__name__)


def valid_year_month(value: str) -> str:
    # Validate YYYY-MM format strictly
    try:
        datetime.strptime(value, "%Y-%m")
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"Invalid month '{value}'. Expected YYYY-MM.") from exc
    return value


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Manually regenerate a popular pages report for a single WikiProject.",
    )
    parser.add_argument(
        "--wiki",
        default="en.wikipedia",
        help="Target wiki, e.g. en.wikipedia.",
    )
    parser.add_argument(
        "--project",
        help="WikiProject 'Name' as given in the on-wiki JSON config.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print output instead of saving edits to the wiki.",
    )
    parser.add_argument(
        "--debug",
        "-v",
        action="store_true",
        help="Enable DEBUG-level logging (default: INFO).",
    )

    parser.add_argument(
        "--month",
        type=valid_year_month,
        required=False,
        metavar="YYYY-MM",
        help="Dump month in YYYY-MM format, e.g., 2026-10.",
    )

    args = parser.parse_args()

    if not re.match(r"^\w+\.\w+$", args.wiki):
        logger.info("Please specify wiki in the format lang.project (such as en.wikipedia)")
        return

    logger.info(
        "Generating report for project '%s' on wiki '%s' (dry_run=%s)",
        args.project,
        args.wiki,
        args.dry_run,
    )
    updater = ReportUpdater(
        args.wiki,
        dry_run=args.dry_run,
        month=args.month,
    )
    project_config = updater.wiki_repository.get_project(args.project)

    if not project_config:
        logger.info(f"No WikiProject found with Name '{args.project}' on {args.wiki}.")
        sys.exit(1)

    asyncio.run(
        updater.update_reports(
            [project_config],
        ),
    )
    logger.info("Finished generating report for project '%s'", args.project)


if __name__ == "__main__":
    main()
