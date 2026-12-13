import re

_ABBREVIATIONS = [
    (r"\bSAINT\b", "ST"),
    (r"\bSTE\b", "ST"),
    (r"\bFORT\b", "FT"),
    (r"\bMOUNT\b", "MT"),
    (r"\bMOUNTAIN\b", "MTN"),
    (r"\bNORTH\b", "N"),
    (r"\bSOUTH\b", "S"),
    (r"\bEAST\b", "E"),
    (r"\bWEST\b", "W"),
]


def normalize_name(name: str) -> str:
    s = name.upper().replace("&", " AND ")
    s = re.sub(r"[^A-Z0-9 ]+", " ", s)
    for pattern, repl in _ABBREVIATIONS:
        s = re.sub(pattern, repl, s)
    return re.sub(r"\s+", "", s)
