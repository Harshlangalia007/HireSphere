"""Validators for candidate profile fields and resume uploads."""

import os
import re

from django.core.exceptions import ValidationError

MAX_RESUME_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_RESUME_EXTENSIONS = {".pdf", ".doc", ".docx"}
RESUME_MAGIC_SIGNATURES = {
    ".pdf": (b"%PDF-",),
    ".docx": (b"PK\x03\x04",),
    ".doc": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",),
}

PHONE_REGEX = re.compile(r"^[0-9+\-\s()]{7,20}$")


def validate_phone_number(value):
    """Validate optional phone number format within the 20-char database limit."""
    cleaned = (value or "").strip()
    if not cleaned:
        return ""
    if not PHONE_REGEX.match(cleaned):
        raise ValidationError(
            "Enter a valid phone number (7 to 20 characters: digits, spaces, +, -, or parentheses)."
        )
    return cleaned


def validate_resume_file(uploaded_file):
    """
    Validate uploaded resume size, extension, and leading magic bytes.

    Checking leading file bytes prevents arbitrary HTML/scripts/executables
    renamed to `.pdf` or `.docx` from being accepted.
    """
    if uploaded_file.size == 0:
        raise ValidationError("The uploaded resume file is empty.")

    if uploaded_file.size > MAX_RESUME_SIZE_BYTES:
        raise ValidationError("Resume file size must not exceed 5 MB.")

    _, ext = os.path.splitext(uploaded_file.name or "")
    ext = ext.lower()
    if ext not in ALLOWED_RESUME_EXTENSIONS:
        raise ValidationError("Allowed resume formats are PDF, DOC, and DOCX.")

    expected_prefixes = RESUME_MAGIC_SIGNATURES[ext]
    current_pos = uploaded_file.tell()
    try:
        uploaded_file.seek(0)
        header = uploaded_file.read(16)
    finally:
        uploaded_file.seek(current_pos)

    if not any(header.startswith(prefix) for prefix in expected_prefixes):
        raise ValidationError(
            f"The file contents do not match a valid {ext.lstrip('.').upper()} document."
        )
