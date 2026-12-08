"""Form-aware field detection for English government/immigration forms.

Why: generic text PII rules miss "Family Name" / "Given Name" / "Date of Birth"
fields because forms do not use ``Name:`` labels and values live in adjacent
cells. This module extracts label -> value pairs from Block text + layout and
turns them into UDM Entities (origin="rule", rule_id="form.*").
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..contracts import Block, Document, Entity, Span

# (pattern, etype, rule_id) — order matters only for first-match on a label.
LABELS: tuple[tuple[str, str, str], ...] = (
    (r"family\s+name|surname|last\s+name", "PERSON", "form.person.family_name"),
    (r"given\s+name|first\s+name", "PERSON", "form.person.given_name"),
    (r"middle\s+name", "PERSON", "form.person.middle_name"),
    (r"date\s+of\s+birth|birth\s+date|\bdob\b", "DATE", "form.date.dob"),
    (r"a-?number|alien\s+registration\s+number", "ID_NUMBER", "form.id.a_number"),
    (r"receipt\s+number|uscis\s+receipt\s+number|case\s+number", "ID_NUMBER", "form.id.receipt"),
    (r"street\s+number|street\s+address|street\s+name", "ADDRESS", "form.address.street"),
    (r"city\s+or\s+town|\bcity\b", "ADDRESS", "form.address.city"),
    (r"state\s+or\s+province|\bstate\b", "ADDRESS", "form.address.state"),
    (r"zip\s+code|postal\s+code|\bzip\b", "ADDRESS", "form.address.zip"),
    (r"country", "ADDRESS", "form.address.country"),
    (r"daytime\s+telephone|telephone\s+number|phone\s+number|fax\s+number|mobile\s+number",
     "PHONE", "form.phone"),
    (r"e-?mail\s+address|e-?mail", "EMAIL", "form.email"),
    (r"social\s+security\s+number", "US_SSN", "form.id.ssn"),
    (r"employer\s+identification\s+number|\bein\b", "US_EIN", "form.id.ein"),
    (r"passport\s+number", "PASSPORT", "form.id.passport"),
    (r"(?:attorney.?s\s+)?state\s+license(?:\s+no\.?)?", "LICENSE", "form.id.license"),
    (r"name\s+of\s+company|company\s+or\s+organization|employer", "ORG", "form.org"),
    (r"applicant|beneficiary|petitioner|attorney|representative|signatory",
     "PERSON", "form.person.role"),
)
_LABEL_RES = tuple((re.compile(p, re.I), et, rid) for p, et, rid in LABELS)
_MARKERS = re.compile(
    r"\b(Form\s+[A-Z]-?\d+|OMB\s+No\.?|USCIS|Department\s+of\s+Homeland\s+Security|"
    r"U\.S\.\s+Citizenship\s+and\s+Immigration\s+Services)\b", re.I)
_STRIP = " \t\r\n:：.-_—–"
_NUMBER_PREFIX = re.compile(
    r"^\s*(?:(?:\d+(?:\.[a-z])?\.?)|(?:[A-Za-z]\.)|(?:Part|Section)\s+\d+[^\s]*)\s*$",
    re.I)
_ROLE_WORDS = ("applicant", "beneficiary", "petitioner", "attorney",
               "representative", "signatory")


@dataclass
class FormField:
    label: str
    etype: str
    value: str
    page: int
    block_id: str
    start: int
    end: int
    rect: tuple[float, float, float, float] | None
    rule_id: str

    def to_meta(self) -> dict:
        return {"label": self.label, "etype": self.etype, "value": self.value,
                "page": self.page, "block_id": self.block_id,
                "start": self.start, "end": self.end,
                "rect": list(self.rect) if self.rect else None,
                "rule_id": self.rule_id}


def _label_hits(text: str) -> list[tuple[int, int, str, str, str]]:
    hits: list[tuple[int, int, str, str, str]] = []
    for regex, etype, rule_id in _LABEL_RES:
        for match in regex.finditer(text):
            hits.append((match.start(), match.end(), match.group(0), etype, rule_id))
    return sorted(hits)


def _value_ok_for_type(value: str, etype: str) -> bool:
    v = value.strip()
    low = v.casefold()
    if low in {"none", "n/a", "na", "null"}:
        return False
    if re.search(r"\b(?:OMB|USCIS|DHS|Form\s+[A-Z]-?\d+|Department)\b", v, re.I):
        return False
    if etype == "PERSON":
        words = [w.strip(" ,.") for w in v.split() if w.strip(" ,.")]
        if not (1 <= len(words) <= 5):
            return False
        if any(any(ch.isdigit() for ch in w) for w in words):
            return False
        if any(w.islower() for w in words):
            return False
        if any(w.casefold() in {"form", "petition", "notice", "department", "security"}
               for w in words):
            return False
        return True
    if etype == "DATE":
        return bool(re.fullmatch(r"\d{1,2}/\d{1,2}/\d{2,4}", v))
    if etype == "PHONE":
        digits = sum(ch.isdigit() for ch in v)
        return 7 <= digits <= 15
    if etype == "EMAIL":
        return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", v))
    if etype == "US_SSN":
        return bool(re.fullmatch(r"\d{3}-\d{2}-\d{4}", v))
    if etype in {"ID_NUMBER", "PASSPORT", "LICENSE", "US_EIN"}:
        return bool(re.search(r"\d", v)) and any(ch.isalnum() for ch in v)
    if etype == "ADDRESS":
        return not low.startswith(("form ", "notice ", "department "))
    if etype == "ORG":
        return len(v.split()) <= 6 and not low.startswith(("form ", "notice "))
    return True


_FORM_WORDS = {
    "name", "given name", "middle name", "family name", "last name",
    "street number", "street address", "street name", "apt", "apt.",
    "city", "city or town", "state", "state or province", "zip code",
    "postal code", "country", "telephone number", "daytime telephone",
    "fax number", "e-mail address", "email address", "and name",
}


def _looks_like_value(text: str) -> bool:
    t = text.strip(_STRIP)
    if not (2 <= len(t) <= 50):
        return False
    if re.fullmatch(r"[_\-–—.]+", t):
        return False
    words = t.split()
    if len(words) > 8:
        return False
    if t.lower() in _FORM_WORDS:
        return False
    # another label is not a value
    if any(regex.search(t) for regex, _, _ in _LABEL_RES):
        return False
    # body instructions: lowercase sentence with a period
    if len(words) >= 5 and t.rstrip().endswith("."):
        return False
    return not _is_placeholder(t)


def _is_placeholder(text: str) -> bool:
    low = text.strip().lower().strip("() ")
    if low in {"if any", "optional", "required", "last name", "first name",
               "middle name", "n/a", "na"}:
        return True
    if re.search(r"mm\s*[/-]\s*dd|yyyy|hh\s*[:/]\s*mm", low):
        return True
    return low.startswith("(") and low.endswith(")")


def _label_ok(block_text: str, start: int, end: int, label: str) -> bool:
    prefix = block_text[:start].strip()
    suffix = block_text[end:].strip(_STRIP)
    if prefix and not _NUMBER_PREFIX.match(prefix):
        return False
    if suffix and not (_looks_like_value(suffix) or _is_placeholder(suffix)):
        return False
    low = label.lower()
    if any(role in low for role in _ROLE_WORDS):
        # Applicant as a body word is not a form label; only exact/numbered
        # role cells (e.g. "Applicant", "4.a. Petitioner") qualify.
        if prefix and len(prefix.split()) > 2:
            return False
        if suffix and not suffix[:1] in (":", "-"):
            return False
    return True


def _rect_key(rect) -> tuple[float, float, float, float] | None:
    try:
        x0, y0, x1, y1 = (float(v) for v in rect)
        return (x0, y0, x1, y1)
    except (TypeError, ValueError):
        return None


def _near_value(label: Block, blocks: list[Block], index: int) -> Block | None:
    """Spatial nearest value block (global page search; OCR order is unreliable)."""
    label_rect = _rect_key(label.rect)
    if label_rect is None:
        # No geometry: fall back to next value-like block.
        for candidate in blocks[index + 1:index + 4]:
            if candidate.page == label.page and _looks_like_value(candidate.text):
                return candidate
        return None
    best = None
    best_score = 1e9
    for j, candidate in enumerate(blocks):
        if j == index or candidate.page != label.page:
            continue
        if not _looks_like_value(candidate.text):
            continue
        cand = _rect_key(candidate.rect)
        if cand is None:
            continue
        lx0, ly0, lx1, ly1 = label_rect
        cx0, cy0, cx1, cy1 = cand
        same_row = min(ly1, cy1) - max(ly0, cy0) > 0
        # Empty form cells: do not jump into a row that belongs to another
        # label (e.g. Middle Name blank -> Street Number value below).
        foreign_label_row = False
        if not same_row:
            for other in blocks:
                if other is candidate or other is label:
                    continue
                orect = _rect_key(other.rect)
                if orect is None:
                    continue
                if not (min(cy1, orect[3]) - max(cy0, orect[1]) > 0):
                    continue
                if any(_label_ok(other.text, os, oe, ol)
                       for os, oe, ol, _oet, _orid in _label_hits(other.text)):
                    foreign_label_row = True
                    break
        if foreign_label_row:
            continue
        right_gap = cx0 - lx1
        below_gap = ly0 - cy1  # >0 => candidate below
        center_dx = abs((cx0 + cx1) / 2 - (lx0 + lx1) / 2)
        if same_row and -10 <= right_gap <= 400:
            score = max(0.0, right_gap) + center_dx * 0.1
        elif 0 <= below_gap <= 60 and cx1 >= lx0 - 30 and cx0 <= lx1 + 30:
            score = 100 + below_gap + center_dx * 0.2
        elif -25 <= below_gap < 0 and cx1 >= lx0 - 30 and cx0 <= lx1 + 30:
            score = 200 + abs(below_gap) + center_dx * 0.2
        else:
            continue
        if score < best_score:
            best_score, best = score, candidate
    return best

def _build_rows(blocks: list[Block]) -> list[dict]:
    rows: list[dict] = []
    for block in blocks:
        if block.rect is None:
            continue
        yc = (float(block.rect[1]) + float(block.rect[3])) / 2
        height = float(block.rect[3]) - float(block.rect[1])
        tolerance = max(6.0, height * 0.6)
        placed = False
        for row in rows:
            if abs(row["yc"] - yc) <= max(tolerance, row["tol"]):
                row["blocks"].append(block)
                row["yc"] = (row["yc"] * (len(row["blocks"]) - 1) + yc) / len(row["blocks"])
                row["tol"] = max(row["tol"], tolerance)
                placed = True
                break
        if not placed:
            rows.append({"yc": yc, "tol": tolerance, "blocks": [block]})
    rows.sort(key=lambda r: -r["yc"])
    return rows


def _is_label_block(block: Block) -> bool:
    return any(_label_ok(block.text, s, e, label)
               for s, e, label, _et, _rid in _label_hits(block.text))


def _near_value_grid(label: Block, blocks: list[Block]) -> Block | None:
    """Cell-grid match: same-row right cell, else next value row in same column."""
    rows = _build_rows(blocks)
    label_row = None
    label_idx = None
    for idx, row in enumerate(rows):
        if any(b is label for b in row["blocks"]):
            label_row = row
            label_idx = idx
            break
    if label_row is None or label_idx is None:
        return _near_value(label, blocks, 0)
    label_rect = _rect_key(label.rect)
    if label_rect is None:
        return _near_value(label, blocks, 0)
    lx0, ly0, lx1, ly1 = label_rect

    def _candidate(block: Block) -> bool:
        return (block is not label and _looks_like_value(block.text)
                and not _is_label_block(block) and block.rect is not None)

    # 1) same row, right-hand cell
    same: list[tuple[float, Block]] = []
    for block in label_row["blocks"]:
        if not _candidate(block):
            continue
        rect = _rect_key(block.rect)
        if rect is None:
            continue
        cx0, cy0, cx1, cy1 = rect
        if min(ly1, cy1) - max(ly0, cy0) <= 0:
            continue
        gap = cx0 - lx1
        if -5 <= gap <= 120:
            same.append((abs(gap) + abs((cy0 + cy1) / 2 - (ly0 + ly1) / 2) * 0.2, block))
    if same:
        same.sort(key=lambda item: item[0])
        return same[0][1]

    # 2) next row below, same column
    if label_idx + 1 >= len(rows):
        return None
    next_row = rows[label_idx + 1]
    if any(_is_label_block(block) for block in next_row["blocks"]):
        # Next row belongs to another group of fields; current cell is empty.
        return None
    # Column clustering: boundaries are midpoints between label centers in
    # this row. A value in the next row must fall into this label's column.
    row_labels = sorted(
        [b for b in label_row["blocks"] if _is_label_block(b) and b.rect is not None],
        key=lambda b: float(b.rect[0]))
    centers = [((float(b.rect[0]) + float(b.rect[2])) / 2, b) for b in row_labels]
    current_center = (lx0 + lx1) / 2
    left_bound = 0.0
    right_bound = float("inf")
    for idx_col, (center, col_block) in enumerate(centers):
        if col_block is label:
            if idx_col > 0:
                left_bound = (centers[idx_col - 1][0] + center) / 2
            if idx_col + 1 < len(centers):
                right_bound = (center + centers[idx_col + 1][0]) / 2
            break
    below: list[tuple[float, Block]] = []
    for block in next_row["blocks"]:
        if not _candidate(block):
            continue
        rect = _rect_key(block.rect)
        if rect is None:
            continue
        cx0, cy0, cx1, cy1 = rect
        center = (cx0 + cx1) / 2
        if center < left_bound or center > right_bound:
            continue
        below.append((abs(center - current_center), block))
    if below:
        below.sort(key=lambda item: item[0])
        return below[0][1]
    return None


def _detect_fields(doc: Document) -> list[FormField]:
    fields: list[FormField] = []
    for page in doc.pages:
        blocks = [b for b in page.blocks if b.text.strip() and b.rect]
        for i, block in enumerate(blocks):
            for _s, _e, label_text, etype, rule_id in _label_hits(block.text):
                if not _label_ok(block.text, _s, _e, label_text):
                    continue
                tail = block.text[_e:].strip(_STRIP)
                if _looks_like_value(tail) and _value_ok_for_type(tail, etype):
                    start = block.text.find(tail, _e)
                    if start >= 0:
                        fields.append(FormField(
                            label_text.strip(), etype, tail, page.index,
                            block.id, start, start + len(tail),
                            _rect_key(block.rect), rule_id))
                        continue
                candidate = _near_value_grid(block, blocks)
                if candidate is not None:
                    value = candidate.text.strip(_STRIP)
                    if _looks_like_value(value) and _value_ok_for_type(value, etype):
                        fields.append(FormField(
                            label_text.strip(), etype, value, page.index,
                            candidate.id, 0, len(candidate.text),
                            _rect_key(candidate.rect), rule_id))
    seen: set[tuple] = set()
    out: list[FormField] = []
    for field in fields:
        key = (field.etype, field.value, field.page, field.block_id,
               field.start, field.end)
        if key in seen:
            continue
        seen.add(key)
        out.append(field)
    return out

def detect_form(doc: Document) -> tuple[list[Entity], list[dict], int, bool, list[str]]:
    """Return (entities, field_meta, form_like, warnings)."""
    texts = [b.text for b in doc.blocks() if b.text]
    text = "\n".join(texts)
    labels = {label for _s, _e, label, _et, _rid in _label_hits(text)}
    marker = bool(_MARKERS.search(text))
    # Annual reports / financial statements / contracts contain many generic
    # label words ("name", "country", "email", "company") in prose. Treating
    # those as form fields produces large numbers of sentence-fragment
    # "addresses"/"orgs". Only treat a document as form-like when we have a
    # strong form marker, or a short document with a real label density.
    page_count = len(getattr(doc, "pages", []) or [])
    prose_markers = bool(re.search(
        r"(?i)\b(annual\s+report|financial\s+statements?|directors'?\s+(?:report|statement)|"
        r"independent\s+auditor|notes\s+to\s+the\s+financial|prospectus|"
        r"conditions\s+of\s+contract|agreement)\b", text[:12000]))
    short_doc = page_count == 0 or page_count <= 20
    label_density = len(labels) / max(1, len(texts))
    form_like = marker or (short_doc and not prose_markers
                           and len(labels) >= 5 and label_density >= 0.02)
    if not form_like:
        return [], [], 0, False, []

    required_blocks: set[tuple] = set()
    for page in doc.pages:
        blocks = [b for b in page.blocks if b.text.strip()]
        for i, block in enumerate(blocks):
            for start, end, label, _et, _rid in _label_hits(block.text):
                if not _label_ok(block.text, start, end, label):
                    continue
                tail = block.text[end:].strip(_STRIP)
                if _looks_like_value(tail) and _value_ok_for_type(tail, _et):
                    required_blocks.add((page.index, block.id, start, end))
                    continue
                if _is_placeholder(tail):
                    tail = ''
                candidate = _near_value_grid(block, blocks)
                if (candidate is not None
                        and _value_ok_for_type(candidate.text.strip(_STRIP), _et)):
                    required_blocks.add((page.index, candidate.id))
    valid_labels = len(required_blocks)

    fields = _detect_fields(doc)
    if not fields:
        return ([], [], valid_labels, True,
                ["form-like document but no label/value fields extracted"])

    entities: list[Entity] = []
    by_key: dict[tuple[str, str], Entity] = {}
    for field in fields:
        key = (field.etype, "".join(field.value.split()).casefold())
        span = Span(block_id=field.block_id, start=field.start,
                    end=field.end, page=field.page, rect=field.rect)
        existing = by_key.get(key)
        if existing is not None:
            # Same value in two cells (Applicant/Beneficiary): keep both rects
            # so redaction covers every occurrence.
            existing.spans.append(span)
            continue
        entity = Entity(
            etype=field.etype,
            value=field.value,
            spans=[span],
            tier="high" if field.etype in (
                "US_SSN", "US_EIN", "ID_NUMBER", "PASSPORT", "LICENSE") else "general",
            confidence=0.92,
            origin="rule",
            status="accepted",
            rule_id=field.rule_id,
        )
        by_key[key] = entity
        entities.append(entity)
    warnings: list[str] = []
    if len(fields) < 2:
        warnings.append("form-like document with very few extracted fields")
    return entities, [f.to_meta() for f in fields], valid_labels, True, warnings


_ADDRESS_RE = re.compile(
    r"^\s*\d{1,6}\s+[A-Z0-9][A-Za-z0-9 .,'#/-]{2,80}\s+"
    r"(?:STREET|ST|AVENUE|AVE|ROAD|RD|BOULEVARD|BLVD|LANE|LN|DRIVE|DR|"
    r"COURT|CT|WAY|PLACE|PL)\.?\s*"
    r"(?:[,.\-]?\s*(?:SUITE|STE|APT|UNIT|#)\s*[A-Z0-9\-]+)?\s*$", re.I)
_CAPS_NAME_RE = re.compile(r"^[A-Z][A-Z .,'\-]{2,40}$")


def detect_address_blocks(doc: Document) -> list[Entity]:
    """Unlabeled mailing address block (e.g. I-797 top-left): name/c-o/street/city."""
    out: list[Entity] = []
    for page in doc.pages:
        blocks = [b for b in page.blocks if b.text.strip() and b.rect]
        for i, block in enumerate(blocks):
            text = block.text.strip()
            if not _ADDRESS_RE.match(text) or len(text) > 80:
                continue
            group = [block]
            found_back = 0
            for back in range(1, 6):
                j = i - back
                if j < 0:
                    break
                cand = blocks[j]
                if abs(float(cand.rect[0]) - float(block.rect[0])) > 30:
                    continue
                gap = float(cand.rect[1]) - float(block.rect[3])
                if gap < -5 or gap > 80:
                    continue
                group.append(cand)
                found_back += 1
                if found_back >= 2:
                    break
            for ahead in range(1, 6):
                j = i + ahead
                if j >= len(blocks):
                    break
                cand = blocks[j]
                if abs(float(cand.rect[0]) - float(block.rect[0])) > 30:
                    continue
                if -5 <= float(block.rect[1]) - float(cand.rect[3]) <= 50:
                    group.append(cand)
                break
            for cand in group:
                value = cand.text.strip()
                if not value:
                    continue
                if cand is block:
                    etype = "ADDRESS"
                elif value.lower().startswith("c/o") or re.search(
                        r"\b(LLC|LTD|INC|CORP|COMPANY|GROUP|LAW)\b", value, re.I):
                    etype = "ORG"
                elif re.match(r"^[A-Z][A-Za-z .\-]+[ ,]\s*[A-Z]{2}\s+\d{5}(?:-\d{4})?$", value):
                    etype = "ADDRESS"
                elif _CAPS_NAME_RE.match(value) and 2 <= len(value.split()) <= 4:
                    etype = "PERSON"
                else:
                    continue
                out.append(Entity(
                    etype=etype, value=value,
                    spans=[Span(block_id=cand.id, start=0, end=len(cand.text),
                                page=cand.page, rect=_rect_key(cand.rect))],
                    tier="general", confidence=0.88, origin="rule",
                    status="accepted", rule_id="form.address_block",
                ))
    seen: set[tuple[str, str]] = set()
    unique: list[Entity] = []
    for entity in out:
        key = (entity.etype, "".join(entity.value.split()).casefold())
        if key in seen:
            continue
        seen.add(key)
        unique.append(entity)
    return unique


_VALUE_PATTERNS: tuple[tuple[str, re.Pattern], ...] = (
    ("EMAIL", re.compile(r"\b[A-Z0-9._%+\-]+@[A-Z0-9.\-]+\.[A-Z]{2,}\b", re.I)),
    ("PHONE", re.compile(r"(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}")),
    ("US_SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
    ("DATE", re.compile(r"\b\d{2}/\d{2}/\d{4}\b")),
    ("ADDRESS", re.compile(r"^\d{5}(?:-\d{4})?$")),
    ("ID_NUMBER", re.compile(r"\b(?:A\d{8,9}|[A-Z]{3}\d{10})\b")),
)


def detect_value_entities(doc: Document) -> list[Entity]:
    """Regex values independent of labels (phone/email/date/ZIP/A-number)."""
    out: list[Entity] = []
    for page in doc.pages:
        for block in page.blocks:
            text = block.text.strip()
            if not text or len(text) > 80:
                continue
            for etype, regex in _VALUE_PATTERNS:
                match = regex.search(text)
                if not match:
                    continue
                value = match.group(0).strip()
                if len(value) < 2:
                    continue
                out.append(Entity(
                    etype=etype, value=value,
                    spans=[Span(block_id=block.id, start=match.start(),
                                end=match.end(), page=block.page,
                                rect=_rect_key(block.rect))],
                    tier="general", confidence=0.90, origin="rule",
                    status="accepted", rule_id="form.value_pattern",
                ))
                break
    seen: set[tuple[str, str]] = set()
    unique: list[Entity] = []
    for entity in out:
        key = (entity.etype, "".join(entity.value.split()).casefold())
        if key in seen:
            continue
        seen.add(key)
        unique.append(entity)
    return unique
