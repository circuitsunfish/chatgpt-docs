"""
Experiment: parse .eml files directly using Python's stdlib email module,
instead of the pdftotext + regex-splitting pipeline used for PDF exports.

Usage: python -I parse_eml.py <folder_with_eml_files> <output.md>
"""
import email
import email.policy
import sys
from pathlib import Path


def get_body(msg):
    if msg.is_multipart():
        for part in msg.walk():
            if part.get_content_type() == "text/plain" and not part.get_filename():
                try:
                    return part.get_content().strip()
                except Exception:
                    continue
        # fall back to html->text-ish if no plain part
        for part in msg.walk():
            if part.get_content_type() == "text/html" and not part.get_filename():
                try:
                    return part.get_content().strip()
                except Exception:
                    continue
        return "(no body found)"
    else:
        try:
            return msg.get_content().strip()
        except Exception:
            return "(could not decode body)"


def main():
    if len(sys.argv) != 3:
        print("Usage: python -I parse_eml.py <folder> <output.md>")
        sys.exit(1)

    folder = Path(sys.argv[1])
    output_path = Path(sys.argv[2])
    eml_files = sorted(folder.glob("*.eml"))

    with open(output_path, "w", encoding="utf-8") as out:
        out.write(f"# Parsed .eml files from {folder}\n\n")
        out.write(f"Total files: {len(eml_files)}\n\n")
        for i, path in enumerate(eml_files, 1):
            with open(path, "rb") as f:
                msg = email.message_from_binary_file(f, policy=email.policy.default)

            out.write(f"## Message {i}: {path.name}\n\n")
            out.write(f"- **From:** {msg.get('From', '(none)')}\n")
            out.write(f"- **To:** {msg.get('To', '(none)')}\n")
            if msg.get("Cc"):
                out.write(f"- **Cc:** {msg.get('Cc')}\n")
            out.write(f"- **Subject:** {msg.get('Subject', '(none)')}\n")
            out.write(f"- **Date:** {msg.get('Date', '(none)')}\n")
            attachments = [p.get_filename() for p in msg.walk() if p.get_filename()]
            if attachments:
                out.write(f"- **Attachments:** {', '.join(attachments)}\n")
            out.write("\n```\n")
            out.write(get_body(msg))
            out.write("\n```\n\n---\n\n")

    print(f"Wrote {len(eml_files)} parsed messages to {output_path}")


if __name__ == "__main__":
    main()
