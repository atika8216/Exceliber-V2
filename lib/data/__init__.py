"""Data engineering utilities: column cleaning, type inference, schema matching, quality, Parquet."""

from lib.data.chunk_utils import Chunk, chunk_by_cols, chunk_by_region, chunk_by_rows, chunk_sheet
from lib.data.column_utils import deduplicate_headers, sanitize_col_name, sanitize_column_names
from lib.data.data_quality import analyze_data_quality, detect_mixed_types, get_column_statistics
from lib.data.parquet_utils import export_dataframe_to_parquet, get_parquet_metadata
from lib.data.schema_matcher import (
    build_mapping_candidates,
    compute_name_similarity,
    compute_type_compatibility,
    levenshtein,
    normalize_name,
    normalize_type,
)
from lib.data.type_inference import apply_schema_overrides, infer_and_coerce_types

__all__ = [
    "Chunk",
    "analyze_data_quality",
    "apply_schema_overrides",
    "build_mapping_candidates",
    "chunk_by_cols",
    "chunk_by_region",
    "chunk_by_rows",
    "chunk_sheet",
    "compute_name_similarity",
    "compute_type_compatibility",
    "deduplicate_headers",
    "detect_mixed_types",
    "export_dataframe_to_parquet",
    "get_column_statistics",
    "get_parquet_metadata",
    "infer_and_coerce_types",
    "levenshtein",
    "normalize_name",
    "normalize_type",
    "sanitize_col_name",
    "sanitize_column_names",
]
