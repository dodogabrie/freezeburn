"""Command-line interface for freezeburn."""

import argparse
import logging
import sys
from pathlib import Path

from freezeburn import __version__
from freezeburn.core import generate_requirements, write_requirements

logger = logging.getLogger(__name__)


def main() -> int:
    """Main entry point for freezeburn."""
    parser = argparse.ArgumentParser(
        prog="freezeburn",
        description="Freeze what you actually use.",
    )
    parser.add_argument(
        "path",
        nargs="?",
        default=".",
        help="Project directory to scan (default: .)",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="requirements.txt",
        help="Output file (default: requirements.txt)",
    )
    parser.add_argument(
        "-q",
        "--quiet",
        action="store_true",
        help="Suppress warnings",
    )
    parser.add_argument(
        "--exclude-submodules",
        action="store_true",
        help="Skip scanning git submodules",
    )
    parser.add_argument(
        "--include-orphans",
        action="store_true",
        help="Include orphan packages (installed but not in dependency tree)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="Enable debug logging",
    )
    parser.add_argument(
        "-v",
        "--version",
        action="version",
        version=f"freezeburn {__version__}",
    )

    args = parser.parse_args()

    if args.debug:
        log_level = logging.DEBUG
    elif args.quiet:
        log_level = logging.WARNING
    else:
        log_level = logging.INFO
    logging.basicConfig(level=log_level, format="%(message)s")

    project_path = Path(args.path).resolve()

    if not project_path.is_dir():
        logger.error("Error: Not a directory: %s", project_path)
        return 1

    logger.info("Scanning: %s", project_path)
    lines, warnings, orphans = generate_requirements(
        project_path,
        warn_missing=not args.quiet,
        exclude_submodules=args.exclude_submodules,
        include_orphans=args.include_orphans,
    )

    for warning in warnings:
        logger.warning("Warning: %s", warning)

    if not args.quiet and orphans:
        for name, version in sorted(orphans.items()):
            logger.warning(
                "Orphan: '%s==%s' (installed but not in dependency tree)",
                name,
                version,
            )

    write_requirements(lines, Path(args.output))
    logger.info("Found %d package(s) -> %s", len(lines), args.output)

    return 0


if __name__ == "__main__":
    sys.exit(main())
