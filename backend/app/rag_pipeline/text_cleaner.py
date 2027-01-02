import re


def clean_text(text: str) -> str:
    """Clean extracted PDF text without collapsing meaningful line structure."""
    if not text or not text.strip():
        return ""

    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines: list[str] = []
    blank_run = 0
    in_code_fence = False

    for raw_line in normalized.split("\n"):
        stripped = raw_line.strip()
        if stripped.startswith("```"):
            line = stripped
            in_code_fence = not in_code_fence
        elif in_code_fence:
            line = raw_line.strip("\n")
        else:
            line = re.sub(r"[^\S\n]+", " ", raw_line).strip()
        if line:
            lines.append(line)
            blank_run = 0
        else:
            blank_run += 1
            if blank_run <= 2 and lines:
                lines.append("")

    while lines and not lines[-1]:
        lines.pop()

    cleaned: list[str] = []
    previous_blank = False
    for line in lines:
        if not line:
            if not previous_blank:
                cleaned.append("")
            previous_blank = True
        else:
            cleaned.append(line)
            previous_blank = False
    return "\n".join(cleaned).strip()
