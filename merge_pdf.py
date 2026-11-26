import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path
from pypdf import PdfReader, PdfWriter


def order_key(path):
    first = path.name.split(" ")[0]
    return int(first) if first.isdigit() else None


def merge_folder(folder, log):
    folder = Path(folder.strip().strip('"').strip("'")).expanduser()
    if not folder.is_dir():
        raise ValueError(f"Not a valid folder:\n{folder}")

    output = folder / "merged.pdf"

    numbered, skipped = [], []
    for p in folder.iterdir():
        if p.suffix.lower() != ".pdf" or p.name.lower() == "merged.pdf":
            continue
        key = order_key(p)
        (numbered if key is not None else skipped).append((key, p))

    if not numbered:
        raise ValueError("No PDFs with a numeric prefix found in this folder.")

    numbered.sort(key=lambda x: (x[0], x[1].name))

    seen = {}
    for key, p in numbered:
        seen.setdefault(key, []).append(p.name)
    for key, names in seen.items():
        if len(names) > 1:
            log(f"WARNING: number {key} used by {len(names)} files")

    for _, p in skipped:
        log(f"Skipped (no number): {p.name}")

    writer = PdfWriter()
    for _, p in numbered:
        reader = PdfReader(p)
        start = len(writer.pages)
        for page in reader.pages:
            writer.add_page(page)
        writer.add_outline_item(p.stem, start)
        log(f"Added: {p.name} ({len(reader.pages)} pages)")

    with open(output, "wb") as f:
        writer.write(f)

    log(f"\nDone: {len(writer.pages)} pages")
    log(f"Saved to: {output}")
    return output


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PDF Merger")
        self.geometry("620x420")
        self.minsize(520, 340)

        pad = {"padx": 14, "pady": 6}

        ttk.Label(self, text="PDF Merger", font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=14, pady=(14, 0))
        ttk.Label(self, text="Merges PDFs in a folder in order of the number at the start of each filename.",
                  foreground="#555").pack(anchor="w", padx=14)

        row = ttk.Frame(self)
        row.pack(fill="x", **pad)
        ttk.Label(row, text="Folder path:").pack(side="left")
        self.path_var = tk.StringVar()
        entry = ttk.Entry(row, textvariable=self.path_var)
        entry.pack(side="left", fill="x", expand=True, padx=8)
        entry.focus()
        entry.bind("<Return>", lambda e: self.run())
        ttk.Button(row, text="Browse...", command=self.browse).pack(side="left")

        self.merge_btn = ttk.Button(self, text="Merge", command=self.run)
        self.merge_btn.pack(anchor="e", padx=14, pady=4)

        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.log_box = tk.Text(frame, height=10, state="disabled", wrap="word",
                               font=("Consolas", 9), bg="#f7f7f7", relief="solid", borderwidth=1)
        scroll = ttk.Scrollbar(frame, command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=scroll.set)
        self.log_box.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

    def browse(self):
        folder = filedialog.askdirectory(title="Select folder with PDFs")
        if folder:
            self.path_var.set(folder)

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
        self.merge_btn.state(["disabled"])
        try:
            merge_folder(self.path_var.get(), self.log)
            messagebox.showinfo("PDF Merger", "Merge complete!")
        except Exception as e:
            self.log(f"ERROR: {e}")
            messagebox.showerror("PDF Merger", str(e))
        finally:
            self.merge_btn.state(["!disabled"])


if __name__ == "__main__":
    App().mainloop()
