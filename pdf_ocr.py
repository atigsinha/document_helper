import os
import sys
import glob
import time
import queue
import shutil
import threading
import subprocess
import importlib.util
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path

IS_WIN = sys.platform.startswith("win")
NO_WINDOW = subprocess.CREATE_NO_WINDOW if IS_WIN else 0

# OCRmyPDF exit codes -> plain-English hints
HINTS = {
    2: "There's a problem with the input file (corrupt or not a real PDF).",
    3: "A required program (Tesseract or Ghostscript) is missing or not found.",
    5: "Can't read or write a file. Is the output open in another program?",
    6: "These pages already contain text. Tick 'Skip pages that already have text'.",
    7: "An OCR worker crashed. Try fewer parallel jobs.",
    8: "The PDF is password-protected. Remove the password first.",
}


def add_known_tools_to_path():
    """Find Tesseract/Ghostscript in default install folders if PATH wasn't set."""
    if not IS_WIN:
        return
    folders = [r"C:\Program Files\Tesseract-OCR", r"C:\Program Files (x86)\Tesseract-OCR"]
    for pattern in (r"C:\Program Files\gs\gs*\bin", r"C:\Program Files (x86)\gs\gs*\bin"):
        folders += sorted(glob.glob(pattern), reverse=True)
    for folder in folders:
        if os.path.isdir(folder) and folder not in os.environ["PATH"]:
            os.environ["PATH"] = folder + os.pathsep + os.environ["PATH"]


def find_ghostscript():
    return shutil.which("gswin64c") or shutil.which("gswin32c") or shutil.which("gs")


def installed_languages():
    exe = shutil.which("tesseract")
    if not exe:
        return []
    try:
        r = subprocess.run([exe, "--list-langs"], capture_output=True, text=True,
                           creationflags=NO_WINDOW, timeout=20)
        out = r.stdout or r.stderr
    except Exception:
        return []
    return [l.strip() for l in out.splitlines()
            if l.strip() and " " not in l.strip() and l.strip() != "osd"]


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("PDF OCR")
        self.geometry("680x620")
        self.minsize(580, 540)

        self.proc = None
        self.running = False
        self.cancelled = False
        self.started = 0.0
        self.q = queue.Queue()
        self.src_path = ""
        self.out_path = ""
        self.languages = installed_languages()

        ttk.Label(self, text="PDF OCR", font=("Segoe UI", 16, "bold")).pack(anchor="w", padx=14, pady=(14, 0))
        ttk.Label(self, text="Makes scanned PDFs searchable by adding a hidden text layer. "
                             "The pages look exactly the same.",
                  foreground="#555").pack(anchor="w", padx=14, pady=(0, 6))

        form = ttk.Frame(self)
        form.pack(fill="x", padx=14)
        form.columnconfigure(1, weight=1)

        ttk.Label(form, text="PDF file:").grid(row=0, column=0, sticky="w", pady=4)
        self.in_var = tk.StringVar()
        in_entry = ttk.Entry(form, textvariable=self.in_var)
        in_entry.grid(row=0, column=1, sticky="ew", padx=8)
        in_entry.focus()
        ttk.Button(form, text="Browse...", command=self.browse_in).grid(row=0, column=2)

        ttk.Label(form, text="Save as:").grid(row=1, column=0, sticky="w", pady=4)
        self.out_var = tk.StringVar()
        ttk.Entry(form, textvariable=self.out_var).grid(row=1, column=1, sticky="ew", padx=8)
        ttk.Button(form, text="Browse...", command=self.browse_out).grid(row=1, column=2)

        opts = ttk.LabelFrame(self, text="Options")
        opts.pack(fill="x", padx=14, pady=(10, 0))

        ttk.Label(opts, text="Language:").grid(row=0, column=0, sticky="w", padx=8, pady=6)
        self.lang_var = tk.StringVar(value="eng")
        ttk.Combobox(opts, textvariable=self.lang_var, values=self.languages, width=18).grid(row=0, column=1, sticky="w", padx=8)
        ttk.Label(opts, text="combine with +, e.g. eng+hin", foreground="#777").grid(row=0, column=2, sticky="w")

        ttk.Label(opts, text="Parallel jobs:").grid(row=1, column=0, sticky="w", padx=8, pady=6)
        default_jobs = max(1, (os.cpu_count() or 2) // 2)
        self.jobs_var = tk.StringVar(value=str(default_jobs))
        ttk.Spinbox(opts, from_=1, to=16, textvariable=self.jobs_var, width=6).grid(row=1, column=1, sticky="w", padx=8)
        ttk.Label(opts, text="more = faster, but your PC will feel slower", foreground="#777").grid(row=1, column=2, sticky="w")

        self.skip_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opts, text="Skip pages that already have text",
                        variable=self.skip_var).grid(row=2, column=0, columnspan=3, sticky="w", padx=8, pady=2)
        self.deskew_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(opts, text="Straighten crooked scans (deskew, a bit slower)",
                        variable=self.deskew_var).grid(row=3, column=0, columnspan=3, sticky="w", padx=8, pady=(2, 8))

        btns = ttk.Frame(self)
        btns.pack(fill="x", padx=14, pady=8)
        self.start_btn = ttk.Button(btns, text="Start OCR", command=self.start)
        self.start_btn.pack(side="right")
        self.cancel_btn = ttk.Button(btns, text="Cancel", command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="right", padx=(0, 8))
        self.elapsed_var = tk.StringVar(value="")
        ttk.Label(btns, textvariable=self.elapsed_var, foreground="#555").pack(side="left")

        self.bar = ttk.Progressbar(self, mode="indeterminate")
        self.bar.pack(fill="x", padx=14)

        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True, padx=14, pady=10)
        self.log_box = tk.Text(frame, height=8, state="disabled", wrap="word",
                               font=("Consolas", 9), bg="#f7f7f7", relief="solid", borderwidth=1)
        scroll = ttk.Scrollbar(frame, command=self.log_box.yview)
        self.log_box.configure(yscrollcommand=scroll.set)
        self.log_box.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.report_environment()

    # ---------- helpers ----------
    @staticmethod
    def clean(path):
        return path.strip().strip('"').strip("'")

    def log(self, msg):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", msg + "\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")

    def report_environment(self):
        has_ocr = importlib.util.find_spec("ocrmypdf") is not None
        has_tess = shutil.which("tesseract") is not None
        has_gs = find_ghostscript() is not None
        self.log(f"ocrmypdf:  {'found' if has_ocr else 'NOT FOUND  (pip install ocrmypdf)'}")
        self.log(f"Tesseract: {'found (' + str(len(self.languages)) + ' languages)' if has_tess else 'NOT FOUND'}")
        self.log(f"Ghostscript: {'found' if has_gs else 'NOT FOUND'}")
        self.log("")

    def browse_in(self):
        f = filedialog.askopenfilename(title="Select PDF", filetypes=[("PDF files", "*.pdf")])
        if f:
            self.in_var.set(f)
            p = Path(f)
            self.out_var.set(str(p.with_name(p.stem + "_ocr.pdf")))

    def browse_out(self):
        f = filedialog.asksaveasfilename(title="Save OCR'd PDF as", defaultextension=".pdf",
                                         filetypes=[("PDF files", "*.pdf")])
        if f:
            self.out_var.set(f)

    def set_running(self, running):
        self.running = running
        self.start_btn.state(["disabled"] if running else ["!disabled"])
        self.cancel_btn.state(["!disabled"] if running else ["disabled"])
        if running:
            self.bar.start(15)
        else:
            self.bar.stop()

    # ---------- run ----------
    def build_command(self):
        src = self.clean(self.in_var.get())
        dst = self.clean(self.out_var.get())
        if not src:
            raise ValueError("Please choose a PDF file.")
        if not Path(src).is_file():
            raise ValueError(f"Input file not found:\n{src}")
        if not dst:
            dst = str(Path(src).with_name(Path(src).stem + "_ocr.pdf"))
            self.out_var.set(dst)
        if Path(src).resolve() == Path(dst).resolve():
            raise ValueError("Output file must be different from the input file.")

        lang = self.lang_var.get().strip()
        if not lang or not all(part.isalnum() or part == "_" for part in lang.replace("+", "")):
            raise ValueError("Language looks invalid. Use codes like eng or eng+hin.")
        if self.languages:
            for part in lang.split("+"):
                if part not in self.languages:
                    raise ValueError(f"Language pack '{part}' is not installed in Tesseract.")

        try:
            jobs = int(self.jobs_var.get())
            if not 1 <= jobs <= 16:
                raise ValueError
        except ValueError:
            raise ValueError("Parallel jobs must be a whole number from 1 to 16.")

        if importlib.util.find_spec("ocrmypdf") is None:
            raise ValueError("ocrmypdf isn't installed in this environment.\nRun: pip install ocrmypdf")
        if shutil.which("tesseract") is None:
            raise ValueError("Tesseract wasn't found. Install it and/or add it to PATH.")
        if find_ghostscript() is None:
            raise ValueError("Ghostscript wasn't found. Install it and/or add it to PATH.")

        cmd = [sys.executable, "-m", "ocrmypdf",
               "--output-type", "pdf", "--no-progress-bar", "-v", "1",
               "-l", lang, "-j", str(jobs)]
        if self.skip_var.get():
            cmd.append("--skip-text")
        if self.deskew_var.get():
            cmd.append("--deskew")
        cmd += [src, dst]
        return cmd, src, dst

    def start(self):
        if self.running:
            return
        self.clear_log()
        try:
            cmd, src, dst = self.build_command()
        except ValueError as e:
            self.log(f"ERROR: {e}")
            messagebox.showerror("PDF OCR", str(e))
            return

        self.src_path, self.out_path = src, dst
        self.cancelled = False
        self.started = time.time()
        self.log("Starting OCR... this can take a long time on large files.\n")

        env = dict(os.environ, PYTHONUTF8="1")
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         text=True, encoding="utf-8", errors="replace",
                                         bufsize=1, env=env, creationflags=NO_WINDOW)
        except Exception as e:
            self.log(f"ERROR: could not start OCR: {e}")
            messagebox.showerror("PDF OCR", f"Could not start OCR:\n{e}")
            return

        self.set_running(True)
        threading.Thread(target=self._reader, args=(self.proc,), daemon=True).start()
        self.after(200, self._poll)

    def _reader(self, proc):
        for line in proc.stdout:
            self.q.put(("log", line.rstrip()))
        proc.wait()
        self.q.put(("done", proc.returncode))

    def _poll(self):
        done = None
        try:
            while True:
                kind, val = self.q.get_nowait()
                if kind == "log":
                    if val:
                        self.log(val)
                else:
                    done = val
        except queue.Empty:
            pass

        if self.running:
            s = int(time.time() - self.started)
            self.elapsed_var.set(f"Elapsed: {s // 60}m {s % 60:02d}s")

        if done is not None:
            self._finish(done)
        else:
            self.after(200, self._poll)

    def _finish(self, rc):
        self.set_running(False)
        self.proc = None

        if self.cancelled:
            self.log("\nCancelled.")
            return

        if rc == 0:
            try:
                a = os.path.getsize(self.src_path) / 1e6
                b = os.path.getsize(self.out_path) / 1e6
                self.log(f"\nDone. Size: {a:.1f} MB -> {b:.1f} MB")
            except OSError:
                self.log("\nDone.")
            self.log(f"Saved to: {self.out_path}")
            messagebox.showinfo("PDF OCR", "OCR complete!")
        else:
            hint = HINTS.get(rc, "Something went wrong. See the log above for details.")
            self.log(f"\nFAILED (code {rc}): {hint}")
            messagebox.showerror("PDF OCR", f"OCR failed.\n\n{hint}")

    def cancel(self):
        if not (self.proc and self.running):
            return
        self.cancelled = True
        self.log("Cancelling...")
        try:
            if IS_WIN:  # also kills the worker processes
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(self.proc.pid)],
                               capture_output=True, creationflags=NO_WINDOW)
            else:
                self.proc.terminate()
        except Exception as e:
            self.log(f"Could not cancel cleanly: {e}")

    def on_close(self):
        if self.running:
            if not messagebox.askyesno("PDF OCR", "OCR is still running. Stop it and close?"):
                return
            self.cancel()
        self.destroy()


if __name__ == "__main__":
    add_known_tools_to_path()
    App().mainloop()
