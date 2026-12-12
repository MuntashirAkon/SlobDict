# SPDX-License-Identifier: AGPL-3.0-or-later

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Pango", "1.0")

from gi.repository import Gtk, Adw, GLib, Pango
from typing import Dict, Any, Optional
import threading
import re
from functools import lru_cache
from urllib.parse import urlparse
from gettext import ngettext
from icu import Locale
from ..backend.slob_client import SlobClient
from ..utils.i18n import _


@lru_cache(maxsize=None)
def _language_display_name(language_code: str) -> str:
    """Return the language's localized name, falling back to its code."""
    if not language_code:
        return ""
    try:
        language = Locale.forLanguageTag(language_code.replace("_", "-"))
        return language.getDisplayLanguage(Locale.getDefault()) or language_code
    except Exception:
        return language_code


class DictionariesDialog(Adw.Window):
    """Dialog for managing dictionaries."""

    def __init__(self, parent, slob_client: SlobClient) -> None:
        """Initialize dictionaries dialog."""
        super().__init__()
        self.set_transient_for(parent)
        self.set_modal(True)
        self.set_default_size(700, 500)
        self.set_title(_("Dictionaries"))
        
        self.slob_client = slob_client
        self.dict_manager = slob_client.dict_manager
        self.catalog_manager = slob_client.catalog_manager
        self.search_query = ""
        
        # Main box
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.set_content(main_box)

        # Header bar
        header_bar = Adw.HeaderBar()
        header_bar.set_css_classes(["flat", "base-background"])
        main_box.append(header_bar)
        
        # Add button (left)
        add_button = Gtk.Button()
        add_button.set_icon_name("list-add-symbolic")
        add_button.set_tooltip_text(_("Add dictionary"))
        add_button.connect("clicked", self._on_add_clicked)
        header_bar.pack_start(add_button)

        # Title (center)
        title_label = Adw.WindowTitle(title=_("Dictionaries"), subtitle=None)
        header_bar.set_title_widget(title_label)

        # Catalogs button (right)
        catalogs_button = Gtk.Button()
        catalogs_button.set_icon_name("view-list-symbolic")
        catalogs_button.set_tooltip_text(_("Manage catalogs"))
        catalogs_button.connect("clicked", self._on_catalogs_clicked)
        header_bar.pack_end(catalogs_button)

        self.search_entry = Gtk.SearchEntry()
        self.search_entry.set_placeholder_text(_("Search dictionaries"))
        self.search_entry.set_margin_top(8)
        self.search_entry.set_margin_bottom(8)
        self.search_entry.set_margin_start(12)
        self.search_entry.set_margin_end(12)
        self.search_entry.connect("search-changed", self._on_dictionary_search_changed)
        main_box.append(self.search_entry)
        
        # Scrollable list
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        main_box.append(scrolled)
        
        # List box
        self.list_box = Gtk.ListBox()
        self.list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        scrolled.set_child(self.list_box)
        
        # Empty state
        self.empty_label = Gtk.Label()
        self.empty_label.set_markup(_("<b>No dictionaries</b>\n\nClick \"+\" to import one."))
        self.empty_label.set_justify(Gtk.Justification.CENTER)
        self.empty_label.set_margin_top(40)
        self.empty_label.set_selectable(False)
        
        # Load dictionaries
        self._refresh_list()
        threading.Thread(target=self._load_catalogs_in_background, daemon=True).start()

    def _load_catalogs_in_background(self) -> None:
        self.catalog_manager.load_configured_catalogs()
        GLib.idle_add(self._refresh_list)

    def _refresh_list(self) -> None:
        """Refresh the dictionary list."""
        # Clear existing items
        while True:
            child = self.list_box.get_first_child()
            if child is None:
                break
            self.list_box.remove(child)
        
        dictionaries = self.dict_manager.get_dictionaries()
        
        installed_keys = set()
        for dict_info in dictionaries:
            if dict_info.get('catalog_source') and dict_info.get('catalog_dictionary_id'):
                installed_keys.add((dict_info['catalog_source'], dict_info['catalog_dictionary_id']))

        has_catalog_entries = any(
            (catalog.source, item.id) not in installed_keys
            for catalog in self.catalog_manager.get_all_catalogs()
            for item in catalog.dictionaries
        )
        if not dictionaries and not has_catalog_entries and not self.search_query:
            empty_row = Gtk.ListBoxRow()
            empty_row.set_selectable(False)
            empty_row.set_activatable(False)
            empty_row.set_child(self.empty_label)
            self.list_box.append(empty_row)
        else:
            rows = []
            for dict_info in dictionaries:
                language = dict_info.get("catalog_lang") or dict_info.get("lang") or ""
                if not self._matches_dictionary_search(
                    self.search_query,
                    dict_info.get("label", ""),
                    language,
                    _language_display_name(language),
                    dict_info.get("catalog_category", ""),
                    dict_info.get("catalog_source", ""),
                    dict_info.get("catalog_url", ""),
                ):
                    continue
                rows.append((True, language, dict_info.get("label", ""), dict_info))
            for catalog in self.catalog_manager.get_all_catalogs():
                for item in catalog.dictionaries:
                    if (catalog.source, item.id) not in installed_keys:
                        if not self._matches_dictionary_search(
                            self.search_query,
                            item.name,
                            item.lang,
                            _language_display_name(item.lang),
                            item.category or "",
                            catalog.source,
                            item.id,
                        ):
                            continue
                        rows.append((False, item.lang, item.name, (catalog.source, item)))

            rows.sort(key=lambda item: (
                not item[0],
                not bool(item[1]),
                item[1].casefold(),
                item[2].casefold(),
            ))
            for downloaded, _language, _name, payload in rows:
                row = self._create_dict_row(payload) if downloaded else self._create_catalog_row(*payload)
                self.list_box.append(row)
            if not rows:
                empty_label = Gtk.Label(label=_("No dictionaries found"))
                empty_label.set_halign(Gtk.Align.CENTER)
                empty_label.set_valign(Gtk.Align.CENTER)
                empty_label.set_margin_top(24)
                empty_label.set_margin_bottom(24)
                empty_label.set_selectable(False)
                empty_row = Gtk.ListBoxRow()
                empty_row.set_selectable(False)
                empty_row.set_activatable(False)
                empty_row.set_child(empty_label)
                self.list_box.append(empty_row)

    def _on_dictionary_search_changed(self, search_entry: Gtk.SearchEntry) -> None:
        self.search_query = search_entry.get_text().strip().casefold()
        self._refresh_list()

    @staticmethod
    def _matches_dictionary_search(query: str, *values: str) -> bool:
        if not query:
            return True
        searchable_text = " ".join(str(value) for value in values if value).casefold()
        return query in searchable_text

    def _create_catalog_row(self, source: str, dictionary) -> Adw.ActionRow:
        """Create a clickable row for an available catalog entry."""
        subtitle_text = " · ".join(
            value for value in (
                _language_display_name(dictionary.lang),
                dictionary.category,
                GLib.format_size(dictionary.size) if dictionary.size is not None else "",
                self._catalog_source_display(source),
            ) if value
        )
        row = Adw.ActionRow()
        row.set_use_markup(False)
        row.set_title(dictionary.name)
        row.set_subtitle(subtitle_text)
        row.set_activatable(True)
        row.connect("activated", self._on_catalog_row_activated, source, dictionary)
        switch = Gtk.Switch()
        switch.set_valign(Gtk.Align.CENTER)
        switch.set_tooltip_text(_("Download and enable this dictionary"))
        switch.connect("notify::active", self._on_catalog_switch_toggled, source, dictionary.id)
        row.add_suffix(switch)
        return row

    def _create_dict_row(self, dict_info: Dict[str, Any]) -> Adw.ActionRow:
        """Create a clickable row for an installed dictionary."""
        item_count = dict_info.get('blob_count', -1)
        count_text = ngettext("%d item", "%d items", item_count) % item_count if item_count >= 0 else _("Items unknown")
        language = _language_display_name(
            dict_info.get("catalog_lang") or dict_info.get("lang") or ""
        )
        size = dict_info.get("catalog_size")
        update_entry = self._catalog_update_for(dict_info)
        subtitle = " · ".join(value for value in (
            count_text,
            language,
            dict_info.get("catalog_category", ""),
            GLib.format_size(size) if size is not None else "",
            self._catalog_source_display(dict_info.get("catalog_source", "")),
            _("Update available") if update_entry else "",
        ) if value)
        row = Adw.ActionRow()
        row.set_use_markup(False)
        row.set_title(dict_info.get('label', ''))
        row.set_subtitle(subtitle)
        row.set_activatable(True)
        row.connect("activated", self._on_installed_row_activated, dict_info)

        if update_entry:
            update_button = Gtk.Button()
            update_button.set_icon_name("software-update-available-symbolic")
            update_button.set_tooltip_text(_("Install the latest catalog version"))
            update_button.set_valign(Gtk.Align.CENTER)
            update_button.set_has_frame(False)
            update_button.connect(
                "clicked", self._on_update_catalog_dictionary_clicked,
                update_entry[0], update_entry[1].id,
            )
            row.add_suffix(update_button)
        
        # Enable/disable switch
        enabled = dict_info.get('enabled', True)
        switch = Gtk.Switch()
        switch.set_active(enabled)
        switch.set_valign(Gtk.Align.CENTER)
        switch.set_tooltip_text(_("Enable or disable this dictionary"))
        switch.connect("notify::active", self._on_switch_toggled, dict_info['filename'])
        row.add_suffix(switch)
        
        return row

    def _catalog_source_display(self, source: str) -> str:
        """Show a short catalog URL, expanding its tail when names collide."""
        if not source:
            return ""
        path_parts = [part for part in urlparse(source).path.split("/") if part]
        if not path_parts:
            return source
        basename = path_parts[-1]
        same_name = 0
        for configured_source in self.catalog_manager.catalog_sources:
            configured_parts = [
                part for part in urlparse(configured_source).path.split("/") if part
            ]
            if configured_parts and configured_parts[-1] == basename:
                same_name += 1
        if same_name <= 1:
            return basename
        return "…/" + "/".join(path_parts[-2:])

    @staticmethod
    def _markup_detail(label: str, value: Any, value_is_markup: bool = False) -> str:
        """Format a detail line, allowing markup only in explicitly marked values."""
        label_markup = GLib.markup_escape_text(label)
        value_text = str(value)
        if value_is_markup:
            value_text = re.sub(r"<br\s*/?>", "\n", value_text, flags=re.IGNORECASE)
        value_markup = value_text if value_is_markup else GLib.markup_escape_text(value_text)
        return f"<b>{label_markup}</b> {value_markup}"

    def _catalog_update_for(self, dict_info):
        source = dict_info.get("catalog_source")
        dictionary_id = dict_info.get("catalog_dictionary_id")
        if not source or not dictionary_id:
            return None
        catalog = self.catalog_manager.get_catalog(source)
        latest = catalog.get_dictionary(dictionary_id) if catalog else None
        if latest and (
            latest.version != dict_info.get("catalog_version")
            or latest.hash != dict_info.get("catalog_hash")
        ):
            return source, latest
        return None

    def _on_update_catalog_dictionary_clicked(self, button, source: str, dictionary_id: str) -> None:
        button.set_sensitive(False)
        progress_window = self._show_progress_window(
            _("Updating Dictionary"),
            _("Downloading and converting the dictionary to SLOB format...\nThis may take a while."),
        )

        def update() -> None:
            error = None
            try:
                if not self.slob_client.update_catalog_dictionary(source, dictionary_id, reload=False):
                    error = _("Dictionary update did not produce an installed file")
            except Exception as exception:
                error = str(exception)
            GLib.idle_add(self._on_catalog_update_complete, button, error, progress_window)

        threading.Thread(target=update, daemon=True).start()

    def _on_catalog_update_complete(self, button, error: Optional[str], progress_window) -> bool:
        progress_window.close()
        button.set_sensitive(True)
        if error:
            self._show_error(_("Could not update dictionary: %s") % error)
        else:
            self.slob_client.load_dictionaries()
            self._refresh_list()
            self._show_notification(_("Dictionary updated"))
        return False

    def _on_add_clicked(self, button: Gtk.Button) -> None:
        """Handle add dictionary button click."""
        dialog = Gtk.FileChooserNative(
            title=_("Select Dictionary"),
            transient_for=self.get_root(),
            action=Gtk.FileChooserAction.OPEN,
        )
        dialog.set_accept_label(_("Open"))
        dialog.set_cancel_label(_("Cancel"))
        
        # Add filter for .slob files
        slob_filter = Gtk.FileFilter()
        slob_filter.set_name(_("Slob Dictionaries (*.slob)"))
        slob_filter.add_pattern("*.slob")
        dialog.add_filter(slob_filter)
        
        all_filter = Gtk.FileFilter()
        all_filter.set_name(_("All Files"))
        all_filter.add_pattern("*")
        dialog.add_filter(all_filter)
        
        def on_response(dialog, response) -> None:
            if response == Gtk.ResponseType.ACCEPT:
                file = dialog.get_file()
                if file:
                    path = file.get_path()
                    # Check if file has .slob extension
                    from pathlib import Path
                    file_path = Path(path)
                    
                    if file_path.suffix.lower() == '.slob':
                        # Direct import for SLOB files
                        self._import_dictionary_with_format(path, source_format=None)
                    else:
                        # Show format selection for non-SLOB files
                        self._show_format_selection_dialog(path)
        
        dialog.connect("response", on_response)
        dialog.show()

    def _on_catalogs_clicked(self, button: Gtk.Button) -> None:
        """Open catalog source management window."""
        window = Adw.Window()
        window.set_transient_for(self)
        window.set_modal(True)
        window.set_default_size(560, 420)
        window.set_title(_("Dictionary Catalogs"))
        self.catalog_window = window

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        window.set_content(content)
        header = Adw.HeaderBar()
        content.append(header)
        add_button = Gtk.Button()
        add_button.set_icon_name("list-add-symbolic")
        add_button.set_tooltip_text(_("Add catalog"))
        add_button.connect("clicked", self._on_add_catalog_clicked)
        header.pack_start(add_button)
        refresh_button = Gtk.Button()
        refresh_button.set_icon_name("view-refresh-symbolic")
        refresh_button.set_tooltip_text(_("Refresh all catalogs"))
        refresh_button.connect("clicked", self._on_refresh_all_catalogs_clicked)
        header.pack_end(refresh_button)
        self.catalog_action_buttons = (add_button, refresh_button)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        content.append(scrolled)
        self.catalog_list_box = Gtk.ListBox()
        self.catalog_list_box.set_selection_mode(Gtk.SelectionMode.NONE)
        self.catalog_list_box.set_vexpand(True)
        scrolled.set_child(self.catalog_list_box)
        self._refresh_catalog_manager_list()
        window.present()

    def _refresh_catalog_manager_list(self) -> None:
        while self.catalog_list_box.get_first_child() is not None:
            self.catalog_list_box.remove(self.catalog_list_box.get_first_child())
        for source in self.catalog_manager.catalog_sources:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            row.set_margin_top(8)
            row.set_margin_bottom(8)
            row.set_margin_start(12)
            row.set_margin_end(12)
            label = Gtk.Label(label=source)
            label.set_halign(Gtk.Align.START)
            label.set_hexpand(True)
            label.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
            row.append(label)
            refresh = Gtk.Button()
            refresh.set_icon_name("view-refresh-symbolic")
            refresh.set_tooltip_text(_("Refresh catalog"))
            refresh.connect("clicked", self._on_refresh_catalog_clicked, source)
            row.append(refresh)
            remove = Gtk.Button()
            remove.set_icon_name("user-trash-symbolic")
            remove.set_tooltip_text(_("Remove catalog"))
            remove.connect("clicked", self._on_remove_catalog_clicked, source)
            row.append(remove)
            self.catalog_list_box.append(row)
        if not self.catalog_manager.catalog_sources:
            label = Gtk.Label(label=_("No catalogs added"))
            label.set_halign(Gtk.Align.CENTER)
            label.set_valign(Gtk.Align.CENTER)
            label.set_hexpand(True)
            label.set_vexpand(True)
            label.set_selectable(False)
            empty_row = Gtk.ListBoxRow()
            empty_row.set_selectable(False)
            empty_row.set_activatable(False)
            empty_row.set_vexpand(True)
            empty_row.set_child(label)
            self.catalog_list_box.append(empty_row)

    def _on_add_catalog_clicked(self, button: Gtk.Button) -> None:
        dialog = Adw.Window()
        dialog.set_transient_for(self.catalog_window)
        dialog.set_modal(True)
        dialog.set_default_size(460, 150)
        dialog.set_title(_("Add Dictionary Catalog"))
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(16)
        box.set_margin_bottom(16)
        box.set_margin_start(16)
        box.set_margin_end(16)
        dialog.set_content(box)
        entry = Gtk.Entry()
        entry.set_placeholder_text(_("Catalog URL (https://…)"))
        box.append(entry)
        actions = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        actions.set_halign(Gtk.Align.END)
        box.append(actions)
        cancel = Gtk.Button(label=_("Cancel"))
        cancel.connect("clicked", lambda _button: dialog.close())
        actions.append(cancel)
        add = Gtk.Button(label=_("Add"))
        add.add_css_class("suggested-action")
        actions.append(add)

        def add_catalog(_button) -> None:
            source = entry.get_text().strip()
            if not source:
                return
            parsed_source = urlparse(source)
            if parsed_source.scheme not in ("http", "https") or not parsed_source.netloc:
                self._show_error(_("Enter a valid HTTP or HTTPS catalog URL."))
                return
            dialog.close()
            self._run_catalog_operation(
                lambda: self.catalog_manager.add_catalog(source), _("Catalog added")
            )

        add.connect("clicked", add_catalog)
        entry.connect("activate", lambda _entry: add_catalog(add))
        dialog.present()

    def _on_refresh_catalog_clicked(self, button: Gtk.Button, source: str) -> None:
        self._run_catalog_operation(
            lambda: self.catalog_manager.load_catalog(source, force_refresh=True),
            _("Catalog refreshed"),
        )

    def _on_refresh_all_catalogs_clicked(self, button: Gtk.Button) -> None:
        sources = list(self.catalog_manager.catalog_sources)

        def refresh_all():
            errors = []
            for source in sources:
                try:
                    self.catalog_manager.load_catalog(source, force_refresh=True)
                except Exception as error:
                    errors.append(f"{source}: {error}")
            if errors:
                raise RuntimeError("\n".join(errors))
            return True

        self._run_catalog_operation(refresh_all, _("Catalogs refreshed"))

    def _on_remove_catalog_clicked(self, button: Gtk.Button, source: str) -> None:
        self.catalog_manager.remove_catalog(source)
        self._refresh_catalog_manager_list()
        self._refresh_list()

    def _run_catalog_operation(self, operation, success_message: str) -> None:
        if hasattr(self, "catalog_list_box"):
            self.catalog_list_box.set_sensitive(False)
        for button in getattr(self, "catalog_action_buttons", ()):
            button.set_sensitive(False)

        def run() -> None:
            error = None
            try:
                operation()
            except Exception as exception:
                error = str(exception)
            GLib.idle_add(self._on_catalog_operation_complete, error, success_message)

        threading.Thread(target=run, daemon=True).start()

    def _on_catalog_operation_complete(self, error: Optional[str], success_message: str) -> bool:
        if hasattr(self, "catalog_list_box"):
            self.catalog_list_box.set_sensitive(True)
            self._refresh_catalog_manager_list()
        for button in getattr(self, "catalog_action_buttons", ()):
            button.set_sensitive(True)
        self._refresh_list()
        if error:
            self._show_error(_("Catalog operation failed: %s") % error)
        else:
            self._show_notification(success_message)
        return False

    def _on_catalog_switch_toggled(self, switch, pspec, source: str, dictionary_id: str) -> None:
        if not switch.get_active():
            return
        switch.set_sensitive(False)
        progress_window = self._show_progress_window(
            _("Installing Dictionary"),
            _("Downloading and converting the dictionary to SLOB format...\nThis may take a while."),
        )

        def install() -> None:
            error = None
            try:
                if not self.slob_client.install_catalog_dictionary(
                    source, dictionary_id, reload=False
                ):
                    error = _("Dictionary installation did not produce an installed file")
            except Exception as exception:
                error = str(exception)
            GLib.idle_add(self._on_catalog_install_complete, switch, error, progress_window)

        threading.Thread(target=install, daemon=True).start()

    def _on_catalog_install_complete(self, switch, error: Optional[str], progress_window) -> bool:
        progress_window.close()
        switch.set_sensitive(True)
        if error:
            switch.set_active(False)
            self._show_error(_("Could not install dictionary: %s") % error)
        else:
            self.slob_client.load_dictionaries()
            self._refresh_list()
            self._show_notification(_("Dictionary installed and enabled"))
        return False

    def _show_format_selection_dialog(self, source_path: str) -> None:
        """Show dialog to select the dictionary format."""
        supported_formats = self.dict_manager.get_supported_formats()
        
        if not supported_formats:
            self._show_error(_("Unsupported file format."))
            return
        
        # Create dialog
        dialog = Adw.Window()
        dialog.set_transient_for(self.get_root())
        dialog.set_modal(True)
        dialog.set_default_size(400, 300)
        dialog.set_title(_("Select Dictionary Format"))
        
        # Main box
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        main_box.set_margin_top(12)
        main_box.set_margin_bottom(12)
        main_box.set_margin_start(12)
        main_box.set_margin_end(12)
        dialog.set_content(main_box)
        
        # Info label
        info_label = Gtk.Label()
        info_label.set_markup(_("<b>Select the dictionary format</b>\n\n<i>If unsure, choose 'Auto-detect'</i>"))
        info_label.set_justify(Gtk.Justification.CENTER)
        main_box.append(info_label)
        
        # Scrollable format list
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_hexpand(True)
        scrolled.set_vexpand(True)
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        main_box.append(scrolled)
        
        # List box for formats
        list_box = Gtk.ListBox()
        list_box.set_selection_mode(Gtk.SelectionMode.SINGLE)
        scrolled.set_child(list_box)
        
        # Add "Auto-detect" option first
        auto_row = Gtk.ListBoxRow()
        auto_label = Gtk.Label(label=_("Auto-detect"))
        auto_label.set_margin_top(8)
        auto_label.set_margin_bottom(8)
        auto_label.set_margin_start(8)
        auto_label.set_margin_end(8)
        auto_row.set_child(auto_label)
        list_box.append(auto_row)
        list_box.select_row(auto_row)  # Select auto-detect by default
        
        # Add format options
        format_rows: Dict[Gtk.ListBoxRow, str] = {}
        for fmt_key, fmt_name in sorted(supported_formats.items()):
            row = Gtk.ListBoxRow()
            label = Gtk.Label(label=fmt_name)
            label.set_margin_top(8)
            label.set_margin_bottom(8)
            label.set_margin_start(8)
            label.set_margin_end(8)
            label.set_halign(Gtk.Align.START)
            row.set_child(label)
            list_box.append(row)
            format_rows[row] = fmt_key
        
        # Button box
        button_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        button_box.set_halign(Gtk.Align.END)
        main_box.append(button_box)
        
        # Cancel button
        cancel_button = Gtk.Button(label=_("Cancel"))
        cancel_button.connect("clicked", lambda btn: dialog.close())
        button_box.append(cancel_button)
        
        # Import button
        import_button = Gtk.Button(label=_("Import"))
        import_button.set_css_classes(["suggested-action"])
        button_box.append(import_button)
        
        def on_import_clicked(button: Gtk.Button) -> None:
            selected_row = list_box.get_selected_row()
            if selected_row is None:
                return
            
            # Determine selected format
            selected_format = None
            if selected_row != auto_row:
                selected_format = format_rows.get(selected_row)
            
            dialog.close()
            self._import_dictionary_with_format(source_path, selected_format)
        
        import_button.connect("clicked", on_import_clicked)
        dialog.present()

    def _show_progress_window(self, title: str, message: str) -> Adw.Window:
        """Show a modal spinner while a dictionary operation runs in the background."""
        # Create header bar with title
        header_bar = Adw.HeaderBar()
        title_label = Adw.WindowTitle(title=title, subtitle=None)
        header_bar.set_title_widget(title_label)

        dialog_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        dialog_box.set_margin_top(12)
        dialog_box.set_margin_bottom(12)
        dialog_box.set_margin_start(12)
        dialog_box.set_margin_end(12)

        label = Gtk.Label(label=message)
        label.set_justify(Gtk.Justification.CENTER)
        dialog_box.append(label)

        spinner = Gtk.Spinner()
        spinner.start()
        dialog_box.append(spinner)

        # Use ToolbarView to handle spacing
        toolbar_view = Adw.ToolbarView()
        toolbar_view.add_top_bar(header_bar)
        toolbar_view.set_content(dialog_box)

        progress_window = Adw.Window()
        progress_window.set_transient_for(self.get_root())
        progress_window.set_modal(True)
        progress_window.set_resizable(False)
        progress_window.set_deletable(False)
        progress_window.set_default_size(1, 1)
        progress_window.set_content(toolbar_view)
        progress_window.present()

        return progress_window

    def _import_dictionary_with_format(self, source_path: str, source_format: Optional[str] = None) -> None:
        """Import dictionary with specified format in background thread."""
        progress_window = self._show_progress_window(
            _("Importing Dictionary"),
            _("Converting dictionary to SLOB format...\nThis may take a while."),
        )

        def import_in_background() -> None:
            """Run import in background thread."""
            error = None
            result = None
            
            try:
                result = self.dict_manager.import_dictionary(
                    source_path=source_path,
                    source_format=source_format
                )
            except FileNotFoundError as e:
                error = _("Dictionary file not found")
            except PermissionError as e:
                error = _("Permission denied accessing dictionary")
            except ValueError as e:
                error = _("Invalid dictionary: %s") % str(e)
            except RuntimeError as e:
                error = _("Conversion failed: %s") % str(e)
            except Exception as e:
                error = _("Error importing dictionary: %s") % str(e)
            
            # Schedule UI update on main thread
            GLib.idle_add(lambda: self._on_import_complete(result, error, progress_window))
        
        # Start background thread
        thread = threading.Thread(target=import_in_background, daemon=True)
        thread.start()

    def _on_import_complete(self, result, error, progress_window) -> bool:
        """Handle import completion on main thread."""
        progress_window.close()
        
        if error:
            self._show_error(error)
        elif result:
            self.slob_client.load_dictionaries()
            self._refresh_list()
            self._show_notification(_("Dictionary imported successfully"))
        else:
            self._show_error(_("Failed to import dictionary"))
        
        return False  # Remove idle handler

    def _on_switch_toggled(self, switch, pspec, filename) -> None:
        """Handle enable/disable switch toggle."""
        enabled = switch.get_active()
        self.slob_client.set_dictionary_enabled(filename, enabled)

    def _on_catalog_row_activated(self, row, source: str, dictionary) -> None:
        """Show details for a dictionary available from a catalog."""
        dialog = Adw.MessageDialog(transient_for=self.get_root())
        dialog.set_heading(dictionary.name)
        details = [
            self._markup_detail(
                _("Language:"), _language_display_name(dictionary.lang)
            ) if dictionary.lang else None,
            self._markup_detail(_("Category:"), dictionary.category)
            if dictionary.category else None,
            self._markup_detail(_("Version:"), dictionary.version)
            if dictionary.version is not None else None,
            self._markup_detail(_("Size:"), GLib.format_size(dictionary.size))
            if dictionary.size is not None else None,
            self._markup_detail(_("Copyright:"), dictionary.copyright, value_is_markup=True)
            if dictionary.copyright else None,
            self._markup_detail(_("Catalog:"), source),
        ]
        dialog.set_body_use_markup(True)
        dialog.set_body("\n".join(item for item in details if item))
        dialog.add_response("ok", _("OK"))
        dialog.set_default_response("ok")
        dialog.present()

    def _on_installed_row_activated(self, row, dict_info) -> None:
        """Show installed dictionary details and its secondary actions."""
        from ..utils import slob_tags
        dialog = Adw.MessageDialog(transient_for=self.get_root())
        dialog.set_heading(dict_info.get('label') or dict_info.get(slob_tags.TAG_LABEL, ''))
        
        # Build info text
        info_parts = []
        
        if dict_info.get('blob_count'):
            info_parts.append(self._markup_detail(_("Items:"), dict_info['blob_count']))
        
        copyright_info = dict_info.get('catalog_copyright') or dict_info.get(slob_tags.TAG_COPYRIGHT)
        if copyright_info:
            info_parts.append(self._markup_detail(
                _("Copyright:"), copyright_info, value_is_markup=True
            ))
        
        if slob_tags.TAG_LICENSE_NAME in dict_info:
            info_parts.append(self._markup_detail(
                _("License:"), dict_info[slob_tags.TAG_LICENSE_NAME]
            ))
        
        if slob_tags.TAG_SOURCE in dict_info:
            info_parts.append(self._markup_detail(
                _("Source:"), dict_info[slob_tags.TAG_SOURCE]
            ))

        if dict_info.get('catalog_version'):
            info_parts.append(self._markup_detail(
                _("Catalog version:"), dict_info['catalog_version']
            ))
        if dict_info.get('catalog_lang'):
            info_parts.append(self._markup_detail(
                _("Language:"), _language_display_name(dict_info['catalog_lang'])
            ))
        if dict_info.get('catalog_category'):
            info_parts.append(self._markup_detail(
                _("Category:"), dict_info['catalog_category']
            ))
        if dict_info.get('catalog_size') is not None:
            info_parts.append(self._markup_detail(
                _("Catalog size:"), GLib.format_size(dict_info['catalog_size'])
            ))
        if dict_info.get('catalog_url'):
            info_parts.append(self._markup_detail(
                _("Catalog URL:"), dict_info['catalog_url']
            ))
        
        if not info_parts:
            info_text = _("No metadata available")
        else:
            info_text = "\n".join(info_parts)
        
        dialog.set_body_use_markup(True)
        dialog.set_body(info_text)
        dialog.add_response("close", _("Close"))
        dialog.add_response("delete", _("Remove Dictionary"))
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("close")

        def on_response(_dialog, response):
            if response == "delete":
                self._confirm_delete_dictionary(dict_info.get('filename'))

        dialog.connect("response", on_response)
        dialog.present()

    def _confirm_delete_dictionary(self, filename: Optional[str]) -> None:
        if not filename:
            self._show_error(_("Failed to delete dictionary"))
            return
        dialog = Adw.MessageDialog(transient_for=self.get_root())
        dialog.set_heading(_("Remove Dictionary?"))
        dialog.set_body(_("Are you sure you want to remove '%s'?") % filename)
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("delete", _("Remove"))
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")

        def on_response(_dialog, response):
            if response == "delete":
                if self.slob_client.delete_dictionary(filename):
                    self._refresh_list()
                    self._show_notification(_("Dictionary deleted"))
                else:
                    self._show_error(_("Failed to delete dictionary"))

        dialog.connect("response", on_response)
        dialog.present()

    def _show_notification(self, message: str) -> None:
        """Show a toast notification."""
        parent = self.get_root()
        if isinstance(parent, Adw.ApplicationWindow):
            toast = Adw.Toast(title=message)
            parent.add_toast(toast)

    def _show_error(self, message: str) -> None:
        """Show an error dialog."""
        dialog = Adw.MessageDialog(transient_for=self.get_root())
        dialog.set_heading(_("Error"))
        dialog.set_body(message)
        dialog.add_response("ok", _("OK"))
        dialog.set_default_response("ok")
        dialog.present()
