# SlobDict Dictionary Catalog Format

SlobDict supports a custom JSON format for dictionary catalogs. A catalog is a
UTF-8 JSON object containing a list of dictionaries and their download
metadata.

## Catalog object

| Field          | Required | Description                                                                             |
|----------------|----------|-----------------------------------------------------------------------------------------|
| `dictionaries` | Yes      | Array of dictionary entries.                                                            |
| `version`      | Yes      | Non-negative integer catalog revision. Increment it when publishing a catalog revision. |
| `type`         | No       | Catalog type label. SlobDict writes `slobdict` when exporting a catalog.                |

## Dictionary entry

Each entry describes one dictionary. The `id` must be stable between releases
of that dictionary and unique across catalogs.

| Field         | Required | Description                                                                                                                          |
|---------------|----------|--------------------------------------------------------------------------------------------------------------------------------------|
| `id`          | Yes      | Stable, globally unique dictionary identifier.                                                                                       |
| `name`        | Yes      | Display name.                                                                                                                        |
| `lang`        | No       | Language identifier, such as `en` or `en-US`; displayed as a localized language name. Defaults to an empty string.                   |
| `type`        | No       | PyGlossary input format name. Use `slob` for a native SLOB file. If omitted or empty, PyGlossary detects the format.                 |
| `version`     | Yes      | Non-negative integer dictionary revision.                                                                                            |
| `size`        | Yes      | Positive integer size, in bytes, of the downloaded file before extraction.                                                           |
| `hash`        | Yes      | SHA-1, SHA-256, or SHA-512 digest of the downloaded file, written as hexadecimal or standard Base64.                                 |
| `hash_algo`   | Yes      | Digest algorithm: `SHA-1`, `SHA-256`, or `SHA-512`.                                                                                  |
| `url`         | Yes      | HTTP or HTTPS URL of the file to download.                                                                                           |
| `copyright`   | No       | Copyright and attribution information shown to the user. May contain Pango markup, such as links.                                    |
| `category`    | No       | User-facing category: `Monolingual`, `Bilingual`, or `Thesaurus`.                                                                    |
| `compression` | No       | Set to `zip` for a ZIP archive, `tar.gz` for a gzip-compressed TAR archive, `tar.bz2` for a bzip2-compressed TAR archive, or `deb` for a Debian package. Omit for an uncompressed file or when the selected PyGlossary reader handles the compression itself. |
| `path`        | No       | Relative path to the dictionary file or directory inside an archive. For a Debian package, this is relative to its extracted data archive. Required when the archive contains multiple non-metadata files. |

The size and digest cover the downloaded file itself. They do not describe the
extracted dictionary file or directory.

For `deb`, SlobDict extracts only the package's `data.tar*` member and never
runs package installation scripts.

If `path` is omitted, the archive must contain exactly one non-metadata file.
A supplied `path` is relative to the archive root and must not escape it. TAR
symbolic links, hard links, and special files are not supported.

## Example

```json
{
  "type": "slobdict",
  "version": 1,
  "dictionaries": [
    {
      "id": "en-example-dictionary",
      "name": "Example English Dictionary",
      "lang": "en",
      "type": "slob",
      "version": 3,
      "size": 2487312,
      "hash": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
      "hash_algo": "SHA-256",
      "url": "https://example.org/dictionaries/example-en.slob",
      "copyright": "Example Authors",
      "category": "Monolingual"
    },
    {
      "id": "fr-example-dictionary",
      "name": "Example French Dictionary",
      "lang": "fr",
      "type": "StarDict",
      "version": 1,
      "size": 7123456,
      "hash": "abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789",
      "hash_algo": "SHA-256",
      "url": "https://example.org/dictionaries/example-fr.zip",
      "compression": "zip",
      "path": "ExampleFrench.ifo",
      "category": "Monolingual"
    }
  ]
}
```
