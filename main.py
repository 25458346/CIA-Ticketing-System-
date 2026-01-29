from __future__ import annotations

# Import necessary libraries for the application
import os
import threading
import tkinter as tk
from datetime import datetime
from tkinter import messagebox
from tkinter import ttk

from functions import (
    FARES_CENTS_PER_ZONE,
    ValidationError,
    append_voucher_log,
    compute_voucher,
    format_zone_label,
    load_stations_by_zone,
)


APP_TITLE = "Centrala Underground - Automated Ticketing System"


# Main Tkinter app.
# Holds shared state (selected zones, passenger counts) and swaps screens.
class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()

        self.title(APP_TITLE)
        self.geometry("900x600")
        self.minsize(820, 520)

        self._stations_csv_path = os.path.join(os.path.dirname(__file__), "stations.csv")
        self._voucher_log_path = os.path.join(os.path.dirname(__file__), "voucher_log.csv")

        # Load stations for the "Stations Board" screen.
        self.stations_by_zone = load_stations_by_zone(self._stations_csv_path)

        # Shared state across screens.
        self.start_zone = tk.IntVar(value=0)
        self.dest_zone = tk.IntVar(value=0)
        self.adult_count = tk.IntVar(value=0)
        self.child_count = tk.IntVar(value=0)
        self.senior_count = tk.IntVar(value=0)
        self.student_count = tk.IntVar(value=0)

        # Voucher object created after fare calculation.
        self.current_voucher = None

        self.container = ttk.Frame(self)
        self.container.pack(fill=tk.BOTH, expand=True)

        self.frames = {
            "stations": StationsBoardFrame(self.container, self),
            "start": ZoneSelectFrame(self.container, self, mode="start"),
            "dest": ZoneSelectFrame(self.container, self, mode="dest"),
            "passengers": PassengersFrame(self.container, self),
            "voucher": VoucherFrame(self.container, self),
        }

        for frame in self.frames.values():
            frame.grid(row=0, column=0, sticky="nsew")
        self.container.rowconfigure(0, weight=1)
        self.container.columnconfigure(0, weight=1)

        # Start at the stations board.
        self.show("stations")

    def show(self, name: str) -> None:
        # Show a screen by name.
        # If the screen has on_show(), we refresh its data first.
        frame = self.frames[name]
        if hasattr(frame, "on_show"):
            frame.on_show()
        frame.tkraise()

    def reset_session(self) -> None:
        # Clear current selections and start again.
        self.start_zone.set(0)
        self.dest_zone.set(0)
        self.adult_count.set(0)
        self.child_count.set(0)
        self.senior_count.set(0)
        self.student_count.set(0)
        self.current_voucher = None
        self.show("stations")

    def get_counts(self) -> dict:
        # Read passenger counts from Tk variables.
        return {
            "adult": int(self.adult_count.get()),
            "child": int(self.child_count.get()),
            "senior": int(self.senior_count.get()),
            "student": int(self.student_count.get()),
        }


# Screen 0: Stations Board
# Shows a table of stations per zone.
class StationsBoardFrame(ttk.Frame):
    def __init__(self, parent: ttk.Frame, app: App) -> None:
        super().__init__(parent)
        self.app = app

        header = ttk.Frame(self)
        header.pack(fill=tk.X, padx=16, pady=12)
        ttk.Label(header, text="Stations Board", font=("Segoe UI", 16, "bold")).pack(
            side=tk.LEFT
        )
        ttk.Label(
            header,
            text="Zones and stations (alphabetical)",
            font=("Segoe UI", 10),
        ).pack(side=tk.LEFT, padx=12)

        body = ttk.Frame(self)
        body.pack(fill=tk.BOTH, expand=True, padx=16, pady=8)

        self.notebook = ttk.Notebook(body)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self._zone_tables = {}
        for zone_id in sorted(self.app.stations_by_zone.keys()):
            tab = ttk.Frame(self.notebook)
            self.notebook.add(tab, text=format_zone_label(zone_id))

            table_frame = ttk.Frame(tab)
            table_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

            columns = ("station", "zone")
            tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=15)
            tree.heading("station", text="Station")
            tree.heading("zone", text="Zone")
            tree.column("station", width=450, anchor=tk.W)
            tree.column("zone", width=200, anchor=tk.W)

            yscroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=tree.yview)
            tree.configure(yscrollcommand=yscroll.set)

            tree.grid(row=0, column=0, sticky="nsew")
            yscroll.grid(row=0, column=1, sticky="ns")
            table_frame.rowconfigure(0, weight=1)
            table_frame.columnconfigure(0, weight=1)

            self._zone_tables[zone_id] = tree

        footer = ttk.Frame(self)
        footer.pack(fill=tk.X, padx=16, pady=12)
        ttk.Button(footer, text="Exit", command=self.app.destroy).pack(side=tk.RIGHT)
        ttk.Button(
            footer,
            text="Next",
            command=lambda: self.app.show("start"),
        ).pack(side=tk.RIGHT, padx=8)

    def on_show(self) -> None:
        # Refresh the tables when screen is shown.
        for zone_id, tree in self._zone_tables.items():
            for item in tree.get_children():
                tree.delete(item)
            stations = sorted(self.app.stations_by_zone.get(zone_id, []))
            for station in stations:
                tree.insert("", tk.END, values=(station, format_zone_label(zone_id)))


# Screen 1 and 2: Zone selection (start or destination)
class ZoneSelectFrame(ttk.Frame):
    def __init__(self, parent: ttk.Frame, app: App, *, mode: str) -> None:
        super().__init__(parent)
        self.app = app
        self.mode = mode

        title = "Start Zone" if mode == "start" else "Destination Zone"
        prompt = "Where are you starting?" if mode == "start" else "Where are you going?"

        header = ttk.Frame(self)
        header.pack(fill=tk.X, padx=16, pady=12)
        ttk.Label(header, text=title, font=("Segoe UI", 16, "bold")).pack(side=tk.LEFT)
        ttk.Label(header, text=prompt, font=("Segoe UI", 10)).pack(side=tk.LEFT, padx=12)

        body = ttk.Frame(self)
        body.pack(fill=tk.BOTH, expand=True, padx=16, pady=8)

        self.selected_zone = self.app.start_zone if mode == "start" else self.app.dest_zone

        buttons_frame = ttk.Frame(body)
        buttons_frame.pack(fill=tk.X, pady=12)

        for zone_id in sorted(self.app.stations_by_zone.keys()):
            ttk.Button(
                buttons_frame,
                text=format_zone_label(zone_id),
                command=lambda z=zone_id: self._set_zone(z),
                width=25,
            ).pack(side=tk.LEFT, padx=6)

        combo_frame = ttk.Frame(body)
        combo_frame.pack(fill=tk.X, pady=12)

        ttk.Label(combo_frame, text="Or select from menu:").pack(side=tk.LEFT)
        self.combo = ttk.Combobox(
            combo_frame,
            state="readonly",
            values=[format_zone_label(z) for z in sorted(self.app.stations_by_zone.keys())],
            width=30,
        )
        self.combo.pack(side=tk.LEFT, padx=10)
        self.combo.bind("<<ComboboxSelected>>", self._on_combo)

        self.zones_label = ttk.Label(body, text="Zones travelled: -", font=("Segoe UI", 11))
        self.zones_label.pack(anchor=tk.W, pady=6)

        footer = ttk.Frame(self)
        footer.pack(fill=tk.X, padx=16, pady=12)

        back_target = "stations" if mode == "start" else "start"
        next_target = "dest" if mode == "start" else "passengers"

        ttk.Button(footer, text="Back", command=lambda: self.app.show(back_target)).pack(
            side=tk.LEFT
        )
        ttk.Button(footer, text="Exit", command=self.app.destroy).pack(side=tk.RIGHT)
        self.next_btn = ttk.Button(
            footer,
            text="Next",
            command=lambda: self._go_next(next_target),
        )
        self.next_btn.pack(side=tk.RIGHT, padx=8)

    def _set_zone(self, zone_id: int) -> None:
        # Called when user clicks a zone button.
        self.selected_zone.set(zone_id)
        self._sync_combo_from_zone()
        self._refresh_zones_travelled()

    def _on_combo(self, _event=None) -> None:
        # Called when user selects zone from dropdown.
        value = self.combo.get().strip()
        try:
            zone_id = int(value.split("-", 1)[0].strip())
        except ValueError:
            return
        self.selected_zone.set(zone_id)
        self._refresh_zones_travelled()

    def _sync_combo_from_zone(self) -> None:
        # Keep dropdown in sync with the selected zone.
        zone_id = int(self.selected_zone.get())
        if zone_id <= 0:
            self.combo.set("")
            return
        self.combo.set(format_zone_label(zone_id))

    def _refresh_zones_travelled(self) -> None:
        # Show zones travelled once both zones are chosen.
        # Also enable/disable the Next button.
        start = int(self.app.start_zone.get())
        dest = int(self.app.dest_zone.get())
        if start <= 0 or dest <= 0:
            self.zones_label.configure(text="Zones travelled: -")
        else:
            zones = abs(start - dest) + 1
            self.zones_label.configure(text=f"Zones travelled: {zones}")

        if self.mode == "start":
            self.next_btn.configure(state=tk.NORMAL if int(self.app.start_zone.get()) > 0 else tk.DISABLED)
        else:
            self.next_btn.configure(state=tk.NORMAL if int(self.app.dest_zone.get()) > 0 else tk.DISABLED)

    def _go_next(self, target: str) -> None:
        # Validate selection before moving forward.
        if self.mode == "start":
            if int(self.app.start_zone.get()) <= 0:
                messagebox.showerror("Validation", "Please select a start zone.")
                return
        else:
            if int(self.app.dest_zone.get()) <= 0:
                messagebox.showerror("Validation", "Please select a destination zone.")
                return
        self.app.show(target)

    def on_show(self) -> None:
        # Update UI from stored state.
        self._sync_combo_from_zone()
        self._refresh_zones_travelled()


# Screen 3: Passenger counts
class PassengersFrame(ttk.Frame):
    def __init__(self, parent: ttk.Frame, app: App) -> None:
        super().__init__(parent)
        self.app = app

        header = ttk.Frame(self)
        header.pack(fill=tk.X, padx=16, pady=12)
        ttk.Label(header, text="Passengers", font=("Segoe UI", 16, "bold")).pack(side=tk.LEFT)
        ttk.Label(header, text="Enter counts per category", font=("Segoe UI", 10)).pack(
            side=tk.LEFT, padx=12
        )

        body = ttk.Frame(self)
        body.pack(fill=tk.BOTH, expand=True, padx=16, pady=8)

        form = ttk.Frame(body)
        form.pack(anchor=tk.NW, pady=10)

        self._rows = [
            ("Adult", self.app.adult_count),
            ("Child", self.app.child_count),
            ("Senior", self.app.senior_count),
            ("Student", self.app.student_count),
        ]

        for r, (label, var) in enumerate(self._rows):
            ttk.Label(form, text=label, width=12).grid(row=r, column=0, sticky="w", pady=6)
            sp = tk.Spinbox(
                form,
                from_=0,
                to=99,
                width=6,
                textvariable=var,
                command=self._refresh_summary,
            )
            sp.grid(row=r, column=1, sticky="w", pady=6)
            sp.bind("<KeyRelease>", lambda _e: self._refresh_summary())
            fare = FARES_CENTS_PER_ZONE[label.lower()]
            ttk.Label(form, text=f"{fare} cents/zone").grid(
                row=r, column=2, sticky="w", padx=12, pady=6
            )

        self.summary = ttk.Label(body, text="Total passengers: 0", font=("Segoe UI", 11))
        self.summary.pack(anchor=tk.W, pady=10)

        footer = ttk.Frame(self)
        footer.pack(fill=tk.X, padx=16, pady=12)
        ttk.Button(footer, text="Back", command=lambda: self.app.show("dest")).pack(
            side=tk.LEFT
        )
        ttk.Button(footer, text="Exit", command=self.app.destroy).pack(side=tk.RIGHT)
        self.generate_btn = ttk.Button(footer, text="Generate Voucher", command=self._generate)
        self.generate_btn.pack(side=tk.RIGHT, padx=8)

    def _refresh_summary(self) -> None:
        # Live total passengers.
        total = (
            int(self.app.adult_count.get())
            + int(self.app.child_count.get())
            + int(self.app.senior_count.get())
            + int(self.app.student_count.get())
        )
        self.summary.configure(text=f"Total passengers: {total}")

    def _generate(self) -> None:
        # Build voucher using core logic, then log it.
        try:
            voucher = compute_voucher(
                start_zone=int(self.app.start_zone.get()),
                dest_zone=int(self.app.dest_zone.get()),
                counts=self.app.get_counts(),
                issued_at=datetime.now(),
            )
        except ValidationError as e:
            messagebox.showerror("Validation", str(e))
            return
        except Exception:
            messagebox.showerror("Error", "Unexpected error while generating voucher.")
            return

        self.app.current_voucher = voucher
        try:
            append_voucher_log(self.app._voucher_log_path, voucher)
        except Exception:
            messagebox.showwarning(
                "Warning",
                "Voucher generated, but logging failed (voucher_log.csv was not updated).",
            )

        self.app.show("voucher")

    def on_show(self) -> None:
        # Guard: do not allow this screen if zones were not chosen.
        if int(self.app.start_zone.get()) <= 0 or int(self.app.dest_zone.get()) <= 0:
            messagebox.showerror("Validation", "Please select start and destination zones first.")
            self.app.show("dest")
            return
        self._refresh_summary()


# Screen 4: Voucher preview
class VoucherFrame(ttk.Frame):
    def __init__(self, parent: ttk.Frame, app: App) -> None:
        super().__init__(parent)
        self.app = app

        header = ttk.Frame(self)
        header.pack(fill=tk.X, padx=16, pady=12)
        ttk.Label(header, text="Travel Voucher", font=("Segoe UI", 16, "bold")).pack(
            side=tk.LEFT
        )
        self.issued_label = ttk.Label(header, text="Issued: -", font=("Segoe UI", 10))
        self.issued_label.pack(side=tk.RIGHT)

        body = ttk.Frame(self)
        body.pack(fill=tk.BOTH, expand=True, padx=16, pady=8)

        self.trip_label = ttk.Label(body, text="", font=("Segoe UI", 11))
        self.trip_label.pack(anchor=tk.W, pady=6)

        table_frame = ttk.Frame(body)
        table_frame.pack(fill=tk.BOTH, expand=True, pady=10)

        columns = ("category", "count", "fare", "zones", "total")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=10)
        self.tree.heading("category", text="Category")
        self.tree.heading("count", text="Count")
        self.tree.heading("fare", text="Fare/Zone (cents)")
        self.tree.heading("zones", text="Zones")
        self.tree.heading("total", text="Total (cents)")

        self.tree.column("category", width=160, anchor=tk.W)
        self.tree.column("count", width=80, anchor=tk.E)
        self.tree.column("fare", width=150, anchor=tk.E)
        self.tree.column("zones", width=80, anchor=tk.E)
        self.tree.column("total", width=140, anchor=tk.E)

        yscroll = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscrollcommand=yscroll.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        yscroll.grid(row=0, column=1, sticky="ns")
        table_frame.rowconfigure(0, weight=1)
        table_frame.columnconfigure(0, weight=1)

        self.totals_label = ttk.Label(body, text="", font=("Segoe UI", 11, "bold"))
        self.totals_label.pack(anchor=tk.W, pady=6)

        footer = ttk.Frame(self)
        footer.pack(fill=tk.X, padx=16, pady=12)
        ttk.Button(footer, text="Back", command=lambda: self.app.show("passengers")).pack(
            side=tk.LEFT
        )
        ttk.Button(footer, text="Exit", command=self.app.destroy).pack(side=tk.RIGHT)
        ttk.Button(footer, text="New Ticket", command=self.app.reset_session).pack(
            side=tk.RIGHT, padx=8
        )
        ttk.Button(footer, text="Save Voucher (TXT)", command=self._save_txt).pack(
            side=tk.RIGHT, padx=8
        )

    def on_show(self) -> None:
        # Fill voucher details and voucher table.
        voucher = self.app.current_voucher
        if voucher is None:
            messagebox.showerror("Error", "No voucher found. Please generate a voucher first.")
            self.app.show("passengers")
            return

        self.issued_label.configure(
            text=f"Issued: {voucher.issued_at.strftime('%Y-%m-%d %H:%M:%S')}"
        )
        self.trip_label.configure(
            text=(
                f"From {format_zone_label(voucher.start_zone)}  ->  "
                f"{format_zone_label(voucher.dest_zone)} | Zones travelled: {voucher.zones_travelled}"
            )
        )

        for item in self.tree.get_children():
            self.tree.delete(item)

        for line in voucher.lines:
            category_title = line.category.capitalize()
            self.tree.insert(
                "",
                tk.END,
                values=(
                    category_title,
                    line.count,
                    line.fare_per_zone_cents,
                    line.zones_travelled,
                    line.total_cents,
                ),
            )

        self.totals_label.configure(
            text=f"Total passengers: {voucher.total_passengers} | Total paid: {voucher.total_cents} cents"
        )

    def _save_txt(self) -> None:
        # Save voucher to a text file.
        # Uses a thread so the UI does not freeze.
        voucher = self.app.current_voucher
        if voucher is None:
            return

        target = os.path.join(
            os.path.dirname(__file__),
            f"voucher_{voucher.voucher_id}.txt",
        )

        def worker() -> None:
            try:
                with open(target, "w", encoding="utf-8") as f:
                    f.write(f"Voucher ID: {voucher.voucher_id}\n")
                    f.write(
                        f"Issued: {voucher.issued_at.strftime('%Y-%m-%d %H:%M:%S')}\n"
                    )
                    f.write(f"Start zone: {format_zone_label(voucher.start_zone)}\n")
                    f.write(f"Destination zone: {format_zone_label(voucher.dest_zone)}\n")
                    f.write(f"Zones travelled: {voucher.zones_travelled}\n\n")

                    f.write("Category\tCount\tFare/Zone\tZones\tTotal\n")
                    for line in voucher.lines:
                        f.write(
                            f"{line.category}\t{line.count}\t{line.fare_per_zone_cents}\t"
                            f"{line.zones_travelled}\t{line.total_cents}\n"
                        )
                    f.write("\n")
                    f.write(f"Total passengers: {voucher.total_passengers}\n")
                    f.write(f"Total paid: {voucher.total_cents} cents\n")
            except Exception:
                self.after(
                    0,
                    lambda: messagebox.showerror(
                        "Error", "Failed to save voucher to TXT file."
                    ),
                )
                return

            self.after(
                0,
                lambda: messagebox.showinfo(
                    "Saved", f"Voucher saved to: {os.path.basename(target)}"
                ),
            )

        threading.Thread(target=worker, daemon=True).start()


def main() -> None:
    # App entry point.
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()

