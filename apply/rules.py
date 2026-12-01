"""Standing rules for automated applications."""
import re

# FAANG: never auto-submit. Prepare, then wait for Azhar's explicit approval.
APPROVAL_REQUIRED = re.compile(
    r"\b(meta|facebook|instagram|whatsapp|amazon|aws|amazon web services|apple|netflix|google|alphabet|youtube|deepmind)\b",
    re.I,
)

def needs_approval(company: str) -> bool:
    return bool(APPROVAL_REQUIRED.search(company or ""))
