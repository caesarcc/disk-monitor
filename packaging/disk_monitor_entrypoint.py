"""Executable entry point used by the Windows portable build."""

from multiprocessing import freeze_support


if __name__ == "__main__":
    freeze_support()
    from disk_chrome_monitor.cli import main

    raise SystemExit(main())
