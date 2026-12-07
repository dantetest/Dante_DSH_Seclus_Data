"""PPTX ingest for ZY V3: slide text -> Blocks (text-level)."""
from __future__ import annotations

import os
from typing import Any

from zy_v3.contracts import Block, Document, Page


def parse(path: str) -> Document:
    from pptx import Presentation
    source = os.fspath(path)
    prs = Presentation(source)
    pages: list[Page] = []
    for s_idx, slide in enumerate(prs.slides):
        blocks: list[Block] = []
        for sh_idx, shape in enumerate(slide.shapes):
            if getattr(shape, "has_text_frame", False):
                for p_idx, para in enumerate(shape.text_frame.paragraphs):
                    for r_idx, run in enumerate(para.runs):
                        if not run.text:
                            continue
                        blocks.append(Block(
                            id=f"slide{s_idx}:shape{sh_idx}:p{p_idx}:r{r_idx}",
                            text=run.text, page=s_idx, kind="text",
                            meta={"part": "slide", "shape": sh_idx,
                                  "para": p_idx, "run": r_idx}))
            if getattr(shape, "has_table", False):
                table = shape.table
                for row in range(len(table.rows)):
                    for col in range(len(table.columns)):
                        cell = table.cell(row, col)
                        text = cell.text
                        if text:
                            blocks.append(Block(
                                id=f"slide{s_idx}:table{sh_idx}:r{row}:c{col}",
                                text=text, page=s_idx, kind="table_cell",
                                meta={"part": "slide-table"}))
        width = float(prs.slide_width) / 12700.0
        height = float(prs.slide_height) / 12700.0
        pages.append(Page(index=s_idx, width=width, height=height,
                          blocks=blocks, has_text=bool(blocks)))
    meta: dict[str, Any] = {"parser": "python-pptx", "ocr_used": False,
                            "handle": "pptx.presentation.Presentation"}
    return Document(source=source, fmt="pptx", pages=pages, meta=meta,
                    handle=prs)
