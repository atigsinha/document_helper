import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from io import BytesIO
from pathlib import Path
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas

# Dropdown label -> built-in PDF font (no font files needed)
FONTS = {
    "Times New Roman": "Times-Roman",
    "Times New Roman (Bold)": "Times-Bold",
    "Arial / Helvetica": "Helvetica",
    "Arial / Helvetica (Bold)": "Helvetica-Bold",
    "Courier New": "Courier",
}
DEFAULT_FONT = "Times New Roman"
DEFAULT_SIZE = "24"
DEFAULT_MARGIN_RIGHT = "40"
DEFAULT_MARGIN_TOP = "40"


def parse_skip(spec, total):
    """Turn '1, 4-6, 9' into {1, 4, 5, 6, 9}. Raises ValueError on bad input."""
    spec = spec.replace("\u2013", "-").replace("\u2014", "-").strip()
    if not spec:
        return set()
    pages = set()
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            if "-" in part:
                a, b = [int(x) for x in part.split("-", 1)]
                if a > b:
                    raise ValueError(f"Range '{part}' goes backwards.")
                rng = range(a, b + 1)
            else:
                rng = [int(part)]
        except ValueError as e:
            if "backwards" in str(e):
                raise
            raise ValueError(f"Can't understand '{part}'. Use formats like 4,5 or 4-6.")
        for n in rng:
            if n < 1 or n > total:
                raise ValueError(f"Page {n} is out of range (document has {total} pages).")
            pages.add(n)
    return pages


def make_stamp(text, width, height, font, size, margin_right, margin_top):
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height))
    c.setFont(font, size)
    # Place by the text's top edge so the margin is measured to the visible number
    c.drawRightString(width - margin_right, height - margin_top - size * 0.72, text)
    c.save()
    buf.seek(0)
    return PdfReader(buf).pages[0]


def number_pdf(src, dst, skip_spec, start_number, font, size, margin_right, margin_top, log):
    src, dst = Path(src), Path(dst)
    if not src.is_file():
        raise ValueError(f"Input file not found:\n{src}")
    if src.resolve() == dst.resolve():
        raise ValueError("Output file must be different from the input file.")

    writer = PdfWriter(clone_from=str(src))
    total = len(writer.pages)
    skip = parse_skip(skip_spec, total)

    numbered = 0
    for i, page in enumerate(writer.pages):
        if (i + 1) in skip:
            continue
        w = float(page.mediabox.width)
        h = float(page.mediabox.height)
        stamp = make_stamp(str(start_number + i), w, h, font, size, margin_right, margin_top)
        page.merge_page(stamp)
        numbered += 1

    with open(dst, "wb") as f:
        writer.write(f)

    log(f"Total pages: {total}")
    log(f"Numbered: {numbered}")
    log(f"Skipped: {len(skip)}" + (f" ({', '.join(str(p) for p in sorted(skip))})" if skip else ""))
    log(f"Saved to: {dst}")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PDF Page Numberer")
        self.geometry("660x560")
        self.minsize(560, 500)

        ttk.Label(self, text="PDF Page Numberer", font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=14, pady=(14, 0))
        ttk.Label(self, text="Adds a page number at the top right of each page.",
                  foreground="#555").pack(anchor="w", padx=14, pady=(0, 6))

        form = ttk.Frame(self)
        form.pack(fill="x", padx=14)
        form.columnconfigure(1, weight=1)

        # Input
        ttk.Label(form, text="PDF file:").grid(row=0, column=0, sticky="w", pady=4)
        self.in_var = tk.StringVar()
        in_entry = ttk.Entry(form, textvariable=self.in_var)
        in_entry.grid(row=0, column=1, sticky="ew", padx=8)
        in_entry.focus()
        ttk.Button(form, text="Browse...", command=self.browse_in).grid(row=0, column=2)

        # Output
        ttk.Label(form, text="Save as:").grid(row=1, column=0, sticky="w", pady=4)
        self.out_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.out_var).grid(row=1, column=1, sticky="ew", padx=8)
        ttk.Button(form, text="Browse...", command=self.browse_out).grid(row=1, column=2)

        # Skip
        ttk.Label(form, text="Skip pages:").grid(row=2, column=0, sticky="w", pady=4)
        self.skip_var = tk.StringVar()
        skip_entry = ttk.Entry(form, textvariable=self.skip_var)
        skip_entry.grid(row=2, column=1, sticky="ew", padx=8)
        skip_entry.bind("<Return>", lambda e: self.run())
        ttk.Label(form, text="optional, e.g. 1, 4-6", foreground="#777").grid(row=2, column=2, sticky="w")

        # Start number
        ttk.Label(form, text="First page no.:").grid(row=3, column=0, sticky="w", pady=4)
        self.start_var = tk.StringVar(value="1")
        ttk.Entry(form, textvariable=self.start_var, width=8).grid(row=3, column=1, sticky="w", padx=8)

        # Appearance group
        look = ttk.LabelFrame(self, text="Appearance")
        look.pack(fill="x", padx=14, pady=(10, 0))
        look.columnconfigure(1, weight=1)

        ttk.Label(look, text="Font:").grid(row=0, column=0, sticky="w", padx=8, pady=6)
        self.font_var = tk.StringVar(value=DEFAULT_FONT)
        ttk.Combobox(look, textvariable=self.font_var, values=list(FONTS.keys()),
                     state="readonly", width=28).grid(row=0, column=1, sticky="w", padx=8)

        ttk.Label(look, text="Size:").grid(row=1, column=0, sticky="w", padx=8, pady=6)
        self.size_var = tk.StringVar(value=DEFAULT_SIZE)
        ttk.Entry(look, textvariable=self.size_var, width=8).grid(row=1, column=1, sticky="w", padx=8)

        ttk.Label(look, text="Right margin:").grid(row=2, column=0, sticky="w", padx=8, pady=6)
        self.mr_var = tk.StringVar(value=DEFAULT_MARGIN_RIGHT)
        ttk.Entry(look, textvariable=self.mr_var, width=8).grid(row=2, column=1, sticky="w", padx=8)

        ttk.Label(look, text="Top margin:").grid(row=3, column=0, sticky="w", padx=8, pady=6)
        self.mt_var = tk.StringVar(value=DEFAULT_MARGIN_TOP)
        ttk.Entry(look, textvariable=self.mt_var, width=8).grid(row=3, column=1, sticky="w", padx=8)

        ttk.Label(look, text="Size and margins are in points (72 points = 1 inch).",
                  foreground="#777").grid(row=4, column=0, columnspan=2, sticky="w", padx=8, pady=(0, 6))

        self.btn = ttk.Button(self, text="Add Page Numbers", command=self.run)
        self.btn.pack(anchor="e", padx=14, pady=8)

        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.log_box = tk.Text(frame, height=6, state="disabled", wrap="word",
                               font=("Consolas", 9), bg="#f7f7f7", relief="solid", borderwidth=1)
        scroll = ttk.Scrollbar(frame, command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=scroll.set)
        self.log_box.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    @staticmethod
    def clean(path):
        return path.strip().strip('"').strip("'")

    @staticmethod
    def number(value, label, minimum=0, integer=False):
        try:
            n = int(value) if integer else float(value)
        except ValueError:
            raise ValueError(f"'{label}' must be a number.")
        if n < minimum:
            raise ValueError(f"'{label}' must be at least {minimum}.")
        return n

    def browse_in(self):
        f = filedialog.askopenfilename(title="Select PDF", filetypes=[("PDF files", "*.pdf")])
        if f:
            self.in_var.set(f)
            p = Path(f)
            self.out_var.set(str(p.with_name(p.stem + "_numbered.pdf")))

    def browse_out(self):
        f = filedialog.asksaveasfilename(title="Save numbered PDF as", defaultextension=".pdf",
                                         filetypes=[("PDF files", "*.pdf")])
        if f:
            self.out_var.set(f)

    def log(self, msg):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")
        self.update_idletasks()

    def run(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

        src = self.clean(self.in_var.get())
        dst = self.clean(self.out_var.get())
        if src and not dst:
            p = Path(src)
            dst = str(p.with_name(p.stem + "_numbered.pdf"))
            self.out_var.set(dst)

        self.btn.state(["disabled"])
        try:
            if not src:
                raise ValueError("Please choose a PDF file.")
            start = self.number(self.start_var.get().strip() or "1", "First page no.", integer=True)
            size = self.number(self.size_var.get().strip(), "Size", minimum=1)
            mr = self.number(self.mr_var.get().strip(), "Right margin")
            mt = self.number(self.mt_var.get().strip(), "Top margin")
            font = FONTS[self.font_var.get()]

            self.log("Working...")
            number_pdf(src, dst, self.skip_var.get(), start, font, size, mr, mt, self.log)
            messagebox.showinfo("PDF Page Numberer", "Done!")
        except Exception as e:
            self.log(f"ERROR: {e}")
            messagebox.showerror("PDF Page Numberer", str(e))
        finally:
            self.btn.state(["!disabled"])


if __name__ == "__main__":
    App().mainloop()
