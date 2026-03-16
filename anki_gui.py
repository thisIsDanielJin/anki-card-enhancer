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

from anki_common import (
    anki_request, get_all_decks, get_all_notes,
    ETYMOLOGY_MARKER, IMAGE_MARKER, VOICE_MARKER,
)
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
        self.geometry("750x740")
        self.minsize(600, 560)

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
        self.refresh_btn.pack(side="left", padx=(0, 4))

        self.preview_btn = ctk.CTkButton(
            deck_frame, text="Preview", width=70,
            command=self._show_preview,
        )
        self.preview_btn.pack(side="left")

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

        self.new_only_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(
            opts_frame, text="Unenhanced only",
            variable=self.new_only_var,
        ).pack(side="left", padx=(20, 0))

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

        # ── Progress bar + phase label ──────────────────────────────────
        progress_frame = ctk.CTkFrame(self, fg_color="transparent")
        progress_frame.pack(fill="x", padx=20, pady=(0, 4))

        self.phase_label = ctk.CTkLabel(
            progress_frame, text="",
            font=ctk.CTkFont(size=12),
            text_color="gray",
        )
        self.phase_label.pack(side="left", padx=(0, 8))

        self.progress_count_label = ctk.CTkLabel(
            progress_frame, text="",
            font=ctk.CTkFont(size=12),
            text_color="gray",
        )
        self.progress_count_label.pack(side="right")

        self.progress_bar = ctk.CTkProgressBar(self, height=6)
        self.progress_bar.pack(fill="x", padx=20, pady=(0, 4))
        self.progress_bar.set(0)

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
                decks = get_all_decks()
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

    # ── Preview window ──────────────────────────────────────────────────

    def _show_preview(self):
        deck = self.deck_var.get()
        if deck in ("Loading...", "Loading decks...", "No decks found", "Error connecting to Anki"):
            self._log("Please select a valid deck first.")
            return

        preview_win = ctk.CTkToplevel(self)
        preview_win.title(f"Unenhanced Cards — {deck}")
        preview_win.geometry("600x500")

        loading_label = ctk.CTkLabel(preview_win, text="Loading...", font=ctk.CTkFont(size=14))
        loading_label.pack(pady=20)

        textbox = ctk.CTkTextbox(preview_win, font=ctk.CTkFont(family="Menlo", size=12))
        textbox.pack(fill="both", expand=True, padx=16, pady=(0, 16))
        textbox.configure(state="disabled")

        def fetch():
            try:
                notes = get_all_notes(deck, log=lambda *a: None)
            except Exception as e:
                self.after(0, lambda: _show_results([], str(e)))
                return

            missing_ety = []
            missing_img = []
            missing_voice = []

            for n in notes:
                extra = n.get("fields", {}).get("Extra", {}).get("value", "")
                front = n.get("fields", {}).get("Front", {}).get("value", "").strip()
                if not front:
                    continue
                if ETYMOLOGY_MARKER not in extra:
                    missing_ety.append(front)
                if IMAGE_MARKER not in extra:
                    missing_img.append(front)
                if VOICE_MARKER not in extra:
                    missing_voice.append(front)

            self.after(0, lambda: _show_results(
                [("Etymology", missing_ety), ("Image", missing_img), ("Voice", missing_voice)]
            ))

        def _show_results(groups, error=None):
            loading_label.pack_forget()
            textbox.configure(state="normal")
            if error:
                textbox.insert("end", f"Error: {error}\n")
            else:
                for label, items in groups:
                    textbox.insert("end", f"── Missing {label} ({len(items)}) ──\n")
                    if items:
                        for item in items[:50]:
                            textbox.insert("end", f"  {item}\n")
                        if len(items) > 50:
                            textbox.insert("end", f"  ... and {len(items) - 50} more\n")
                    else:
                        textbox.insert("end", "  (all done!)\n")
                    textbox.insert("end", "\n")
            textbox.configure(state="disabled")

        threading.Thread(target=fetch, daemon=True).start()

    # ── Progress ────────────────────────────────────────────────────────

    def _update_progress(self, current, total):
        """Thread-safe progress update."""
        def _do():
            if total > 0:
                self.progress_bar.set(current / total)
                self.progress_count_label.configure(text=f"{current}/{total}")
        self.after(0, _do)

    def _set_phase(self, text):
        """Thread-safe phase label update."""
        self.after(0, lambda: self.phase_label.configure(text=text))

    def _reset_progress(self):
        """Reset progress bar and labels."""
        self.progress_bar.set(0)
        self.phase_label.configure(text="")
        self.progress_count_label.configure(text="")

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
        self._reset_progress()

        dry_run = self.dry_run_var.get()
        force = self.force_update_var.get()
        voice_name = self.voice_var.get()
        unenhanced_only = self.new_only_var.get()
        self.status_label.configure(text=f"Running {task_type}...", text_color="#3498db")

        def worker():
            results = {}
            is_all = task_type == "all"
            phase_count = 3 if is_all else 1
            phase_num = 0

            try:
                if task_type in ("etymology", "all"):
                    phase_num += 1
                    if is_all:
                        self._set_phase(f"Phase {phase_num}/{phase_count}: Etymology")
                    self.after(0, lambda: self.progress_bar.set(0))
                    result = etymology.run_etymology(
                        deck_name=deck,
                        dry_run=dry_run,
                        force_update=force,
                        unenhanced_only=unenhanced_only,
                        log_callback=self._log,
                        stop_flag=lambda: self._stop_requested,
                        progress_callback=self._update_progress,
                    )
                    results["etymology"] = result
                    self._log("")

                if self._stop_requested:
                    self.after(0, lambda: self._task_finished("Stopped", results))
                    return

                if task_type in ("images", "all"):
                    phase_num += 1
                    if is_all:
                        self._set_phase(f"Phase {phase_num}/{phase_count}: Images")
                    self.after(0, lambda: self.progress_bar.set(0))
                    result = images.run_images(
                        deck_name=deck,
                        dry_run=dry_run,
                        unenhanced_only=unenhanced_only,
                        log_callback=self._log,
                        stop_flag=lambda: self._stop_requested,
                        progress_callback=self._update_progress,
                    )
                    results["images"] = result
                    self._log("")

                if self._stop_requested:
                    self.after(0, lambda: self._task_finished("Stopped", results))
                    return

                if task_type in ("voice", "all"):
                    phase_num += 1
                    if is_all:
                        self._set_phase(f"Phase {phase_num}/{phase_count}: Voice")
                    self.after(0, lambda: self.progress_bar.set(0))
                    result = voice.run_voice(
                        deck_name=deck,
                        dry_run=dry_run,
                        voice=voice_name,
                        unenhanced_only=unenhanced_only,
                        log_callback=self._log,
                        stop_flag=lambda: self._stop_requested,
                        progress_callback=self._update_progress,
                    )
                    results["voice"] = result

                status = "Stopped" if self._stop_requested else "Done"
                self.after(0, lambda: self._task_finished(status, results))

            except Exception as e:
                self._log(f"\nFatal error: {e}")
                self.after(0, lambda: self._task_finished("Error", results))

        threading.Thread(target=worker, daemon=True).start()

    def _request_stop(self):
        self._stop_requested = True
        self._log("\n⏹ Stop requested — finishing current card...")
        self.btn_stop.configure(state="disabled", text="Stopping...")

    def _task_finished(self, status, results=None):
        self._task_running = False
        self._set_buttons_enabled(True)
        self.btn_stop.pack_forget()
        self.btn_stop.configure(state="normal", text="⏹  Stop")

        # Build summary from results
        summary_parts = []
        if results:
            if "etymology" in results:
                r = results["etymology"]
                summary_parts.append(f"etymology: {r.get('added', 0)} added")
            if "images" in results:
                r = results["images"]
                summary_parts.append(f"images: {r.get('added', 0)} added")
            if "voice" in results:
                r = results["voice"]
                summary_parts.append(f"voice: {r.get('added', 0)} added")

        color_map = {"Done": "#2ecc71", "Stopped": "#f39c12", "Error": "#e74c3c"}
        if summary_parts and status == "Done":
            summary_text = f"{status} — " + " | ".join(summary_parts)
        else:
            summary_text = f"{status} — ready for next task"

        self.status_label.configure(
            text=summary_text,
            text_color=color_map.get(status, "gray"),
        )
        self.phase_label.configure(text="")

    def _set_buttons_enabled(self, enabled):
        state = "normal" if enabled else "disabled"
        self.btn_etymology.configure(state=state)
        self.btn_images.configure(state=state)
        self.btn_voice.configure(state=state)
        self.btn_all.configure(state=state)
        self.deck_menu.configure(state=state)
        self.voice_menu.configure(state=state)
        self.refresh_btn.configure(state=state)
        self.preview_btn.configure(state=state)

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
