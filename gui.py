"""Tkinter graphical interface for MNG e-Familia."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from .app import ApplicationModel
from .i18n import SUPPORTED_LOCALES
from .main import APP_NAME

LANGUAGE_NAMES = {
    "fr": "Français",
    "en": "English",
    "ar": "العربية",
    "es": "Español",
    "tr": "Türkçe",
}


class MngEFamiliaWindow:
    """Main graphical window that rerenders all visible widgets on language change."""

    def __init__(self, root: tk.Tk, locale: str = "fr") -> None:
        self.root = root
        self.app = ApplicationModel(locale=locale)
        self.language_var = tk.StringVar(value=locale)
        self._build_widgets()
        self.refresh_ui()
        self.app.log_startup(self._startup_logger())

    def _startup_logger(self):
        import logging

        logger = logging.getLogger("mng_efamilia")
        if not logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s %(startup)s"))
            logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        return logger

    def _build_widgets(self) -> None:
        self.menu_bar = tk.Menu(self.root)
        self.root.config(menu=self.menu_bar)

        self.header = ttk.Label(self.root, font=("Segoe UI", 14, "bold"))
        self.header.pack(anchor="w", padx=12, pady=(12, 4))

        self.notebook = ttk.Notebook(self.root)
        self.notebook.pack(fill="both", expand=True, padx=12, pady=12)

        self.license_frame = ttk.Frame(self.notebook, padding=12)
        self.settings_frame = ttk.Frame(self.notebook, padding=12)
        self.diagnostics_frame = ttk.Frame(self.notebook, padding=12)

        self.notebook.add(self.license_frame, text="")
        self.notebook.add(self.settings_frame, text="")
        self.notebook.add(self.diagnostics_frame, text="")

        self.license_title = ttk.Label(self.license_frame, font=("Segoe UI", 12, "bold"))
        self.license_instruction = ttk.Label(self.license_frame, wraplength=620)
        self.license_integrity = ttk.Label(self.license_frame, wraplength=620)
        self.license_key_label = ttk.Label(self.license_frame)
        self.license_key_entry = ttk.Entry(self.license_frame, width=48)
        self.activate_button = ttk.Button(self.license_frame, command=self.show_license_success)
        self.cancel_button = ttk.Button(self.license_frame, command=self.root.quit)

        self.license_title.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.license_instruction.grid(row=1, column=0, columnspan=2, sticky="w", pady=4)
        self.license_integrity.grid(row=2, column=0, columnspan=2, sticky="w", pady=4)
        self.license_key_label.grid(row=3, column=0, sticky="w", pady=8)
        self.license_key_entry.grid(row=3, column=1, sticky="ew", pady=8)
        self.activate_button.grid(row=4, column=0, sticky="w", pady=8)
        self.cancel_button.grid(row=4, column=1, sticky="w", pady=8)
        self.license_frame.columnconfigure(1, weight=1)

        self.settings_title = ttk.Label(self.settings_frame, font=("Segoe UI", 12, "bold"))
        self.language_label = ttk.Label(self.settings_frame)
        self.language_combo = ttk.Combobox(
            self.settings_frame,
            textvariable=self.language_var,
            values=list(SUPPORTED_LOCALES),
            state="readonly",
            width=12,
        )
        self.language_combo.bind("<<ComboboxSelected>>", self.change_language)
        self.version_label = ttk.Label(self.settings_frame)
        self.restart_label = ttk.Label(self.settings_frame)
        self.save_button = ttk.Button(self.settings_frame, command=self.show_language_notification)

        self.settings_title.grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        self.language_label.grid(row=1, column=0, sticky="w", pady=6)
        self.language_combo.grid(row=1, column=1, sticky="w", pady=6)
        self.version_label.grid(row=2, column=0, columnspan=2, sticky="w", pady=6)
        self.restart_label.grid(row=3, column=0, columnspan=2, sticky="w", pady=6)
        self.save_button.grid(row=4, column=0, sticky="w", pady=8)

        self.diagnostics_text = tk.Text(self.diagnostics_frame, height=8, width=72, state="disabled")
        self.diagnostics_text.pack(fill="both", expand=True)

    def refresh_ui(self) -> None:
        rendered = self.app.rendered
        self.root.title(rendered["title_bar"])
        self.header.config(text=rendered["title_bar"])

        self.menu_bar.delete(0, "end")
        file_menu = tk.Menu(self.menu_bar, tearoff=0)
        file_menu.add_command(label=rendered["menus"][4], command=self.root.quit)
        self.menu_bar.add_cascade(label=rendered["menus"][0], menu=file_menu)

        license_menu = tk.Menu(self.menu_bar, tearoff=0)
        license_menu.add_command(label=rendered["license"]["activation_title"], command=self.select_license_tab)
        self.menu_bar.add_cascade(label=rendered["menus"][1], menu=license_menu)

        settings_menu = tk.Menu(self.menu_bar, tearoff=0)
        settings_menu.add_command(label=rendered["settings"]["title"], command=self.select_settings_tab)
        self.menu_bar.add_cascade(label=rendered["menus"][2], menu=settings_menu)

        help_menu = tk.Menu(self.menu_bar, tearoff=0)
        help_menu.add_command(label=rendered["about"]["title"], command=self.show_about)
        self.menu_bar.add_cascade(label=rendered["menus"][3], menu=help_menu)

        self.notebook.tab(0, text=rendered["license"]["management_title"])
        self.notebook.tab(1, text=rendered["settings"]["title"])
        self.notebook.tab(2, text=self.app.t("diagnostics.title"))

        self.license_title.config(text=rendered["license"]["activation_title"])
        self.license_instruction.config(text=rendered["license"]["fingerprint"])
        self.license_integrity.config(text=rendered["license"]["integrity"])
        self.license_key_label.config(text=rendered["license"]["key"])
        self.activate_button.config(text=rendered["license"]["activate"])
        self.cancel_button.config(text=rendered["license"]["cancel"])

        self.settings_title.config(text=rendered["settings"]["title"])
        self.language_label.config(text=rendered["settings"]["language"])
        self.version_label.config(text=rendered["settings"]["version"])
        self.restart_label.config(text=rendered["settings"]["restart"])
        self.save_button.config(text=rendered["settings"]["save"])

        diagnostic = rendered["diagnostic_report"]
        lines = [
            self.app.t("console.diagnosticVersion", version=diagnostic["version"]),
            self.app.t("console.diagnosticLanguage", locale=diagnostic["language"]),
            self.app.t("console.diagnosticOperatingSystem", os=diagnostic["operating_system"]),
        ]
        self.diagnostics_text.config(state="normal")
        self.diagnostics_text.delete("1.0", "end")
        self.diagnostics_text.insert("1.0", "\n".join(lines))
        self.diagnostics_text.config(state="disabled")

    def change_language(self, _event: object | None = None) -> None:
        self.app.change_language(self.language_var.get())
        self.refresh_ui()
        self.show_language_notification()

    def select_license_tab(self) -> None:
        self.notebook.select(self.license_frame)

    def select_settings_tab(self) -> None:
        self.notebook.select(self.settings_frame)

    def show_about(self) -> None:
        about = self.app.rendered["about"]
        messagebox.showinfo(
            about["title"],
            "\n".join(
                [
                    about["app_name"],
                    about["version"],
                    about["build_date"],
                    about["active_language"],
                    about["operating_system"],
                ]
            ),
            parent=self.root,
        )

    def show_language_notification(self) -> None:
        messagebox.showinfo(APP_NAME, self.app.rendered["notifications"][0], parent=self.root)

    def show_license_success(self) -> None:
        messagebox.showinfo(APP_NAME, self.app.rendered["license"]["success"], parent=self.root)


def main() -> int:
    root = tk.Tk()
    root.geometry("760x520")
    MngEFamiliaWindow(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
