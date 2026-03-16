"""
Anki Card Enhancer — GUI
─────────────────────────
CustomTkinter desktop interface for the etymology and image adder scripts.
Wraps the existing CLI scripts with a visual interface.

Usage:
    python3 anki_gui.py
"""

import sys
import os
import threading
import queue
import customtkinter as ctk

# Add script directory to path so imports work when launched from anywhere
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import anki_etymology_adder as etymology
import anki_image_adder as images
import anki_voice_adder as voice

# ── Appearance ──────────────────────────────────────────────────────────────
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class AnkiEnhancerApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Anki Card Enhancer")
        self.geometry("750x680")
        self.minsize(600, 500)

        # State
        self._stop_requested = False
        self._task_running = False
        self._log_queue = queue.Queue()
        self._decks = []

        self._build_ui()
        self._poll_log_queue()
        self.after(300, self._load_decks)

    # ── UI Construction ─────────────────────────────────────────────────

    def _build_ui(self):
        # Header
        header = ctk.CTkLabel(
            self, text="Anki Card Enhancer",
            font=ctk.CTkFont(size=22, weight="bold"),
        )
        header.pack(pady=(16, 4))

        subtitle = ctk.CTkLabel(
            self, text="Etymology breakdowns, images & pronunciation",
            font=ctk.CTkFont(size=13),
            text_color="gray",
        )
        subtitle.pack(pady=(0, 12))

        # ── Deck selector row ───────────────────────────────────────────
        deck_frame = ctk.CTkFrame(self, fg_color="transparent")
        deck_frame.pack(fill="x", padx=20, pady=(0, 8))

        ctk.CTkLabel(deck_frame, text="Deck:", font=ctk.CTkFont(size=13)).pack(side="left", padx=(0, 8))

        self.deck_var = ctk.StringVar(value="Loading decks...")
        self.deck_menu = ctk.CTkOptionMenu(
            deck_frame, variable=self.deck_var,
            values=["Loading decks..."],
            width=400,
        )
        self.deck_menu.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.refresh_btn = ctk.CTkButton(
            deck_frame, text="↻", width=36,
            command=self._load_decks,
        )
        self.refresh_btn.pack(side="left")

        # ── Options row ─────────────────────────────────────────────────
        opts_frame = ctk.CTkFrame(self, fg_color="transparent")
        opts_frame.pack(fill="x", padx=20, pady=(0, 8))

        self.dry_run_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(
            opts_frame, text="Dry run (preview only)",
            variable=self.dry_run_var,
        ).pack(side="left", padx=(0, 20))

        self.force_update_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            opts_frame, text="Force update existing",
            variable=self.force_update_var,
        ).pack(side="left")

        # ── Voice selector row ───────────────────────────────────────────
        voice_frame = ctk.CTkFrame(self, fg_color="transparent")
        voice_frame.pack(fill="x", padx=20, pady=(0, 8))

        ctk.CTkLabel(voice_frame, text="Voice:", font=ctk.CTkFont(size=13)).pack(side="left", padx=(0, 8))

        self.voice_var = ctk.StringVar(value="SunHi")
        self.voice_menu = ctk.CTkOptionMenu(
            voice_frame, variable=self.voice_var,
            values=list(voice.KOREAN_VOICES.keys()),
            width=200,
        )
        self.voice_menu.pack(side="left", padx=(0, 8))

        ctk.CTkLabel(
            voice_frame, text="(Korean TTS voice for pronunciation)",
            font=ctk.CTkFont(size=11), text_color="gray",
        ).pack(side="left")

        # ── Action buttons ──────────────────────────────────────────────
        btn_frame = ctk.CTkFrame(self, fg_color="transparent")
        btn_frame.pack(fill="x", padx=20, pady=(0, 8))

        self.btn_etymology = ctk.CTkButton(
            btn_frame, text="Add Etymology",
            command=lambda: self._start_task("etymology"),
        )
        self.btn_etymology.pack(side="left", padx=(0, 8), expand=True, fill="x")

        self.btn_images = ctk.CTkButton(
            btn_frame, text="Add Images",
            command=lambda: self._start_task("images"),
        )
        self.btn_images.pack(side="left", padx=(0, 8), expand=True, fill="x")

        self.btn_voice = ctk.CTkButton(
            btn_frame, text="Add Voice",
            command=lambda: self._start_task("voice"),
        )
        self.btn_voice.pack(side="left", padx=(0, 8), expand=True, fill="x")

        self.btn_all = ctk.CTkButton(
            btn_frame, text="Add All",
            command=lambda: self._start_task("all"),
        )
        self.btn_all.pack(side="left", expand=True, fill="x")

        # ── Stop button (hidden when idle) ──────────────────────────────
        self.btn_stop = ctk.CTkButton(
            self, text="⏹  Stop", fg_color="#c0392b", hover_color="#e74c3c",
            command=self._request_stop,
        )
        # Not packed yet — shown only when running

        # ── Log output ──────────────────────────────────────────────────
        self.log_box = ctk.CTkTextbox(self, font=ctk.CTkFont(family="Menlo", size=12))
        self.log_box.pack(fill="both", expand=True, padx=20, pady=(4, 8))
        self.log_box.configure(state="disabled")

        # ── Status bar ──────────────────────────────────────────────────
        self.status_label = ctk.CTkLabel(
            self, text="Ready — select a deck and run",
            font=ctk.CTkFont(size=12),
            text_color="gray",
        )
        self.status_label.pack(pady=(0, 10))

    # ── Deck loading ────────────────────────────────────────────────────

    def _load_decks(self):
        self.deck_var.set("Loading...")
        self.refresh_btn.configure(state="disabled")

        def fetch():
            try:
                decks = images.get_all_decks()
                self.after(0, lambda: self._populate_decks(decks))
            except Exception as e:
                err = str(e)
                self.after(0, lambda: self._populate_decks([], error=err))

        threading.Thread(target=fetch, daemon=True).start()

    def _populate_decks(self, decks, error=None):
        self.refresh_btn.configure(state="normal")
        if error:
            self.deck_menu.configure(values=["Error connecting to Anki"])
            self.deck_var.set("Error connecting to Anki")
            self._log(f"Failed to load decks: {error}")
            self._log("Make sure Anki is running with AnkiConnect installed.")
            return

        self._decks = decks
        if not decks:
            self.deck_menu.configure(values=["No decks found"])
            self.deck_var.set("No decks found")
            return

        self.deck_menu.configure(values=decks)
        self.deck_var.set(decks[0])

    # ── Task execution ──────────────────────────────────────────────────

    def _start_task(self, task_type):
        if self._task_running:
            return

        deck = self.deck_var.get()
        if deck in ("Loading...", "Loading decks...", "No decks found", "Error connecting to Anki"):
            self._log("Please select a valid deck first.")
            return

        self._stop_requested = False
        self._task_running = True
        self._set_buttons_enabled(False)
        self.btn_stop.pack(fill="x", padx=20, pady=(0, 4))
        self._clear_log()

        dry_run = self.dry_run_var.get()
        force = self.force_update_var.get()
        voice_name = self.voice_var.get()
        self.status_label.configure(text=f"Running {task_type}...", text_color="#3498db")

        def worker():
            try:
                if task_type in ("etymology", "all"):
                    result = etymology.run_etymology(
                        deck_name=deck,
                        dry_run=dry_run,
                        force_update=force,
                        log_callback=self._log,
                        stop_flag=lambda: self._stop_requested,
                    )
                    self._log("")

                if self._stop_requested:
                    self.after(0, lambda: self._task_finished("Stopped"))
                    return

                if task_type in ("images", "all"):
                    result = images.run_images(
                        deck_name=deck,
                        dry_run=dry_run,
                        log_callback=self._log,
                        stop_flag=lambda: self._stop_requested,
                    )
                    self._log("")

                if self._stop_requested:
                    self.after(0, lambda: self._task_finished("Stopped"))
                    return

                if task_type in ("voice", "all"):
                    result = voice.run_voice(
                        deck_name=deck,
                        dry_run=dry_run,
                        voice=voice_name,
                        log_callback=self._log,
                        stop_flag=lambda: self._stop_requested,
                    )

                status = "Stopped" if self._stop_requested else "Done"
                self.after(0, lambda: self._task_finished(status))

            except Exception as e:
                self._log(f"\nFatal error: {e}")
                self.after(0, lambda: self._task_finished("Error"))

        threading.Thread(target=worker, daemon=True).start()

    def _request_stop(self):
        self._stop_requested = True
        self._log("\n⏹ Stop requested — finishing current card...")
        self.btn_stop.configure(state="disabled", text="Stopping...")

    def _task_finished(self, status):
        self._task_running = False
        self._set_buttons_enabled(True)
        self.btn_stop.pack_forget()
        self.btn_stop.configure(state="normal", text="⏹  Stop")

        color_map = {"Done": "#2ecc71", "Stopped": "#f39c12", "Error": "#e74c3c"}
        self.status_label.configure(
            text=f"{status} — ready for next task",
            text_color=color_map.get(status, "gray"),
        )

    def _set_buttons_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        self.btn_etymology.configure(state=state)
        self.btn_images.configure(state=state)
        self.btn_voice.configure(state=state)
        self.btn_all.configure(state=state)
        self.deck_menu.configure(state=state)
        self.voice_menu.configure(state=state)
        self.refresh_btn.configure(state=state)

    # ── Log output ──────────────────────────────────────────────────────

    def _log(self, text):
        """Thread-safe logging — enqueues text for the GUI thread to display."""
        self._log_queue.put(text)

    def _poll_log_queue(self):
        """Drain the log queue onto the textbox (runs on GUI thread)."""
        while True:
            try:
                text = self._log_queue.get_nowait()
            except queue.Empty:
                break
            self.log_box.configure(state="normal")
            self.log_box.insert("end", text + "\n")
            self.log_box.see("end")
            self.log_box.configure(state="disabled")

        self.after(50, self._poll_log_queue)

    def _clear_log(self):
        self.log_box.configure(state="normal")
        self.log_box.delete("1.0", "end")
        self.log_box.configure(state="disabled")


if __name__ == "__main__":
    app = AnkiEnhancerApp()
    app.mainloop()
