"""Load Burmese novel synopsis and chapter_1 from input.txt or interactive terminal."""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass
class NovelInput:
    """Validated novel synopsis and chapter 1 text."""

    synopsis: str
    chapter_1: str


_SYNOPSIS_HEADER_RE = re.compile(
    r"^\s*(?:\[\s*SYNOPSIS\s*\]|SYNOPSIS\s*:|အကျဉ်းချုပ်\s*:?)\s*$",
    re.IGNORECASE,
)
_CHAPTER_HEADER_RE = re.compile(
    r"^\s*(?:\[\s*CHAPTER[_\s-]*1\s*\]|CHAPTER[_\s-]*1\s*:|အခန်း\s*[\(（]?\s*[1၁]\s*[\)）]?\s*:?)\s*$",
    re.IGNORECASE,
)


def parse_input_text(raw_text: str) -> NovelInput:
    """Parse raw text into synopsis and chapter_1 sections."""
    text = raw_text.lstrip("\ufeff").strip()
    if not text:
        raise ValueError("Input text is empty. Please provide both synopsis and chapter_1.")

    lines = text.splitlines()
    synopsis_lines: list[str] = []
    chapter_lines: list[str] = []
    current_section: str | None = None

    for line in lines:
        if _SYNOPSIS_HEADER_RE.match(line):
            current_section = "synopsis"
            continue
        if _CHAPTER_HEADER_RE.match(line):
            current_section = "chapter_1"
            continue

        if current_section == "synopsis":
            synopsis_lines.append(line)
        elif current_section == "chapter_1":
            chapter_lines.append(line)

    synopsis = "\n".join(synopsis_lines).strip()
    chapter_1 = "\n".join(chapter_lines).strip()

    # Fallback: support inline "SYNOPSIS: ..." / "CHAPTER_1: ..." on the same line
    if not synopsis and not chapter_1:
        inline_match = re.search(
            r"(?:^|\n)\s*(?:SYNOPSIS|အကျဉ်းချုပ်)\s*:\s*(.+?)"
            r"\n\s*(?:CHAPTER[_\s-]*1|အခန်း\s*[\(（]?\s*[1၁]\s*[\)）]?)\s*:\s*(.+)$",
            text,
            flags=re.IGNORECASE | re.DOTALL,
        )
        if inline_match:
            synopsis = inline_match.group(1).strip()
            chapter_1 = inline_match.group(2).strip()

    # Fallback: support '---' divider
    if not synopsis and not chapter_1 and "\n---\n" in text:
        parts = text.split("\n---\n", 1)
        synopsis = parts[0].strip()
        chapter_1 = parts[1].strip()

    if not synopsis or not chapter_1:
        raise ValueError(
            "Could not find both [SYNOPSIS] and [CHAPTER_1] sections in input.txt.\n"
            "Format your file like:\n"
            "[SYNOPSIS]\n<မြန်မာလို အကျဉ်းချုပ်>\n\n[CHAPTER_1]\n<မြန်မာလို အခန်း ၁>"
        )

    return NovelInput(synopsis=synopsis, chapter_1=chapter_1)


def load_from_file(path: Path) -> NovelInput:
    """Read and parse synopsis and chapter_1 from a UTF-8 text file."""
    if not path.is_file():
        raise FileNotFoundError(f"Input file not found: {path}")
    raw_text = path.read_text(encoding="utf-8")
    return parse_input_text(raw_text)


def _read_multiline_block(prompt_label: str) -> str:
    """Read multi-line text from terminal until user types END on its own line or EOF."""
    print(f"\n=== {prompt_label} ===")
    print("စာသားကို ရိုက်ထည့်ပါ (သို့) Paste လုပ်ပါ။ ပြီးလျှင် စာကြောင်းအသစ်မှာ END ဟုရိုက်ပြီး Enter နှိပ်ပါ:")
    lines: list[str] = []
    while True:
        try:
            line = input()
        except EOFError:
            break
        if line.strip().upper() == "END":
            break
        lines.append(line)
    return "\n".join(lines).strip()


def load_from_terminal() -> NovelInput:
    """Prompt the user interactively in the terminal for synopsis and chapter_1."""
    if hasattr(sys.stdin, "reconfigure"):
        try:
            sys.stdin.reconfigure(encoding="utf-8")
        except Exception:
            pass

    synopsis = _read_multiline_block("ဝတ္ထုအကျဉ်းချုပ် (SYNOPSIS)")
    if not synopsis:
        raise ValueError("Synopsis ကို မထည့်ထားပါ။")

    chapter_1 = _read_multiline_block("အခန်း ၁ (CHAPTER 1)")
    if not chapter_1:
        raise ValueError("Chapter 1 ကို မထည့်ထားပါ။")

    return NovelInput(synopsis=synopsis, chapter_1=chapter_1)


def load_novel_input(
    input_file: Path | None = None,
    interactive: bool = False,
    synopsis_text: str | None = None,
    chapter_text: str | None = None,
) -> NovelInput:
    """Resolve novel input from CLI text, input.txt file, or interactive terminal."""
    if synopsis_text and chapter_text:
        return NovelInput(synopsis=synopsis_text.strip(), chapter_1=chapter_text.strip())

    if interactive:
        return load_from_terminal()

    if input_file and input_file.is_file():
        return load_from_file(input_file)

    print(f"'{input_file}' ဖိုင် မတွေ့သောကြောင့် Terminal မှ တိုက်ရိုက်ထည့်သွင်းသည့်စနစ်သို့ ပြောင်းလဲပါမည်။")
    return load_from_terminal()
