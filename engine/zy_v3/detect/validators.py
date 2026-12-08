"""内置校验器（CONTRACT §3）。

规则 YAML 通过 ``detect.validate: <name>`` 引用这里的校验器；引擎用
``get_validator(name)`` 查找，查不到时**跳过该规则并记 warning**（不许静默放行）。

契约 §3 要求的 11 个校验器：us_ssn / us_itin / us_ein / us_npi / us_dea /
uk_nhs / uk_nino / iban_mod97 / aba_routing / vin_na / luhn。
另有 ``cn_id``（GB 11643 身份证）与 ``uscc``（GB 32100 统一社会信用代码）：
CONTRACT §3 要求 cn-core 包做「身份证 18 位校验」与「USCC」，这两项校验必须
注册在同一个注册表里，否则引擎会按未注册规则跳过。

校验器约定：入参是规则命中的**原始文本**（可能带空格/连字符等分隔），
返回 ``bool``；内部自行抽取数字/去分隔符。
"""
from __future__ import annotations

import re
from typing import Callable

ValidatorFn = Callable[[str], bool]

# 注册表：name -> validator
_REGISTRY: dict[str, ValidatorFn] = {}

__all__ = [
    "ValidatorFn",
    "get_validator",
    "registered_validators",
    "validate",
    "validator",
]


# ────────────────────────────── 注册机制 ──────────────────────────────

def validator(name: str) -> Callable[[ValidatorFn], ValidatorFn]:
    """注册校验器的装饰器：``@validator("us_ssn")``。"""

    if not isinstance(name, str) or not name:
        raise ValueError("validator name must be a non-empty string")

    def register(fn: ValidatorFn) -> ValidatorFn:
        if not callable(fn):
            raise TypeError(f"validator '{name}' must be callable")
        _REGISTRY[name] = fn
        return fn

    return register


def get_validator(name: str) -> ValidatorFn | None:
    """按名取校验器；未注册返回 None（引擎据此 warning + 跳过）。"""
    return _REGISTRY.get(name)


def registered_validators() -> list[str]:
    """已注册的校验器名（排序后，供诊断/测试）。"""
    return sorted(_REGISTRY)


def validate(name: str, raw: str) -> bool:
    """按名执行校验；未注册抛 KeyError（引擎在调用前先 get_validator）。"""
    fn = _REGISTRY.get(name)
    if fn is None:
        raise KeyError(f"validator not registered: {name}")
    return bool(fn(raw))


# ────────────────────────────── 工具函数 ──────────────────────────────

def _digits(raw: str) -> str:
    return "".join(ch for ch in str(raw) if ch.isdigit())


def _luhn_ok(digits: str) -> bool:
    """标准 Luhn（从右往左，偶数位×2，>9 减 9）。"""
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


# ────────────────────────────── US ──────────────────────────────

@validator("us_ssn")
def us_ssn(raw: str) -> bool:
    """9 位；区段非 000/666/900-999；组非 00；序号非 0000。无校验位。"""
    d = _digits(raw)
    if len(d) != 9:
        return False
    area, group, serial = d[:3], d[3:5], d[5:]
    if area in {"000", "666"}:
        return False
    if 900 <= int(area) <= 999:
        return False
    return group != "00" and serial != "0000"


@validator("us_itin")
def us_itin(raw: str) -> bool:
    """首位 9；第 4-5 位 ∈ 70-88 / 90-92 / 94-99。"""
    d = _digits(raw)
    if len(d) != 9 or d[0] != "9":
        return False
    mid = int(d[3:5])
    return 70 <= mid <= 88 or 90 <= mid <= 92 or 94 <= mid <= 99


@validator("us_ein")
def us_ein(raw: str) -> bool:
    """9 位，前缀 01-95；无校验位。"""
    d = _digits(raw)
    if len(d) != 9:
        return False
    return 1 <= int(d[:2]) <= 95


@validator("us_npi")
def us_npi(raw: str) -> bool:
    """10 位；80840 + 前 9 位做 Luhn，第 10 位为校验位。"""
    d = _digits(raw)
    if len(d) != 10:
        return False
    return _luhn_ok("80840" + d)


_DEA_RE = re.compile(r"^[A-Z]{2}\d{7}$")


@validator("us_dea")
def us_dea(raw: str) -> bool:
    """2 字母 + 7 位；(1/3/5 位) + 2×(2/4/6 位) 的个位 = 第 7 位。"""
    s = re.sub(r"[\s\-.]+", "", str(raw)).upper()
    if not _DEA_RE.match(s):
        return False
    d = [int(ch) for ch in s[2:]]
    check = ((d[0] + d[2] + d[4]) + 2 * (d[1] + d[3] + d[5])) % 10
    return check == d[6]


# ────────────────────────────── UK ──────────────────────────────

@validator("uk_nhs")
def uk_nhs(raw: str) -> bool:
    """10 位；前 9 位权重 10..2；check=11-sum%11（11→0），与第 10 位一致。

    check==10 时无合法校验位，视为不合法。
    """
    d = _digits(raw)
    if len(d) != 10:
        return False
    total = sum(int(d[i]) * (10 - i) for i in range(9))
    check = 11 - (total % 11)
    if check == 11:
        check = 0
    if check == 10:
        return False
    return check == int(d[9])


_NINO_RE = re.compile(r"^([A-Z]{2})(\d{6})([A-D])$")
_NINO_PREFIXES = {"BG", "GB", "NK", "KN", "TN", "NT", "ZZ"}
_NINO_FIRST_BAD = set("DFIQUV")
_NINO_SECOND_BAD = set("DFIOQUV")


@validator("uk_nino")
def uk_nino(raw: str) -> bool:
    """2 字母 + 6 位 + 1 字母(A-D)；排除禁用前缀与非法字母。"""
    s = re.sub(r"[\s-]+", "", str(raw)).upper()
    m = _NINO_RE.match(s)
    if not m:
        return False
    prefix = m.group(1)
    if prefix in _NINO_PREFIXES:
        return False
    if prefix[0] in _NINO_FIRST_BAD or prefix[1] in _NINO_SECOND_BAD:
        return False
    return True


# ────────────────────────────── 国际银行/路由 ──────────────────────────────

_IBAN_RE = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]+$")


@validator("iban_mod97")
def iban_mod97(raw: str) -> bool:
    """去空格；前 4 位移到末尾；字母 A=10..Z=35；mod 97 == 1。"""
    s = re.sub(r"\s+", "", str(raw)).upper()
    if not 15 <= len(s) <= 34 or not _IBAN_RE.match(s):
        return False
    rearranged = s[4:] + s[:4]
    numeric = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(numeric) % 97 == 1


@validator("aba_routing")
def aba_routing(raw: str) -> bool:
    """9 位；权重 3,7,1 循环；sum % 10 == 0。"""
    d = _digits(raw)
    if len(d) != 9:
        return False
    weights = (3, 7, 1, 3, 7, 1, 3, 7, 1)
    return sum(int(ch) * w for ch, w in zip(d, weights)) % 10 == 0


# ────────────────────────────── VIN / 卡号 ──────────────────────────────

_VIN_TRANSLIT: dict[str, int] = {str(i): i for i in range(10)}
_VIN_TRANSLIT.update(dict(zip("ABCDEFGH", range(1, 9))))
_VIN_TRANSLIT.update(dict(zip("JKLMN", range(1, 6))))
_VIN_TRANSLIT["P"] = 7
_VIN_TRANSLIT["R"] = 9
_VIN_TRANSLIT.update(dict(zip("STUVWXYZ", range(2, 10))))
_VIN_WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)


@validator("vin_na")
def vin_na(raw: str) -> bool:
    """17 位；排除 I/O/Q；第 9 位北美校验位（0-9 或 X）。"""
    s = re.sub(r"\s+", "", str(raw)).upper()
    if len(s) != 17 or any(ch in "IOQ" for ch in s):
        return False
    total = 0
    for ch, weight in zip(s, _VIN_WEIGHTS):
        val = _VIN_TRANSLIT.get(ch)
        if val is None:
            return False
        total += val * weight
    rem = total % 11
    check = "X" if rem == 10 else str(rem)
    return check == s[8]


@validator("luhn")
def luhn(raw: str) -> bool:
    """通用 Luhn 卡号校验（12-19 位数字）。"""
    d = _digits(raw)
    if not 12 <= len(d) <= 19:
        return False
    return _luhn_ok(d)


# ────────────────────────────── 中国 ──────────────────────────────

_CN_ID_WEIGHTS = (7, 9, 10, 5, 8, 4, 2, 1, 6, 3, 7, 9, 10, 5, 8, 4, 2)
_CN_ID_CHECK = "10X98765432"
_CN_ID_RE = re.compile(r"^\d{17}[\dX]$")


@validator("cn_id")
def cn_id(raw: str) -> bool:
    """GB 11643 居民身份证 18 位校验（前 17 位加权和 mod 11 → 校验码）。"""
    s = str(raw).strip().upper()
    if not _CN_ID_RE.match(s):
        return False
    total = sum(int(ch) * w for ch, w in zip(s[:17], _CN_ID_WEIGHTS))
    return _CN_ID_CHECK[total % 11] == s[17]


_USCC_CHARSET = "0123456789ABCDEFGHJKLMNPQRTUWXY"
_USCC_WEIGHTS = (1, 3, 9, 27, 19, 26, 16, 17, 20, 29, 25, 13, 8, 24, 10, 30, 28)
_USCC_ALLOWED = set(_USCC_CHARSET)


@validator("uscc")
def uscc(raw: str) -> bool:
    """GB 32100 统一社会信用代码 18 位校验（mod 31）。"""
    s = str(raw).strip().upper()
    if len(s) != 18 or any(ch not in _USCC_ALLOWED for ch in s):
        return False
    total = sum(_USCC_CHARSET.index(ch) * w for ch, w in zip(s[:17], _USCC_WEIGHTS))
    check = 31 - (total % 31)
    if check == 31:
        check = 0
    return _USCC_CHARSET[check] == s[17]


# ────────────────────────────── 台湾（繁体中文） ──────────────────────────────

_TW_LETTER = {
    "A": 10, "B": 11, "C": 12, "D": 13, "E": 14, "F": 15, "G": 16, "H": 17,
    "I": 34, "J": 18, "K": 19, "L": 20, "M": 21, "N": 22, "O": 35, "P": 23,
    "Q": 24, "R": 25, "S": 26, "T": 27, "U": 28, "V": 29, "W": 32, "X": 30,
    "Y": 31, "Z": 33,
}
_TW_WEIGHTS = (1, 9, 8, 7, 6, 5, 4, 3, 2, 1, 1)
_TW_ID_RE = re.compile(r"^[A-Z][12]\d{8}$")


@validator("tw_id")
def tw_id(raw: str) -> bool:
    """台湾地区身份证号：1 字母 + 性别位(1/2) + 8 位数字，加权和 mod 10 == 0。"""
    s = str(raw).strip().upper()
    if not _TW_ID_RE.match(s):
        return False
    letter = _TW_LETTER[s[0]]
    digits = [letter // 10, letter % 10] + [int(ch) for ch in s[1:]]
    return sum(d * w for d, w in zip(digits, _TW_WEIGHTS)) % 10 == 0


# ────────────────────────────── SG / HK / MY ──────────────────────────────

_SG_NRIC_RE = re.compile(r"^([STFGM])(\d{7})([A-Z])$")
_SG_NRIC_WEIGHTS = (2, 7, 6, 5, 4, 3, 2)
_SG_NRIC_MAP_ST = "JZIHGFEDCBA"
_SG_NRIC_MAP_FG = "XWUTRQPNMLK"


@validator("sg_nric")
def sg_nric(raw: str) -> bool:
    """Singapore NRIC/FIN check letter.

    S/F offset 0; T/G offset 4; M offset 3 (M-series unofficial but widely used).
    S/T map JZIHGFEDCBA; F/G/M map XWUTRQPNMLK.
    """
    s = re.sub(r"[\s-]+", "", str(raw)).upper()
    m = _SG_NRIC_RE.match(s)
    if not m:
        return False
    prefix, digits, check = m.group(1), m.group(2), m.group(3)
    total = sum(int(d) * w for d, w in zip(digits, _SG_NRIC_WEIGHTS))
    offset = {"S": 0, "T": 4, "F": 0, "G": 4, "M": 3}[prefix]
    idx = (total + offset) % 11
    mapping = _SG_NRIC_MAP_ST if prefix in ("S", "T") else _SG_NRIC_MAP_FG
    return mapping[idx] == check


_HK_ID_RE = re.compile(r"^([A-Z]{1,2})(\d{6})([0-9A])$")
_HK_WEIGHTS = (9, 8, 7, 6, 5, 4, 3, 2)


@validator("hk_id")
def hk_id(raw: str) -> bool:
    """Hong Kong Identity Card check digit (1-2 letters + 6 digits + check)."""
    s = re.sub(r"[\s()\-]+", "", str(raw)).upper()
    m = _HK_ID_RE.match(s)
    if not m:
        return False
    letters, digits, check = m.group(1), m.group(2), m.group(3)
    if len(letters) == 1:
        body = " " + letters + digits
    else:
        body = letters + digits
    total = 0
    for ch, w in zip(body, _HK_WEIGHTS):
        if ch == " ":
            val = 36
        elif ch.isalpha():
            val = ord(ch) - ord("A") + 10
        else:
            val = int(ch)
        total += val * w
    rem = total % 11
    expected = 11 - rem
    if expected == 10:
        expected_ch = "A"
    elif expected == 11:
        expected_ch = "0"
    else:
        expected_ch = str(expected)
    return expected_ch == check


_MY_IC_RE = re.compile(r"^(\d{6})[- ]?(\d{2})[- ]?(\d{4})$")
_MY_STATE_CODES = {f"{i:02d}" for i in range(1, 17)} | {"21", "22", "23", "24"}


@validator("my_ic")
def my_ic(raw: str) -> bool:
    """Malaysia MyKad: YYMMDD-PB-###G; validate date and state code."""
    s = str(raw).strip()
    m = _MY_IC_RE.match(s)
    if not m:
        return False
    date_part, state, _serial = m.groups()
    yy, mm, dd = int(date_part[0:2]), int(date_part[2:4]), int(date_part[4:6])
    # 00 dd/mm is used for some foreigner/refugee documents; accept 00 month/day
    if not (1 <= mm <= 12):
        return False
    if dd != 0 and not (1 <= dd <= 31):
        return False
    if state not in _MY_STATE_CODES:
        return False
    return True


_SG_UEN_RE = re.compile(
    r"^(?:(?:19|20)\d{7}[A-Z]|\d{8}[A-Z]|[TSR]\d{2}[A-Z]{2}\d{4}[A-Z])$")


@validator("sg_uen")
def sg_uen(raw: str) -> bool:
    """Singapore UEN format (8/9-digit + letter, or T/S/R 10-char)."""
    s = re.sub(r"\s+", "", str(raw)).upper()
    return bool(_SG_UEN_RE.match(s))


_HK_BRN_RE = re.compile(r"^\d{8}(?:-\d{3})?$")


@validator("hk_brn")
def hk_brn(raw: str) -> bool:
    """Hong Kong Business Registration Number (8 digits, optional branch)."""
    return bool(_HK_BRN_RE.match(re.sub(r"\s+", "", str(raw))))


_MY_SSM_RE = re.compile(r"^(?:(?:19|20)\d{10}|\d{6,7}-[A-Z])$")


@validator("my_ssm")
def my_ssm(raw: str) -> bool:
    """Malaysia SSM company number (12-digit new / old 6-7 digit + letter)."""
    return bool(_MY_SSM_RE.match(re.sub(r"\s+", "", str(raw)).upper()))


_MY_TIN_RE = re.compile(r"^[A-Z]{1,2}\d{9,11}$")


@validator("my_tin")
def my_tin(raw: str) -> bool:
    """Malaysia Tax Identification Number (format check only)."""
    return bool(_MY_TIN_RE.match(re.sub(r"[\s-]+", "", str(raw)).upper()))


# ────────────────────────────── English name/org filters ──────────────────────────────

_NAME_STOP = {
    "the", "this", "that", "these", "those", "if", "in", "on", "at", "by",
    "for", "and", "or", "of", "to", "from", "with", "as", "is", "are",
    "was", "were", "be", "been", "being", "a", "an", "it", "its", "our",
    "your", "their", "his", "her", "we", "you", "they", "i", "he", "she",
}


@validator("person_name")
def person_name(raw: str) -> bool:
    """Reject sentence fragments / stop words from English person rules."""
    words = [w.strip(".,;:()[]") for w in str(raw).split() if w.strip(".,;:()[]")]
    # A bare surname is usually a caption fragment ("Carlson", "Chan") in
    # annual reports. Require a given name + family name for precision.
    if not (2 <= len(words) <= 4):
        return False
    if any(w.casefold() in _NAME_STOP for w in words):
        return False
    if any(any(ch.isdigit() for ch in w) for w in words):
        return False
    if any(w.islower() for w in words):
        return False
    return True


_ORG_STOP = {
    "the", "this", "that", "these", "those", "corporate", "chargeable",
    "foreign-sourced", "foreign", "philanthropy", "claimant", "prospectus",
    "consolidated", "notes", "company", "group", "section", "part",
    "transferor", "transferee", "revenue", "another", "ultimate", "holding",
    "clearing", "bond", "connect", "licensed", "joint", "co", "parent",
    "subsidiary", "related", "operating", "listed", "public", "private",
    "local", "annual", "general", "special", "trust", "fund",
    "limited", "liability",
}


@validator("org_name")
def org_name(raw: str) -> bool:
    """Reject generic tax/legal phrases that end with Inc/Ltd/Company."""
    words = [w.strip(".,;:()[]") for w in str(raw).split() if w.strip(".,;:()[]")]
    if len(words) < 2:
        return False
    significant = [w for w in words[:-1]
                   if w.casefold() not in _ORG_STOP]
    # "Transferor Company", "Clearing Company", "Co. Ltd." are section
    # headings, not organizations. A real org has at least one distinctive
    # word before its legal suffix.
    if not significant:
        return False
    return True


_ZH_ORG_BAD_PREFIX = (
    "透過", "经过", "經過", "如果", "將", "将", "由", "但", "是", "的",
    "該", "该", "其", "此", "這些", "这些", "帳戶", "账户", "客戶",
    "客户", "委任", "所", "及", "或", "與", "与", "在", "為", "为",
    "了", "並", "并", "就", "也", "未", "已", "可", "本", "上述",
)


@validator("org_name_zh")
def org_name_zh(raw: str) -> bool:
    """Reject sentence fragments picked up by broad Chinese ``公司`` rules."""
    s = str(raw or "").strip()
    if len(s) < 2:
        return False
    if any(s.startswith(prefix) for prefix in _ZH_ORG_BAD_PREFIX):
        return False
    if s.endswith(("。", "，", "；", "：", "、", ":", ",", ";")):
        return False
    if any(ch in s for ch in "\r\n"):
        return False
    return True
