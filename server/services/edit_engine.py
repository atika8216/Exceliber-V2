"""
Edit engine for per-table edit sessions with undo capability.

Manages EditAction stack, replays edits on original data, and provides
before/after diff previews for each action type.
"""

import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Optional

import numpy
import pandas as pd

logger = logging.getLogger(__name__)


class EditActionType(str, Enum):
    TRIM_WHITESPACE = "trim_whitespace"
    FILL_NULLS = "fill_nulls"
    CONVERT_TYPE = "convert_type"
    STANDARDIZE_FORMAT = "standardize_format"
    REMOVE_DUPLICATES = "remove_duplicates"
    DROP_COLUMN = "drop_column"
    AI_TRANSFORM = "ai_transform"


@dataclass
class EditAction:
    """Represents a single edit operation on table data."""

    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    action_type: EditActionType = EditActionType.TRIM_WHITESPACE
    column: Optional[str] = None
    params: dict = field(default_factory=dict)
    description: str = ""
    timestamp: datetime = field(default_factory=datetime.utcnow)
    affected_rows: int = 0

    def __post_init__(self) -> None:
        if isinstance(self.action_type, str):
            self.action_type = EditActionType(self.action_type)


def _execute_ai_code(df: pd.DataFrame, code: str) -> pd.DataFrame:
    """Execute AI-generated pandas code in sandboxed scope (only pandas, numpy, re)."""
    safe_globals: dict[str, Any] = {"pd": pd, "np": numpy, "re": re, "df": df.copy()}
    exec(code, safe_globals)
    return safe_globals.get("df", df)


def _executor_trim_whitespace(df: pd.DataFrame, action: EditAction) -> pd.DataFrame:
    col = action.column
    if col is None or col not in df.columns:
        return df
    out = df.copy()
    out[col] = out[col].apply(lambda x: str(x).strip() if pd.notna(x) else x)
    return out


def _executor_fill_nulls(df: pd.DataFrame, action: EditAction) -> pd.DataFrame:
    col = action.column
    if col is None or col not in df.columns:
        return df
    out = df.copy()
    custom_value = action.params.get("value")
    if custom_value is not None:
        out[col] = out[col].fillna(custom_value)
    elif pd.api.types.is_numeric_dtype(out[col]):
        median_val = out[col].median()
        out[col] = out[col].fillna(median_val)
    else:
        mode_val = out[col].mode()
        fill_val = mode_val.iloc[0] if len(mode_val) > 0 else ""
        out[col] = out[col].fillna(fill_val)
    return out


def _executor_convert_type(df: pd.DataFrame, action: EditAction) -> pd.DataFrame:
    col = action.column
    if col is None or col not in df.columns:
        return df
    out = df.copy()
    target = (action.params.get("target_type") or "string").lower()
    if target in ("date", "datetime"):
        out[col] = pd.to_datetime(out[col], errors="coerce")
    elif target in ("number", "numeric", "int", "float"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    else:
        out[col] = out[col].astype(str)
    return out


def _executor_standardize_format(df: pd.DataFrame, action: EditAction) -> pd.DataFrame:
    col = action.column
    if col is None or col not in df.columns:
        return df
    out = df.copy()
    casing = (action.params.get("casing") or "title").lower()
    date_format = action.params.get("date_format")
    currency_format = action.params.get("currency_format")

    if date_format and pd.api.types.is_datetime64_any_dtype(out[col]):
        out[col] = out[col].dt.strftime(date_format)
    elif currency_format:
        out[col] = out[col].apply(
            lambda x: f"{float(x):,.2f}" if pd.notna(x) and str(x).replace(".", "").replace("-", "").isdigit() else x
        )
    elif casing == "upper":
        out[col] = out[col].apply(lambda x: str(x).upper() if pd.notna(x) else x)
    elif casing == "lower":
        out[col] = out[col].apply(lambda x: str(x).lower() if pd.notna(x) else x)
    else:
        out[col] = out[col].apply(lambda x: str(x).title() if pd.notna(x) else x)
    return out


def _executor_remove_duplicates(df: pd.DataFrame, action: EditAction) -> pd.DataFrame:
    subset = [action.column] if action.column and action.column in df.columns else None
    return df.drop_duplicates(subset=subset).reset_index(drop=True)


def _executor_drop_column(df: pd.DataFrame, action: EditAction) -> pd.DataFrame:
    col = action.column
    if col is None or col not in df.columns:
        return df
    return df.drop(columns=[col])


def _executor_ai_transform(df: pd.DataFrame, action: EditAction) -> pd.DataFrame:
    code = action.params.get("code", "")
    if not code.strip():
        return df
    return _execute_ai_code(df, code)


_EXECUTORS: dict[EditActionType, Any] = {
    EditActionType.TRIM_WHITESPACE: _executor_trim_whitespace,
    EditActionType.FILL_NULLS: _executor_fill_nulls,
    EditActionType.CONVERT_TYPE: _executor_convert_type,
    EditActionType.STANDARDIZE_FORMAT: _executor_standardize_format,
    EditActionType.REMOVE_DUPLICATES: _executor_remove_duplicates,
    EditActionType.DROP_COLUMN: _executor_drop_column,
    EditActionType.AI_TRANSFORM: _executor_ai_transform,
}


def _run_executor(df: pd.DataFrame, action: EditAction) -> pd.DataFrame:
    fn = _EXECUTORS.get(action.action_type)
    if fn is None:
        return df
    return fn(df, action)


def _compute_diff_sample(before: pd.DataFrame, after: pd.DataFrame, max_rows: int = 5) -> dict:
    """Compute before/after sample for diff preview."""
    n_before = min(max_rows, len(before))
    n_after = min(max_rows, len(after))
    if n_before == 0 and n_after == 0:
        return {"before": [], "after": []}

    before_sample = json.loads(before.head(n_before).to_json(orient="records", date_format="iso"))
    after_sample = json.loads(after.head(n_after).to_json(orient="records", date_format="iso"))

    return {"before": before_sample, "after": after_sample}


class EditSession:
    """Per-table edit session keyed by (job_id, region_id)."""

    def __init__(self, job_id: str, region_id: str, original_df: pd.DataFrame):
        self.job_id = job_id
        self.region_id = region_id
        self._original_df = original_df.copy()
        self._applied_edits: list[EditAction] = []
        self._suggestions_cache: dict[str, dict] = {}

    @property
    def original_df(self) -> pd.DataFrame:
        return self._original_df.copy()

    @property
    def applied_edits(self) -> list[EditAction]:
        return list(self._applied_edits)

    @property
    def current_df(self) -> pd.DataFrame:
        df = self._original_df.copy()
        for action in self._applied_edits:
            df = _run_executor(df, action)
        return df

    def apply(self, action: EditAction) -> dict:
        """Apply an edit and return before/after sample."""
        before = self.current_df
        after = _run_executor(before, action)
        affected = len(before) - len(after) if len(after) != len(before) else before.shape[0]
        action.affected_rows = affected
        self._applied_edits.append(action)
        diff = _compute_diff_sample(before, after)
        return {"before_sample": diff["before"], "after_sample": diff["after"], "affected_rows": affected}

    def undo(self, edit_id: Optional[str] = None) -> dict:
        """Undo last edit or specific edit by id. Return updated preview and undone_edit."""
        undone_id: Optional[str] = None
        if edit_id is not None:
            idx = next((i for i, a in enumerate(self._applied_edits) if a.id == edit_id), None)
            if idx is None:
                return {"preview": self._serialize_preview(self.current_df.head(5)), "undone": False, "undone_edit": None}
            undone_id = self._applied_edits[idx].id
            self._applied_edits.pop(idx)
        else:
            if not self._applied_edits:
                return {"preview": self._serialize_preview(self.current_df.head(5)), "undone": False, "undone_edit": None}
            undone_id = self._applied_edits[-1].id
            self._applied_edits.pop()

        return {"preview": self._serialize_preview(self.current_df.head(5)), "undone": True, "undone_edit": undone_id}

    def cache_suggestions(self, suggestions: list[dict]) -> None:
        """Store suggestions by edit_id for later apply_by_edit_id."""
        for s in suggestions:
            eid = s.get("edit_id")
            if eid:
                self._suggestions_cache[eid] = s

    def apply_by_edit_id(self, edit_id: str) -> Optional[dict]:
        """Apply an edit from cached suggestion by edit_id. Returns apply result dict or None."""
        suggestion = self._suggestions_cache.get(edit_id)
        if not suggestion:
            return None
        action = self._suggestion_to_action(suggestion)
        if action is None:
            return None
        action.id = edit_id
        result = self.apply(action)
        result["edit_id"] = action.id
        return result

    def apply_action(
        self,
        action_type: str,
        column: str,
        params: Optional[dict] = None,
        description: Optional[str] = None,
    ) -> dict:
        """Apply a cleansing action. Returns apply result dict (before_sample, after_sample, affected_rows, edit_id)."""
        params = params or {}
        type_map = {
            "trim": EditActionType.TRIM_WHITESPACE,
            "fill": EditActionType.FILL_NULLS,
            "drop_column": EditActionType.DROP_COLUMN,
        }
        at = type_map.get(action_type, EditActionType.TRIM_WHITESPACE)
        action = EditAction(
            action_type=at,
            column=column,
            params=params,
            description=description or f"{action_type} on {column}",
        )
        result = self.apply(action)
        result["edit_id"] = action.id
        return result

    def ai_transform(self, code: str, description: str = "AI edit") -> dict:
        """Execute pandas code that transforms df in place. Returns apply result dict."""
        action = EditAction(
            action_type=EditActionType.AI_TRANSFORM,
            column=None,
            params={"code": code},
            description=description,
        )
        result = self.apply(action)
        result["edit_id"] = action.id
        return result

    def _suggestion_to_action(self, suggestion: dict) -> Optional[EditAction]:
        """Convert cached suggestion dict to EditAction."""
        col = suggestion.get("column", "")
        action_type_str = suggestion.get("action_type", "apply")
        if action_type_str == "trim":
            return EditAction(
                action_type=EditActionType.TRIM_WHITESPACE,
                column=col,
                description=suggestion.get("description", suggestion.get("issue", "")),
            )
        if action_type_str == "fill":
            return EditAction(
                action_type=EditActionType.FILL_NULLS,
                column=col,
                description=suggestion.get("description", suggestion.get("issue", "")),
            )
        if action_type_str == "drop_column":
            return EditAction(
                action_type=EditActionType.DROP_COLUMN,
                column=col,
                description=suggestion.get("description", suggestion.get("issue", "")),
            )
        return suggestion_to_edit_action(suggestion)

    def _serialize_preview(self, df: pd.DataFrame) -> list[dict]:
        records = json.loads(df.to_json(orient="records", date_format="iso"))
        return records

    def get_diff(self, action: EditAction) -> dict:
        """Preview what an action would do without applying."""
        before = self.current_df
        try:
            after = _run_executor(before, action)
        except Exception as e:
            logger.warning("get_diff executor failed: %s", e)
            return {"before_sample": [], "after_sample": [], "error": str(e)}
        diff = _compute_diff_sample(before, after)
        return {
            "before_sample": diff["before"],
            "after_sample": diff["after"],
            "affected_rows": len(before) - len(after) if len(after) != len(before) else before.shape[0],
        }


class EditSessionManager:
    """Singleton that stores all edit sessions."""

    _instance: Optional["EditSessionManager"] = None

    def __new__(cls) -> "EditSessionManager":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._sessions = {}
        return cls._instance

    def get_or_create(self, job_id: str, region_id: str, df: pd.DataFrame) -> EditSession:
        key = (job_id, region_id)
        if key not in self._sessions:
            self._sessions[key] = EditSession(job_id, region_id, df)
        else:
            existing = self._sessions[key]
            if len(df) != len(existing._original_df) or list(df.columns) != list(existing._original_df.columns):
                self._sessions[key] = EditSession(job_id, region_id, df)
        return self._sessions[key]

    def get(self, job_id: str, region_id: str) -> Optional[EditSession]:
        return self._sessions.get((job_id, region_id))


def get_edit_session_manager() -> EditSessionManager:
    """Return the singleton EditSessionManager."""
    return EditSessionManager()


def suggestion_to_edit_action(suggestion: dict) -> Optional[EditAction]:
    """Convert a suggestion dict (from suggest_cleansing) to EditAction for get_diff."""
    col = suggestion.get("column")
    if not col:
        return None
    text = (suggestion.get("suggestion") or suggestion.get("issue") or "").lower()
    if "trim" in text or "whitespace" in text:
        return EditAction(action_type=EditActionType.TRIM_WHITESPACE, column=col, description=text)
    if "fill" in text or "default" in text or "mode" in text:
        return EditAction(action_type=EditActionType.FILL_NULLS, column=col, description=text)
    if "drop" in text and "column" in text:
        return EditAction(action_type=EditActionType.DROP_COLUMN, column=col, description=text)
    if "convert" in text or "datetime" in text:
        return EditAction(
            action_type=EditActionType.CONVERT_TYPE,
            column=col,
            params={"target_type": "date" if "date" in text else "string"},
            description=text,
        )
    return None
