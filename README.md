# Slob Dictionary

Slob Dictionary is an application with a polished GTK 4 interface for exploring slob-formatted dictionaries on Linux, converting when necessary.

![Lookup Interface](./app/data/screenshots/lookup-ui.png)

## Key Features

- Fast and simultaneous lookup across multiple dictionary files
- Persistent lookup history to revisit entries effortlessly
- Lookup directly from GNOME Activities (see below)
- Lookup using URI (see below)
- Lookup from CLI (see below)
- Lookup selected text using a four-finger touchpad gesture or a configured keyboard shortcut through the GNOME extension
- Bookmarks for saving favorite definitions and terms
- Install dictionaries from catalogs using the [SlobDict catalog format](docs/catalog-format.md)
- Zoom in/out/reset, find in page, print features
- Native light/dark mode following your GNOME desktop theme

Most features can be accessed in GUI mode using familiar shortcuts (press <kbd>Ctrl</kbd> + <kbd>?</kbd> for a list).

### Supported Dictionary Formats

Aard 2 (.slob), Almaany.com (SQLite3), AppleDict Binary(.dictionary, .data), AyanDict SQLite, Babylon (.BGL), cc-kedict, Crawler Directory(.crawler), CSV (.csv), DictionaryForMIDs(.mids), Dict.cc (SQLite3), Dict.cc (SQLite3) - Split, DICT.org file format (.index), dictunformat output file(.dictunformat), DigitalNK (SQLite3, N-Korean), ABBYY Lingvo DSL (.dsl), Kobo E-Reader Dictfile (.df), EDICT2 (CEDICT) (.u8), EDLIN(.edlin), FreeDict (.tei), Gettext Source (.po), Glossary Info (.info), JMDict (xml), JMnedict, Lingoes Source (.ldf), Makindo Medical Reference (SQLite3), Octopus MDict (.mdx), QuickDic version 6 (.quickdic), StarDict (.ifo), StarDict Textual File (.xml), Tabfile (.txt, .dic), Test Format File(.test), Wiktextract (.jsonl), WordNet, Wordset.org JSON directory, XDXF (.xdxf), XDXF with CSS and JS, XDXF Lax (.xdxf), Yomichan (.zip), Zim (.zim, for Kiwix).

### GNOME Activities Support

To lookup dictionaries directly from GNOME Activities, you need to enable the feature in Settings > Search > Slob Dictionary.

### URI Support

The application currently supports the following URIs:
- `slobdict://search/{search_term}`: Look for the given `{search_term}` (e.g., `slobdict://search/hello`)
- `slobdict://lookup/{term}`: Lookup the given `{term}` and also open the definition of the first matching result (e.g., `slobdict://lookup/hello`)
- `slobdict://lookup/{search_term}/{term}`: Lookup the given `{search_term}` and also open the definition of the first matching result of `{term}` (e.g., `slobdict://lookup/hell/hello`)

### Terminal/CLI Support

Run `slobdict -h` or `flatpak run dev.muntashir.SlobDictGTK -h` for help.

> Slob Dictionary attempts to render formatted HTML/Markdown in the console, but it is not guaranteed to match the actual formatted HTML rendered by a web browser due to inherent limitations.

### GNOME Extension

[<img alt="Get it on GNOME Extensions" height="100" src="https://raw.githubusercontent.com/andyholmes/gnome-shell-extensions-badge/master/get-it-on-ego.svg?sanitize=true" />](https://extensions.gnome.org/extension/9547/slob-dictionary-quick-lookup/)

Slob Dictionary Quick Lookup looks up the primary selection using a four-finger touchpad gesture or a keyboard shortcut you configure. The extension reads the primary selection when you trigger a lookup. Wayland users must log out and log back in after installing or updating the extension.

### Permissions Used

The Flatpak manifest requests the following permissions:

| Permission | Purpose |
| --- | --- |
| `--share=network` | Allows WebKitGTK to fetch images and other remote resources embedded in dictionary entries. Remote content loading is disabled in Slob Dictionary by default and can be enabled in Preferences (or for an individual entry when prompted). |
| `--share=ipc` | Shares the host IPC namespace. This is used with the X11 fallback for compatibility with X11 shared-memory graphics facilities. |
| `--socket=fallback-x11` | Allows display through X11 on systems without a Wayland socket; Flatpak only exposes this socket when Wayland is unavailable. |
| `--socket=wayland` | Allows the app to connect to the Wayland compositor for its graphical interface. |
| `--device=dri` | Allows access to graphics render devices for GPU-accelerated rendering, including dictionary content displayed by WebKitGTK. |

## Building

### Install dependencies

```sh
sudo dnf install gtk4-devel libadwaita-devel python3-gobject
sudo dnf install gcc-c++ libicu-devel python3-devel
sudo dnf install meson ninja-build
```

### Build and Run Locally

```sh
./scripts/meson_run_local.sh
```

or

```sh
./scripts/flatpak_run_local.sh
```

### Build Flatpak

```sh
./scripts/flatpak_build_release.sh
```

## Credits

- https://github.com/timlau/adw_template_app
- https://github.com/cosimoc/gnome-example-search-provider
- https://github.com/sunwxg/gnome-shell-extension-dict

## License

AGPL-3.0-or-later
