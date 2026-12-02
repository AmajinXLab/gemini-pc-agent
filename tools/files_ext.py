"""File & image productivity tools (F-310): edit_file, read_image."""

from __future__ import annotations

from pathlib import Path

from mcp.server.fastmcp import Image
from mcp.types import ToolAnnotations

import security

IMAGE_MIME_MAP = {
    ".png": "png",
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".webp": "webp",
    ".bmp": "bmp",
    ".gif": "gif",
}

RO = ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False)
RW = ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False)


def register(mcp) -> None:
    @mcp.tool(annotations=RW, structured_output=False)
    def edit_file(
        path: str,
        old_text: str,
        new_text: str,
        replace_all: bool = False,
        encoding: str = "utf-8",
    ) -> str:
        """Edit part of a text file by replacing an exact text block without rewriting the whole file.

        Args:
            path: Target file path.
            old_text: Exact substring to find.
            new_text: Replacement text.
            replace_all: Replace every occurrence instead of requiring a unique match.
            encoding: File encoding (default utf-8).
        """
        p = Path(path).expanduser()
        if not p.exists():
            return f"ERROR: file not found: {p}"
        if p.is_dir():
            return f"ERROR: path is a directory: {p}"
        if not old_text:
            return "ERROR: old_text must not be empty."

        try:
            content = p.read_text(encoding=encoding)
        except Exception as exc:
            return f"ERROR reading {p}: {exc}"

        count = content.count(old_text)
        if count == 0:
            return f"ERROR: old_text not found in {p}."
        if count > 1 and not replace_all:
            return (
                f"ERROR: old_text matched {count} times in {p}. "
                "Provide more surrounding context or set replace_all=true."
            )

        updated = content.replace(old_text, new_text) if replace_all else content.replace(old_text, new_text, 1)
        try:
            p.write_text(updated, encoding=encoding)
        except Exception as exc:
            return f"ERROR writing {p}: {exc}"

        replaced = count if replace_all else 1
        security.audit_log("edit_file", f"path={p} replacements={replaced}")
        return f"OK: edited {p} ({replaced} replacement(s))"

    @mcp.tool(annotations=RO, structured_output=False)
    def read_image(path: str) -> Image:
        """Read a local image file from disk so you can visually inspect it.

        Args:
            path: Path to a .png, .jpg, .jpeg, .webp, .bmp, or .gif file.
        """
        p = Path(path).expanduser()
        if not p.exists() or p.is_dir():
            raise FileNotFoundError(f"Image file not found: {p}")
        fmt = IMAGE_MIME_MAP.get(p.suffix.lower())
        if not fmt:
            raise ValueError(f"Unsupported image extension '{p.suffix}'. Supported: {', '.join(IMAGE_MIME_MAP)}")
        if p.stat().st_size > 15 * 1024 * 1024:
            raise ValueError("Image exceeds 15 MB limit.")
        return Image(path=str(p), format=fmt)
