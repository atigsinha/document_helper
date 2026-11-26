import sys
from pathlib import Path
from pypdf import PdfReader, PdfWriter

def order_key(path):
    """Return the leading number of the filename (text before the first space), or None."""
    first = path.name.split(" ")[0]
    return int(first) if first.isdigit() else None

def main(folder, output=None):
    folder = Path(folder).expanduser()
    if not folder.is_dir():
        sys.exit(f"Not a folder: {folder}")

    output = Path(output).expanduser() if output else folder / "merged.pdf"

    numbered, skipped = [], []
    for p in folder.iterdir():
        if p.suffix.lower() != ".pdf" or p.resolve() == output.resolve():
            continue
        key = order_key(p)
        (numbered if key is not None else skipped).append((key, p))

    if not numbered:
        sys.exit("No PDFs with a numeric prefix found.")

    numbered.sort(key=lambda x: (x[0], x[1].name))

    # Warn about duplicate numbers
    seen = {}
    for key, p in numbered:
        seen.setdefault(key, []).append(p.name)
    for key, names in seen.items():
        if len(names) > 1:
            print(f"Warning: number {key} used by multiple files: {names}")

    for _, p in skipped:
        print(f"Skipped (no numeric prefix): {p.name}")

    writer = PdfWriter()
    for _, p in numbered:
        reader = PdfReader(p)
        start = len(writer.pages)
        for page in reader.pages:
            writer.add_page(page)
        writer.add_outline_item(p.stem, start)  # bookmark per file
        print(f"Added: {p.name} ({len(reader.pages)} pages)")

    with open(output, "wb") as f:
        writer.write(f)
    print(f"\nDone: {len(writer.pages)} pages written to {output}")

if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        print("Usage: python3 merge_pdfs.py /path/to/folder [output.pdf]")
        sys.exit(1)
    main(*sys.argv[1:])
