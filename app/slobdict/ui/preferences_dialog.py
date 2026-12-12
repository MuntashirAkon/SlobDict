# SPDX-License-Identifier: AGPL-3.0-or-later

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
import logging

from gi.repository import Gtk, Adw
from ..backend.settings_manager import SettingsManager
from ..backend.history_db import HistoryDB
from ..backend.bookmarks_db import BookmarksDB
from ..backend.slob_client import SlobClient
from ..utils.i18n import _


logger = logging.getLogger(__name__)


class PreferencesDialog(Adw.PreferencesWindow):
    """Preferences dialog for application settings."""

    def __init__(self, parent, settings_manager: SettingsManager, slob_client: SlobClient) -> None:
        """Initialize preferences dialog."""
        super().__init__()
        self.set_transient_for(parent)
        self.set_modal(True)
        self.set_title(_("Preferences"))
        
        self.settings_manager = settings_manager
        self.slob_client = slob_client
        self.history_db = HistoryDB()
        self.bookmarks_db = BookmarksDB()
        
        # Create preferences page
        page = Adw.PreferencesPage()
        page.set_title(_("Preferences"))
        page.set_icon_name("preferences-system-symbolic")
        self.add(page)
        
        # Appearance section
        appearance_group = Adw.PreferencesGroup()
        appearance_group.set_title(_("Appearance"))
        page.add(appearance_group)
        
        # Appearance style selector
        appearance_row = Adw.ComboRow()
        appearance_row.set_title(_("Theme"))
        appearance_row.set_subtitle(_("Choose application theme"))
        
        appearance_model = Gtk.StringList()
        appearance_model.append(_("System"))
        appearance_model.append(_("Light"))
        appearance_model.append(_("Dark"))
        appearance_row.set_model(appearance_model)
        
        # Set current appearance
        current_appearance = self.settings_manager.appearance
        appearance_map = {'system': 0, 'light': 1, 'dark': 2}
        appearance_row.set_selected(appearance_map.get(current_appearance, 0))
        appearance_row.connect("notify::selected-item", self._on_appearance_changed)
        appearance_group.add(appearance_row)
        
        # Force dark mode switch
        force_dark_row = Adw.SwitchRow()
        force_dark_row.set_title(_("Force Dark Mode"))
        force_dark_row.set_subtitle(_("Apply dark mode to web content"))
        force_dark_enabled = self.settings_manager.force_dark
        force_dark_row.set_active(force_dark_enabled)
        force_dark_row.connect("notify::active", self._on_force_dark_changed)
        appearance_group.add(force_dark_row)
        
        # Content section
        content_group = Adw.PreferencesGroup()
        content_group.set_title(_("Content"))
        page.add(content_group)
        
        # Load remote content switch
        remote_content_row = Adw.SwitchRow()
        remote_content_row.set_title(_("Load Remote Content"))
        remote_content_row.set_subtitle(_("Load images and resources from the internet"))
        remote_enabled = self.settings_manager.load_remote_content
        remote_content_row.set_active(remote_enabled)
        remote_content_row.connect("notify::active", self._on_remote_content_changed)
        content_group.add(remote_content_row)
        
        # Enable JavaScript switch
        javascript_row = Adw.SwitchRow()
        javascript_row.set_title(_("Enable JavaScript"))
        javascript_row.set_subtitle(_("Allow scripts in web content"))
        javascript_enabled = self.settings_manager.enable_javascript
        javascript_row.set_active(javascript_enabled)
        javascript_row.connect("notify::active", self._on_javascript_changed)
        content_group.add(javascript_row)

        # Catalog update section
        catalog_group = Adw.PreferencesGroup()
        catalog_group.set_title(_("Catalog Updates"))
        page.add(catalog_group)

        catalog_updates_row = Adw.SwitchRow()
        catalog_updates_row.set_title(_("Automatically Refresh Catalogs"))
        catalog_updates_row.set_subtitle(_("Check for dictionary updates without downloading dictionary files"))
        catalog_updates_row.set_active(self.settings_manager.auto_update_catalogs)
        catalog_updates_row.connect("notify::active", self._on_auto_catalog_updates_changed)
        catalog_group.add(catalog_updates_row)

        interval_row = Adw.ActionRow()
        interval_row.set_title(_("Check Interval"))
        interval_row.set_subtitle(_("Days between automatic catalog checks"))
        interval_row.set_activatable(False)
        interval_adjustment = Gtk.Adjustment(
            value=self.settings_manager.catalog_check_interval_days,
            lower=1,
            upper=365,
            step_increment=1,
            page_increment=7,
            page_size=0,
        )
        interval_spin = Gtk.SpinButton(adjustment=interval_adjustment, climb_rate=1, digits=0)
        interval_spin.set_numeric(True)
        interval_spin.set_width_chars(4)
        interval_spin.set_valign(Gtk.Align.CENTER)
        interval_spin.connect("value-changed", self._on_catalog_interval_changed)
        interval_row.add_suffix(interval_spin)
        catalog_group.add(interval_row)
        interval_row.set_sensitive(self.settings_manager.auto_update_catalogs)
        
        # History section
        history_group = Adw.PreferencesGroup()
        history_group.set_title(_("History"))
        page.add(history_group)
        
        # Enable history switch
        history_row = Adw.SwitchRow()
        history_row.set_title(_("Enable History"))
        history_row.set_subtitle(_("Save and display search history"))
        history_enabled = self.settings_manager.enable_history
        history_row.set_active(history_enabled)
        history_row.connect("notify::active", self._on_history_enabled_changed)
        history_group.add(history_row)
        
        # Data section
        data_group = Adw.PreferencesGroup()
        data_group.set_title(_("Data"))
        page.add(data_group)

        clear_data_row = Adw.ActionRow()
        clear_data_row.set_title(_("Clear Data"))
        clear_data_row.set_subtitle(_("Remove search history, bookmarks, or cached web content"))
        clear_data_row.set_activatable(True)
        clear_data_row.connect("activated", self._on_choose_clear_data_clicked)
        data_group.add(clear_data_row)
        
        # Store references to update switches if needed
        self.force_dark_row = force_dark_row
        self.remote_content_row = remote_content_row
        self.javascript_row = javascript_row
        self.history_row = history_row
        self.catalog_updates_row = catalog_updates_row
        self.catalog_interval_row = interval_row

    def _on_appearance_changed(self, combo_row, param) -> None:
        """Handle appearance selection change."""
        selected = combo_row.get_selected()
        appearance_map = {0: 'system', 1: 'light', 2: 'dark'}
        appearance = appearance_map.get(selected, 'system')
        self.settings_manager.appearance = appearance

    def _on_force_dark_changed(self, switch_row, param) -> None:
        """Handle force dark mode toggle."""
        enabled = switch_row.get_active()
        self.settings_manager.force_dark = enabled

    def _on_remote_content_changed(self, switch_row, param) -> None:
        """Handle remote content toggle."""
        enabled = switch_row.get_active()
        self.settings_manager.load_remote_content = enabled

    def _on_javascript_changed(self, switch_row, param) -> None:
        """Handle JavaScript toggle."""
        enabled = switch_row.get_active()
        self.settings_manager.enable_javascript = enabled

    def _on_history_enabled_changed(self, switch_row, param) -> None:
        """Handle history enabled toggle."""
        enabled = switch_row.get_active()
        self.settings_manager.enable_history = enabled

    def _on_auto_catalog_updates_changed(self, switch_row, param) -> None:
        enabled = switch_row.get_active()
        self.settings_manager.auto_update_catalogs = enabled
        self.catalog_interval_row.set_sensitive(enabled)

    def _on_catalog_interval_changed(self, spin_button) -> None:
        self.settings_manager.catalog_check_interval_days = spin_button.get_value_as_int()

    def _on_choose_clear_data_clicked(self, row: Adw.ActionRow) -> None:
        """Choose one or more data types to clear."""
        dialog = Adw.MessageDialog(transient_for=self)
        dialog.set_heading(_("Clear Data"))
        dialog.set_body(_("Choose what you want to remove:"))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("continue", _("Continue"))
        dialog.set_response_enabled("continue", False)
        options, choices = self._create_clear_data_options()
        for choice in choices:
            choice.connect("toggled", lambda *_: dialog.set_response_enabled(
                "continue", any(item.get_active() for item in choices)))
        dialog.set_extra_child(options)

        def on_response(dialog, response) -> None:
            if response == "continue":
                selected = [i for i, choice in enumerate(choices) if choice.get_active()]
                self._confirm_clear_data(selected)

        dialog.connect("response", on_response)
        dialog.present()

    @staticmethod
    def _create_clear_data_options() -> tuple[Gtk.Box, tuple[Gtk.CheckButton, ...]]:
        options = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        options.set_margin_top(6)
        options.set_margin_bottom(6)
        options.set_margin_start(6)
        options.set_margin_end(6)
        history = Gtk.CheckButton(label=_("Search History"))
        bookmarks = Gtk.CheckButton(label=_("Bookmarks"))
        cache = Gtk.CheckButton(label=_("Web Cache"))
        for option in (history, bookmarks, cache):
            options.append(option)
        return options, (history, bookmarks, cache)

    def _confirm_clear_data(self, selected: list[int]) -> None:
        labels = [_("Search History"), _("Bookmarks"), _("Web Cache")]
        names = ", ".join(labels[i] for i in selected)
        dialog = Adw.MessageDialog(transient_for=self)
        dialog.set_heading(_("Clear Selected Data?"))
        dialog.set_body(_("The following data will be removed: %(items)s. This action cannot be undone.") % {"items": names})
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("clear", _("Clear"))
        dialog.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.connect("response", lambda _dialog, response: self._clear_selected_data(selected)
                       if response == "clear" else None)
        dialog.present()

    def _clear_selected_data(self, selected: list[int]) -> None:
        operations = (
            (self.history_db.clear_history, _("History cleared")),
            (self.bookmarks_db.clear_bookmarks, _("Bookmarks cleared")),
            (self._clear_cached_data, _("Cache cleared")),
        )
        for index in selected:
            operation, success_message = operations[index]
            try:
                result = operation()
                if result is False:
                    raise RuntimeError(success_message)
                self._show_notification(success_message)
            except Exception:
                logger.exception("Error clearing selected data")
                self._show_error(_("Failed to clear selected data"))

    def _on_clear_history_clicked(self, button: Gtk.Button) -> None:
        """Handle clear history button click."""
        dialog = Adw.MessageDialog(transient_for=self)
        dialog.set_heading(_("Clear History?"))
        dialog.set_body(_("Are you sure you want to clear all search history? This action cannot be undone."))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("clear", _("Clear"))
        dialog.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        
        def on_response(dialog, response) -> None:
            if response == "clear":
                try:
                    self.history_db.clear_history()
                    self._show_notification(_("History cleared"))
                except Exception as e:
                    logger.exception(f"Error clearing history.")
                    self._show_error(_("Failed to clear history"))
        
        dialog.connect("response", on_response)
        dialog.present()

    def _on_clear_bookmarks_clicked(self, button: Gtk.Button) -> None:
        """Handle clear bookmarks button click."""
        dialog = Adw.MessageDialog(transient_for=self)
        dialog.set_heading(_("Clear Bookmarks?"))
        dialog.set_body(_("Are you sure you want to clear all bookmarks? This action cannot be undone."))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("clear", _("Clear"))
        dialog.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        
        def on_response(dialog, response):
            if response == "clear":
                try:
                    self.bookmarks_db.clear_bookmarks()
                    self._show_notification(_("Bookmarks cleared"))
                except Exception as e:
                    logger.exception(f"Error clearing bookmarks.")
                    self._show_error(_("Failed to clear bookmarks"))
        
        dialog.connect("response", on_response)
        dialog.present()

    def _on_clear_cache_clicked(self, button: Gtk.Button) -> None:
        """Handle clear cache button click."""
        dialog = Adw.MessageDialog(transient_for=self)
        dialog.set_heading(_("Clear Web Cache?"))
        dialog.set_body(_("Are you sure you want to clear cached content downloaded from the web?"))
        dialog.add_response("cancel", _("Cancel"))
        dialog.add_response("clear", _("Clear"))
        dialog.set_response_appearance("clear", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        
        def on_response(dialog, response) -> None:
            if response == "clear":
                if self._clear_cached_data():
                    self._show_notification(_("Cache cleared"))
                else:
                    self._show_error(_("Failed to clear cache"))
        
        dialog.connect("response", on_response)
        dialog.present()

    def _clear_cached_data(self) -> bool:
        """Clear web, catalog, and dictionary conversion caches."""
        succeeded = True
        try:
            gi.require_version("WebKit", "6.0")
            from gi.repository import WebKit

            webview = WebKit.WebView()
            manager = webview.get_network_session().get_website_data_manager()
            data_types = WebKit.WebsiteDataTypes.DISK_CACHE | WebKit.WebsiteDataTypes.MEMORY_CACHE
            manager.clear(data_types, 0, None, None, None)
        except Exception:
            logger.exception("Error clearing WebKit cache")
            succeeded = False

        try:
            self.slob_client.catalog_manager.clear_cache()
        except Exception:
            logger.exception("Error clearing catalog cache")
            succeeded = False

        try:
            self.slob_client.dict_manager.clear_cache()
        except Exception:
            logger.exception("Error clearing dictionary cache")
            succeeded = False

        return succeeded

    def _show_notification(self, message: str) -> None:
        """Show a notification."""
        parent = self.get_root()
        if isinstance(parent, Adw.ApplicationWindow):
            toast = Adw.Toast(title=message)
            parent.add_toast(toast)

    def _show_error(self, message: str) -> None:
        """Show an error dialog."""
        dialog = Adw.MessageDialog(transient_for=self)
        dialog.set_heading(_("Error"))
        dialog.set_body(message)
        dialog.add_response("ok", _("OK"))
        dialog.set_default_response("ok")
        dialog.present()
