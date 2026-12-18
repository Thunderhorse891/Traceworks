"""Offline validation and literal matching for a single public contact term."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re


@dataclass(frozen=True)
class Term:
    kind: str
    value: str = field(repr=False)
    masked: str
    variants: tuple[str, ...] = field(repr=False)


_HINT = (
    "Use one public email address or phone number by itself. Include the international dialing prefix."
)
_CODES = {
    str(n)
    for country in json.loads(
        (Path(__file__).parent / "vendor/countries.min.json").read_text(encoding="utf-8")
    ).values()
    for n in country["phone"]
}
_LABEL = re.compile(
    r"^(?:(?:this |the |my |public )*)(e-?mail(?: address)?|(?:mobile |cell )?phone(?: number)?|telephone|tel)\b[ :]*",
    re.I,
)
_CONTEXT = re.compile(
    r"\b(?:parcel|property|deed|docket|case|filing|record id|account id|registry|zipcode|zip code|postal code|tax id|business id|tracking|invoice|sku|order|reference|serial|isbn|lei|company number|registration number)\b",
    re.I,
)
_COMMAND = re.compile(
    r"^(?:(?:please|can you|could you|would you|rook,?) )*"
    r"(?:(?:find(?: me)?|search(?: for)?|look up|lookup|check(?: for)?|research|show me|"
    r"tell me about|who (?:is|owns)|what is|what can you find (?:on|about)|where (?:does|is)|is|does) )?"
    r"(?:(?:the |any |all )?(?:public |online )?(?:information|info|mentions|matches|records|results|listings|profiles|osint) (?:for|about|on|of|by) )?",
    re.I,
)
_EMAIL = re.compile(
    r"(?P<local>[a-z0-9_+%'-]+(?:\.[a-z0-9_+%'-]+)*)@"
    r"(?P<domain>(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63})",
    re.ASCII | re.I,
)


def _phone(value):
    plain = re.sub(r"\(([0-9]{1,5})\)", r"\1", value)
    if not re.fullmatch(r"(?:\+ ?)?[0-9]+(?:[ .-][0-9]+)*", plain) or value.count("(") > 1:
        raise ValueError(_HINT)
    digits = re.sub(r"\D", "", value)
    international = value.startswith(("+", "00"))
    if value.startswith("00"):
        digits = digits[2:]
    if not 8 <= len(digits) <= 15 or len(set(digits)) < 2:
        raise ValueError(_HINT)
    if not international and len(digits) == 10:
        digits = "1" + digits
    normalized = "+" + digits
    forms = [normalized, value]
    if digits.startswith("1"):
        national = digits[1:]
        if not re.fullmatch(r"[2-9]\d{2}[2-9]\d{6}", national) or len(set(national)) == 1:
            raise ValueError(_HINT)
        a, b, c = national[:3], national[3:6], national[6:]
        forms.extend(
            (
                national,
                f"{a}-{b}-{c}",
                f"({a}) {b}-{c}",
                f"{a}.{b}.{c}",
                f"+1 {a} {b} {c}",
            )
        )
    elif not international or not any(digits[:n] in _CODES for n in (1, 2, 3)):
        raise ValueError(_HINT)
    return Term("phone", normalized, "••• ••• ••" + digits[-2:], tuple(dict.fromkeys(forms)))


def parse(text: str) -> Term | None:
    """Unrelated prompts pass through. Ambiguous contact questions stay local."""
    raw = " ".join(text.split()).strip().rstrip("?!.").strip()
    email_hint = bool(re.search(r"[\w.+%'-]@|[\w.-] +@ +[\w-]+\.", raw))
    labeled = bool(re.search(r"\b(?:phone|telephone|e-?mail|tel)\b", raw, re.I))
    if (
        not email_hint
        and not labeled
        and (
            _CONTEXT.search(raw)
            or re.search(r"\b\d{1,7}[a-z]?\s+[^\W\d_].+\b\d{5}(?:-\d{4})?\b", raw, re.I)
        )
    ):
        return None
    value = _COMMAND.sub("", raw, count=1).strip()
    label = _LABEL.match(value) if not _EMAIL.fullmatch(value) else None
    expected = ""
    if label:
        expected = "email" if label[1].lower().startswith("e") else "phone"
        value = value[label.end() :]
    value = re.sub(
        r" (?:appear(?: online)?|listed online|published online|online|please|publicly)$",
        "",
        value,
        flags=re.I,
    )
    for start, end in (('"', '"'), ("“", "”"), ("'", "'"), ("‘", "’")):
        if value.startswith(start) and value.endswith(end):
            value = value[1:-1].strip()
            break
    if not expected and value.startswith("@") and re.fullmatch(r"@[\w.-]+", value):
        return None
    if not email_hint and not labeled and not re.search(r"(?:[0-9][(). -]*){7}", raw):
        return None
    if len(raw) > 320 or len(value) > 254:
        raise ValueError(_HINT)
    if "@" in value:
        hit = _EMAIL.fullmatch(value)
        if expected == "phone" or not hit or len(hit["local"]) > 64:
            raise ValueError(_HINT)
        address = value.lower()
        return Term("email", address, address[0] + "•••@" + hit["domain"].lower(), (address,))
    if expected == "email":
        raise ValueError(_HINT)
    return _phone(value)


def matches(term: Term, text: str) -> bool:
    """Match a complete address or number, never a fragment of a longer identifier."""
    if term.kind == "email":
        return bool(
            re.search(
                r"(?<![\w.@+%-])(?<!\w')" + re.escape(term.value) + r"(?![\w@+-]|\.[\w-])",
                text,
                re.I,
            )
        )
    if term.kind != "phone":
        return False
    # North American listings often omit +1. Keep every other country prefix.
    digits = term.value[1:]
    us = digits.startswith("1")
    sep = r"[ .()\-\u00a0\u2010–]{0,4}"
    prefix = rf"(?:(?:\+|00)?1{sep})?" if us else r"(?:\+|00) ?"
    pattern = prefix + sep.join(digits[1:] if us else digits)
    for hit in re.finditer(pattern, text):
        before, after = text[: hit.start()], text[hit.end() :]
        if re.search(r"[\w+@]$|[0-9+][ .()\-]*$", before):
            continue
        if re.match(r"[\w@+]|[ .()\-]*[0-9]", after):
            continue
        return True
    return False
