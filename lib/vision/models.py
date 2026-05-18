"""Pydantic v2 models for lib.vision.

Distinct from server.models so the library has no FastAPI dependency.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field


class ImageRef(BaseModel):
    """An image embedded in an Excel sheet."""

    anchor: str = Field(description="Top-left cell anchor in A1 notation, e.g. 'C5'")
    width_px: int = 0
    height_px: int = 0
    content_type: str = "image/png"
    bytes_b64: Optional[str] = Field(
        default=None,
        description="Base64-encoded raw image bytes. Populated only when caller requests inlined data.",
    )


class FormControlRef(BaseModel):
    """A form control (checkbox / option button / dropdown) embedded in a sheet."""

    type: Literal["checkbox", "option_button", "dropdown"]
    anchor: str = Field(description="A1 anchor of the control's top-left cell")
    label: Optional[str] = None
    value: Optional[str] = Field(
        default=None,
        description="'checked' / 'unchecked' for checkboxes; selected option for dropdowns",
    )


class CommentRef(BaseModel):
    """A cell comment (legacy or threaded)."""

    anchor: str
    author: Optional[str] = None
    text: str


class HyperlinkRef(BaseModel):
    anchor: str
    target: str
    display: Optional[str] = None


class SheetInventory(BaseModel):
    """All extracted objects from a single sheet."""

    sheet_name: str
    images: list[ImageRef] = Field(default_factory=list)
    controls: list[FormControlRef] = Field(default_factory=list)
    data_validations: list[FormControlRef] = Field(default_factory=list)
    comments: list[CommentRef] = Field(default_factory=list)
    named_ranges: list[str] = Field(default_factory=list)
    hyperlinks: list[HyperlinkRef] = Field(default_factory=list)
    merged_cells: list[str] = Field(default_factory=list)
    cell_text: dict[str, str] = Field(
        default_factory=dict,
        description="Non-empty cell values keyed by A1 coordinate",
    )

    def is_empty(self) -> bool:
        return (
            not self.images
            and not self.controls
            and not self.data_validations
            and not self.comments
            and not self.hyperlinks
            and not self.cell_text
        )


class WorkbookInventory(BaseModel):
    """A complete inventory across every sheet in a workbook."""

    source_file: str
    sheets: list[SheetInventory] = Field(default_factory=list)

    def get_sheet(self, sheet_name: str) -> Optional[SheetInventory]:
        for s in self.sheets:
            if s.sheet_name == sheet_name:
                return s
        return None
