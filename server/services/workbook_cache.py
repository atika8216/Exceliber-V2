"""Single openpyxl workbook handle per job with cached value grids and merge maps."""

from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING

from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

if TYPE_CHECKING:
    from openpyxl.workbook import Workbook
    from openpyxl.worksheet.worksheet import Worksheet

logger = logging.getLogger(__name__)


class WorkbookCache:
    """Opens a workbook once (read_only=False, data_only=True) for shared access."""

    def __init__(self, file_path: str) -> None:
        self._file_path = file_path
        self._wb: Workbook | None = None
        self._lock = threading.Lock()
        self._values_cache: dict[tuple[str, int, int, int, int], list[list]] = {}
        self._merged_cache: dict[str, dict[tuple[int, int], str]] = {}

    def open(self) -> None:
        with self._lock:
            if self._wb is not None:
                return
            logger.info("Opening workbook (cached): %s", self._file_path)
            self._wb = load_workbook(self._file_path, read_only=False, data_only=True)

    def close(self) -> None:
        with self._lock:
            if self._wb is None:
                return
            logger.info("Closing workbook cache: %s", self._file_path)
            self._wb.close()
            self._wb = None
            self._values_cache.clear()
            self._merged_cache.clear()

    def __enter__(self) -> WorkbookCache:
        self.open()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> None:
        self.close()

    def get_workbook(self) -> Workbook:
        with self._lock:
            if self._wb is None:
                logger.info("Opening workbook (cached): %s", self._file_path)
                self._wb = load_workbook(self._file_path, read_only=False, data_only=True)
            return self._wb

    def get_sheet(self, name: str) -> Worksheet:
        with self._lock:
            if self._wb is None:
                logger.info("Opening workbook (cached): %s", self._file_path)
                self._wb = load_workbook(self._file_path, read_only=False, data_only=True)
            return self._wb[name]

    def get_sheet_names(self) -> list[str]:
        with self._lock:
            if self._wb is None:
                logger.info("Opening workbook (cached): %s", self._file_path)
                self._wb = load_workbook(self._file_path, read_only=False, data_only=True)
            return list(self._wb.sheetnames)

    def get_values_grid(
        self,
        sheet_name: str,
        start_row: int,
        end_row: int,
        start_col: int,
        end_col: int,
    ) -> list[list]:
        """Return cell values for the inclusive range; results are cached and copied for callers."""
        key = (sheet_name, start_row, end_row, start_col, end_col)
        with self._lock:
            if self._wb is None:
                logger.info("Opening workbook (cached): %s", self._file_path)
                self._wb = load_workbook(self._file_path, read_only=False, data_only=True)
            if key in self._values_cache:
                return [list(row) for row in self._values_cache[key]]
            ws = self._wb[sheet_name]
            rows: list[list] = []
            for row in ws.iter_rows(
                min_row=start_row,
                max_row=end_row,
                min_col=start_col,
                max_col=end_col,
                values_only=True,
            ):
                rows.append(list(row))
            self._values_cache[key] = rows
            return [list(row) for row in rows]

    def get_merged_map(self, sheet_name: str) -> dict[tuple[int, int], str]:
        """Map (row, col) 1-based indices to merge range strings like 'A1:B2'."""
        with self._lock:
            if self._wb is None:
                logger.info("Opening workbook (cached): %s", self._file_path)
                self._wb = load_workbook(self._file_path, read_only=False, data_only=True)
            if sheet_name in self._merged_cache:
                return dict(self._merged_cache[sheet_name])
            ws = self._wb[sheet_name]
            merged: dict[tuple[int, int], str] = {}
            for mr in ws.merged_cells.ranges:
                range_str = (
                    f"{get_column_letter(mr.min_col)}{mr.min_row}:"
                    f"{get_column_letter(mr.max_col)}{mr.max_row}"
                )
                for r in range(mr.min_row, mr.max_row + 1):
                    for c in range(mr.min_col, mr.max_col + 1):
                        merged[(r, c)] = range_str
            self._merged_cache[sheet_name] = merged
            return dict(merged)
