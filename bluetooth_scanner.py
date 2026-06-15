"""
Bluetooth Device Scanner
Features:
1. Check if the computer's Bluetooth service is enabled
2. Real-time scanning of nearby BLE devices
3. Display device name, MAC address, signal strength (RSSI)
"""

__version__ = "1.2.1"
__app_name__ = "Bluetooth Device Scanner"

import asyncio
import threading
import customtkinter as ctk
from tkinter import ttk, messagebox
from datetime import datetime

try:
    from bleak import BleakScanner
    from bleak.exc import BleakError
except ImportError:
    import sys
    print("Please install the bleak library first: pip install bleak")
    sys.exit(1)

# Appearance
ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")


class BluetoothScannerApp:
    def __init__(self):
        self.root = ctk.CTk()
        self.root.title(f"{__app_name__} v{__version__}")
        self.root.geometry("820x600")
        self.root.minsize(700, 500)

        # Set window icon
        import os
        import sys
        if getattr(sys, 'frozen', False):
            # Running as exe - icon is embedded by PyInstaller
            base_path = sys._MEIPASS
        else:
            base_path = os.path.dirname(os.path.abspath(__file__))
        icon_path = os.path.join(base_path, "app_icon.ico")
        if os.path.exists(icon_path):
            self.root.iconbitmap(icon_path)
        else:
            # Try the source directory ico
            alt_icon = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app_icon.ico")
            if os.path.exists(alt_icon):
                self.root.iconbitmap(alt_icon)

        self.scanning = False
        self.scan_thread = None
        self.devices_data = {}  # address -> device info

        self._build_ui()
        # Auto-check Bluetooth status on startup
        self.root.after(500, self.check_bluetooth_status)

    def _build_ui(self):
        """Build the UI"""
        # Configure grid
        self.root.grid_columnconfigure(0, weight=1)
        self.root.grid_rowconfigure(2, weight=1)

        # --- Top status frame ---
        status_frame = ctk.CTkFrame(self.root, corner_radius=10)
        status_frame.grid(row=0, column=0, padx=15, pady=(15, 5), sticky="ew")
        status_frame.grid_columnconfigure(1, weight=1)

        status_icon = ctk.CTkLabel(status_frame, text="📡", font=ctk.CTkFont(size=24))
        status_icon.grid(row=0, column=0, padx=(15, 10), pady=15)

        self.status_label = ctk.CTkLabel(
            status_frame,
            text="Checking Bluetooth status...",
            font=ctk.CTkFont(size=13),
            text_color="orange"
        )
        self.status_label.grid(row=0, column=1, padx=5, pady=15, sticky="w")

        self.check_btn = ctk.CTkButton(
            status_frame, text="Re-check", width=100,
            command=self.check_bluetooth_status,
            fg_color="#555555", hover_color="#666666"
        )
        self.check_btn.grid(row=0, column=2, padx=15, pady=15)

        # --- Control frame ---
        control_frame = ctk.CTkFrame(self.root, corner_radius=10)
        control_frame.grid(row=1, column=0, padx=15, pady=5, sticky="ew")
        control_frame.grid_columnconfigure(2, weight=1)

        self.scan_btn = ctk.CTkButton(
            control_frame, text="▶  Start Scan", width=140,
            command=self.toggle_scan,
            state="disabled",
            font=ctk.CTkFont(size=13, weight="bold")
        )
        self.scan_btn.grid(row=0, column=0, padx=(15, 10), pady=12)

        self.clear_btn = ctk.CTkButton(
            control_frame, text="🗑  Clear", width=100,
            command=self.clear_devices,
            fg_color="#555555", hover_color="#666666"
        )
        self.clear_btn.grid(row=0, column=1, padx=5, pady=12)

        self.scan_status_label = ctk.CTkLabel(
            control_frame, text="",
            font=ctk.CTkFont(size=12)
        )
        self.scan_status_label.grid(row=0, column=2, padx=10, pady=12)

        self.device_count_label = ctk.CTkLabel(
            control_frame, text="Devices: 0",
            font=ctk.CTkFont(size=13, weight="bold")
        )
        self.device_count_label.grid(row=0, column=3, padx=15, pady=12)

        # --- Device list frame ---
        list_frame = ctk.CTkFrame(self.root, corner_radius=10)
        list_frame.grid(row=2, column=0, padx=15, pady=5, sticky="nsew")
        list_frame.grid_columnconfigure(0, weight=1)
        list_frame.grid_rowconfigure(1, weight=1)

        list_title = ctk.CTkLabel(
            list_frame, text="Discovered Devices",
            font=ctk.CTkFont(size=14, weight="bold")
        )
        list_title.grid(row=0, column=0, padx=15, pady=(12, 5), sticky="w")

        # Treeview with custom style
        tree_container = ctk.CTkFrame(list_frame, fg_color="transparent")
        tree_container.grid(row=1, column=0, padx=10, pady=(0, 10), sticky="nsew")
        tree_container.grid_columnconfigure(0, weight=1)
        tree_container.grid_rowconfigure(0, weight=1)

        # Style the treeview to match dark theme
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("Custom.Treeview",
                        background="#2b2b2b",
                        foreground="#ffffff",
                        fieldbackground="#2b2b2b",
                        rowheight=36,
                        font=("Segoe UI", 13))
        style.configure("Custom.Treeview.Heading",
                        background="#3d3d3d",
                        foreground="#ffffff",
                        font=("Segoe UI", 13, "bold"),
                        relief="flat")
        style.map("Custom.Treeview",
                  background=[("selected", "#1f6aa5")],
                  foreground=[("selected", "#ffffff")])
        style.map("Custom.Treeview.Heading",
                  background=[("active", "#4a4a4a")])

        columns = ("name", "address", "rssi", "last_seen")
        self.tree = ttk.Treeview(
            tree_container, columns=columns,
            show="headings", selectmode="browse",
            style="Custom.Treeview"
        )

        self.tree.heading("name", text="Device Name", anchor="w")
        self.tree.heading("address", text="MAC Address", anchor="w")
        self.tree.heading("rssi", text="Signal (dBm)", anchor="center")
        self.tree.heading("last_seen", text="Last Seen", anchor="center")

        self.tree.column("name", width=220, minwidth=120)
        self.tree.column("address", width=180, minwidth=150)
        self.tree.column("rssi", width=120, minwidth=100, anchor="center")
        self.tree.column("last_seen", width=140, minwidth=120, anchor="center")

        scrollbar = ctk.CTkScrollbar(tree_container, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scrollbar.set)

        self.tree.grid(row=0, column=0, sticky="nsew")
        scrollbar.grid(row=0, column=1, sticky="ns")

        # --- Bottom info ---
        info_frame = ctk.CTkFrame(self.root, corner_radius=10, height=35)
        info_frame.grid(row=3, column=0, padx=15, pady=(5, 15), sticky="ew")
        info_frame.grid_columnconfigure(0, weight=1)

        info_text = "ℹ️  Only BLE devices are discovered  |  Scanning does not affect other Bluetooth applications"
        ctk.CTkLabel(
            info_frame, text=info_text,
            font=ctk.CTkFont(size=11),
            text_color="#888888"
        ).grid(row=0, column=0, padx=15, pady=8, sticky="w")

        ctk.CTkLabel(
            info_frame, text=f"v{__version__}",
            font=ctk.CTkFont(size=11),
            text_color="#888888"
        ).grid(row=0, column=1, padx=15, pady=8, sticky="e")

    def check_bluetooth_status(self):
        """Check if the Bluetooth adapter is available"""
        self.status_label.configure(text="Checking Bluetooth status...", text_color="orange")
        self.check_btn.configure(state="disabled")
        thread = threading.Thread(target=self._check_bluetooth_async, daemon=True)
        thread.start()

    def _check_bluetooth_async(self):
        """Check Bluetooth in a background thread"""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            devices = loop.run_until_complete(BleakScanner.discover(timeout=3.0, return_adv=True))
            count = len(devices)
            self.root.after(0, self._on_bluetooth_available, count)
        except Exception as e:
            self.root.after(0, lambda err=str(e): self._on_bluetooth_error(err))
        finally:
            loop.close()

    def _on_bluetooth_available(self, device_count):
        """Callback when Bluetooth is available"""
        self.status_label.configure(
            text=f"✓  Bluetooth adapter is working (quick scan found {device_count} devices)",
            text_color="#4CAF50"
        )
        self.check_btn.configure(state="normal")
        self.scan_btn.configure(state="normal")

    def _on_bluetooth_error(self, error_msg):
        """Callback when Bluetooth is unavailable"""
        self.status_label.configure(
            text=f"✗  Bluetooth unavailable: {error_msg}",
            text_color="#F44336"
        )
        self.check_btn.configure(state="normal")
        self.scan_btn.configure(state="disabled")
        messagebox.showwarning(
            "Bluetooth Not Enabled",
            "Bluetooth is not enabled or unavailable!\n\n"
            "Please enable Bluetooth:\n"
            "1. Click the system tray → Turn on Bluetooth\n"
            "2. Or go to Settings → Bluetooth & devices → Turn on Bluetooth\n\n"
            "After enabling, click the \"Re-check\" button."
        )

    def toggle_scan(self):
        """Toggle scanning state"""
        if self.scanning:
            self.stop_scan()
        else:
            self.start_scan()

    def start_scan(self):
        """Start continuous scanning"""
        self.scanning = True
        self.scan_btn.configure(text="⏹  Stop Scan", fg_color="#d32f2f", hover_color="#b71c1c")
        self.scan_status_label.configure(text="● Scanning...", text_color="#4CAF50")
        self.scan_thread = threading.Thread(target=self._scan_loop, daemon=True)
        self.scan_thread.start()

    def stop_scan(self):
        """Stop scanning"""
        self.scanning = False
        self.scan_btn.configure(text="▶  Start Scan", fg_color="#1f6aa5", hover_color="#144870")
        self.scan_status_label.configure(text="⏸ Stopped", text_color="#888888")

    def _scan_loop(self):
        """Scan loop (background thread)"""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        try:
            while self.scanning:
                try:
                    results = loop.run_until_complete(
                        BleakScanner.discover(timeout=4.0, return_adv=True)
                    )
                    if self.scanning:
                        parsed = []
                        for address, (device, adv_data) in results.items():
                            name = device.name or adv_data.local_name or "(Unknown Device)"
                            rssi = adv_data.rssi if adv_data.rssi is not None else "N/A"
                            parsed.append({"name": name, "address": address, "rssi": rssi})
                        self.root.after(0, lambda p=parsed: self._update_device_list(p))
                except Exception as e:
                    if self.scanning:
                        err_msg = f"{type(e).__name__}: {e}"
                        self.root.after(0, lambda err=err_msg: self._on_scan_error(err))
                    break
        finally:
            loop.close()

    def _update_device_list(self, parsed_devices):
        """Update device list (main thread)"""
        now = datetime.now().strftime("%H:%M:%S")

        for dev in parsed_devices:
            self.devices_data[dev["address"]] = {
                "name": dev["name"],
                "address": dev["address"],
                "rssi": dev["rssi"],
                "last_seen": now,
            }

        self._refresh_treeview()

    def _refresh_treeview(self):
        """Refresh device list display"""
        selected = self.tree.selection()
        selected_addr = None
        if selected:
            item = self.tree.item(selected[0])
            selected_addr = item["values"][1] if item["values"] else None

        for item in self.tree.get_children():
            self.tree.delete(item)

        sorted_devices = sorted(
            self.devices_data.values(),
            key=lambda d: d["rssi"] if isinstance(d["rssi"], int) else -999,
            reverse=True,
        )

        for dev in sorted_devices:
            rssi_val = dev["rssi"]
            if isinstance(rssi_val, int):
                # Add signal indicator
                if rssi_val > -50:
                    signal = "████"
                elif rssi_val > -60:
                    signal = "███░"
                elif rssi_val > -70:
                    signal = "██░░"
                elif rssi_val > -80:
                    signal = "█░░░"
                else:
                    signal = "░░░░"
                rssi_display = f"{signal}  {rssi_val} dBm"
            else:
                rssi_display = str(rssi_val)

            item_id = self.tree.insert(
                "", "end",
                values=(dev["name"], dev["address"], rssi_display, dev["last_seen"])
            )
            if dev["address"] == selected_addr:
                self.tree.selection_set(item_id)

        self.device_count_label.configure(text=f"Devices: {len(self.devices_data)}")

    def _on_scan_error(self, error_msg):
        """Scan error handler"""
        self.scanning = False
        self.scan_btn.configure(text="▶  Start Scan", fg_color="#1f6aa5", hover_color="#144870")
        self.scan_status_label.configure(text="⚠ Error", text_color="#F44336")
        messagebox.showerror("Scan Error", f"Error during scanning:\n{error_msg}")

    def clear_devices(self):
        """Clear device list"""
        self.devices_data.clear()
        for item in self.tree.get_children():
            self.tree.delete(item)
        self.device_count_label.configure(text="Devices: 0")

    def run(self):
        """Start the application"""
        self.root.protocol("WM_DELETE_WINDOW", self._on_closing)
        self.root.mainloop()

    def _on_closing(self):
        """Handle window close"""
        self.scanning = False
        self.root.destroy()


def main():
    app = BluetoothScannerApp()
    app.run()


if __name__ == "__main__":
    main()
