"""Typed exceptions for lib.vision."""


class VisionError(Exception):
    """Base class for vision-pipeline errors."""


class VisionExtractionError(VisionError):
    """ai_query returned a row-level error (failOnError=false STRUCT.error non-null)."""


class UnsupportedRuntimeError(VisionError):
    """ai_parse_document or another function not supported on the warehouse runtime."""


class InventoryParseError(VisionError):
    """Workbook ZIP/XML could not be parsed (corrupt file, encrypted, etc.)."""
