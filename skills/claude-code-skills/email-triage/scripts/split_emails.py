"""
Splits a plain-mode pdftotext export of an Outlook "print to PDF" mailbox
into one markdown section per top-level message.

Usage: python -I split_emails.py <input.txt> <output.md> <source_pdf_name> [--banner "Last, First"]

Each top-level message in these exports looks like:

    <Last, First>
    From: Sent: To: Subject:

    <Last, First> <date/time> <sender or recipient> <subject>

    <body...>

    <page number on its own line>

Note: this is PLAIN pdftotext output (no -layout), which keeps the header
values in correct From/Sent/To/.../Subject order on one line. The -layout
variant shifts the label column by one row relative to the values and
should not be used for parsing.

Design notes (v2):
- The standalone "<Last, First>" banner line (the mailbox owner's own name,
  as Outlook renders it in the printed header) is the boundary between
  top-level messages -- it's the one thing that's consistent across every
  message type seen so far (mail, calendar accept/decline, meeting
  invites), unlike the header-label line that follows it. Pass the exact
  banner text via --banner; it defaults to "MacKenzie, Ashton" (Ashe's own
  name) but any other mailbox owner needs their own value here.
- The header-label line itself varies: "From: Sent: To: Subject:",
  "From: Sent: To: Cc: Subject:", "From: Sent: Subject:" (broadcasts with
  no To:), "From: Sent: To: Subject: Attachments:", and sometimes wraps
  across two physical lines. HEADER_RE matches any of these shapes.
- If no header-label line is found within a few lines of the banner
  (e.g. a true meeting-invite block with When:/Where: fields instead),
  the message is NOT dropped -- it's kept as its own block with the raw
  text intact and flagged as non-standard, so nothing silently vanishes.
"""
import argparse
import re

HEADER_RE = re.compile(
    r"From:\s*Sent:\s*(?:To:\s*)?(?:Cc:\s*)?Subject:\s*(?:Attachments:\s*)?$"
)

# how many non-blank lines after the banner we're willing to join together
# while looking for the header-label line (handles the two-line-wrap case)
MAX_HEADER_LOOKAHEAD = 4


def split_messages(text: str, banner: str):
    """Split on the banner line. Each block starts with the banner itself.
    Content before the first banner (if any) is dropped as spurious."""
    lines = text.split("\n")
    blocks = []
    current = None
    for line in lines:
        if line.strip() == banner:
            if current is not None:
                blocks.append(current)
            current = []
        if current is not None:
            current.append(line)
    if current is not None:
        blocks.append(current)
    return blocks


def find_header_marker_end(block_lines):
    """Return the index (within block_lines) of the last line that's part
    of the header-label line, or None if no match was found nearby."""
    accumulated = ""
    checked = 0
    for i in range(1, len(block_lines)):
        line = block_lines[i].strip()
        if not line:
            if accumulated:
                # a blank line after we've started accumulating means the
                # label line ended without matching -- bail out
                break
            continue
        accumulated = f"{accumulated} {line}".strip() if accumulated else line
        if HEADER_RE.fullmatch(accumulated):
            return i
        checked += 1
        if checked >= MAX_HEADER_LOOKAHEAD:
            break
    return None


def parse_block(block_lines, index, source_pdf):
    # Find the page number: a line that is just digits, usually near the end
    page_match = None
    for line in reversed(block_lines):
        if re.fullmatch(r"\s*\d+\s*", line):
            page_match = line.strip()
            break

    marker_end = find_header_marker_end(block_lines)

    if marker_end is None:
        # Non-standard header (e.g. a true meeting-invite block) -- don't
        # try to parse it, just keep the raw content so nothing is lost.
        body_lines = block_lines[1:]
        if page_match:
            body_lines = [l for l in body_lines if l.strip() != page_match]
        body = "\n".join(body_lines).strip()
        return {
            "index": index,
            "page": page_match or "?",
            "date": "(date not detected)",
            "sender_or_recipient": "(non-standard header — not auto-parsed, see raw body)",
            "body": body,
            "source": source_pdf,
            "unparsed": True,
        }

    # The value line immediately follows the header-label line(s) + blank line:
    # "<banner> <date> <to/cc/subject/attachment values...>"
    value_line = ""
    for line in block_lines[marker_end + 1:]:
        if line.strip():
            value_line = line.strip()
            break

    date_match = re.search(
        r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s*"
        r"\w+ \d{1,2}, \d{4} \d{1,2}:\d{2} [AP]M",
        value_line,
    )
    date_str = date_match.group(0) if date_match else "(date not detected)"

    rest = value_line
    if date_match:
        rest = value_line[date_match.end():].strip()

    body_lines = block_lines[marker_end + 1:]
    # drop the value line itself and trailing page-number line from body
    body_lines = [l for l in body_lines if l.strip() != value_line]
    if page_match:
        body_lines = [l for l in body_lines if l.strip() != page_match]
    body = "\n".join(body_lines).strip()

    return {
        "index": index,
        "page": page_match or "?",
        "date": date_str,
        "sender_or_recipient": rest,
        "body": body,
        "source": source_pdf,
        "unparsed": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("input_path", help="plain-mode pdftotext .txt export")
    parser.add_argument("output_path", help="where to write the split .extracted.md")
    parser.add_argument("source_pdf", help="original PDF filename, recorded per message for traceability")
    parser.add_argument(
        "--banner",
        default="MacKenzie, Ashton",
        help='mailbox owner name exactly as Outlook prints it (e.g. "Last, First"). '
             "This is the one line that reliably marks the start of every message "
             "in these exports, so it must match exactly. Default is Ashe's own name.",
    )
    args = parser.parse_args()

    with open(args.input_path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()

    banner_count = sum(1 for line in text.split("\n") if line.strip() == args.banner)

    blocks = split_messages(text, args.banner)
    messages = [parse_block(b, i + 1, args.source_pdf) for i, b in enumerate(blocks)]
    unparsed_count = sum(1 for m in messages if m["unparsed"])

    with open(args.output_path, "w", encoding="utf-8") as f:
        f.write(f"# Extracted messages from {args.source_pdf}\n\n")
        f.write(f"Total messages: {len(messages)}\n\n")
        for m in messages:
            flag = " — ⚠ NON-STANDARD HEADER, NOT AUTO-PARSED" if m["unparsed"] else ""
            f.write(f"## Message {m['index']} (source page {m['page']}){flag}\n\n")
            f.write(f"- **Date:** {m['date']}\n")
            f.write(f"- **From/To field (raw):** {m['sender_or_recipient']}\n")
            f.write(f"- **Source:** {m['source']}, page {m['page']}\n\n")
            f.write("```\n")
            f.write(m["body"] if m["body"] else "(no body text captured)")
            f.write("\n```\n\n")
            f.write("---\n\n")

    print(f"Wrote {len(messages)} messages to {args.output_path}")
    print(f"Self-check: {banner_count} banner lines found in raw text, {len(messages)} messages written "
          f"({'match' if banner_count == len(messages) else 'MISMATCH — investigate'})")
    if unparsed_count:
        print(f"Warning: {unparsed_count} message(s) had a non-standard header and were kept raw, "
              f"unparsed — review these manually in the output file.")


if __name__ == "__main__":
    main()
