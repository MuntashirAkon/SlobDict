# SPDX-License-Identifier: AGPL-3.0-or-later

import logging
import os
import shutil
from pathlib import Path
from typing import Optional, List, Dict, Any
import json
import hashlib
import base64
import re
import tempfile
import urllib.request
import zipfile
import tarfile
import stat
from urllib.parse import urlparse


logger = logging.getLogger(__name__)


_ARCHIVE_METADATA_NAMES = {
    "__macosx", ".ds_store", ".appledouble", ".lsoverride", ".spotlight-v100",
    ".trashes", ".fseventsd", "thumbs.db", "ehthumbs.db", "desktop.ini",
    "$recycle.bin", "recycler", "system volume information", ".directory",
    "lost+found", ".git", ".svn",
}


def _is_archive_metadata(path: Path) -> bool:
    """Identify common OS-generated files and folders inside ZIP archives."""
    for component in path.parts:
        normalized = component.casefold()
        if normalized in _ARCHIVE_METADATA_NAMES:
            return True
        if normalized.startswith(("._", ".nfs", ".fuse_hidden", ".trash-")):
            return True
    return False


def _extract_deb_data_archive(deb_path: Path, output_dir: Path) -> Path:
    """Copy the data.tar member from a Debian package without running scripts."""
    output_path = output_dir / "debian-data.tar"
    with deb_path.open("rb") as package:
        if package.read(8) != b"!<arch>\n":
            raise ValueError("Catalog file is not a Debian package")

        while True:
            header = package.read(60)
            if not header:
                break
            if len(header) != 60 or header[58:60] != b"`\n":
                raise ValueError("Debian package contains an invalid archive header")
            try:
                member_size = int(header[48:58].decode("ascii").strip())
            except ValueError as e:
                raise ValueError("Debian package contains an invalid member size") from e
            if member_size < 0:
                raise ValueError("Debian package contains an invalid member size")

            member_name = header[:16].decode("ascii", "replace").strip().rstrip("/")
            if member_name.startswith("data.tar"):
                remaining = member_size
                with output_path.open("wb") as output:
                    while remaining:
                        chunk = package.read(min(1024 * 1024, remaining))
                        if not chunk:
                            raise ValueError("Debian package has a truncated data archive")
                        output.write(chunk)
                        remaining -= len(chunk)
                return output_path

            package.seek(member_size, os.SEEK_CUR)
            if member_size % 2:
                package.seek(1, os.SEEK_CUR)

    raise ValueError("Debian package does not contain a data archive")


class DictionaryManager:
    """Manages dictionary files and metadata with automatic format conversion."""

    def __init__(self) -> None:
        """Initialize dictionary manager."""
        from ..utils.utils import get_config_dir
        self.config_dir = get_config_dir()
        self.dicts_dir = self.config_dir / "dictionaries"
        self.cache_dir = self.config_dir / "cache" / "dictionaries"
        self.metadata_file = self.config_dir / "dictionaries.json"
        
        # Create directories if they don't exist
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.dicts_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        
        # Load metadata
        self.metadata = self._load_metadata()
        
        # Initialize PyGlossary once
        self._init_pyglossary()

    def _init_pyglossary(self) -> bool:
        """
        Initialize PyGlossary for dictionary conversion.
        
        Returns:
            True if initialization successful, False otherwise
        """
        try:
            import pyglossary.core as core
            core.cacheDir = str(self.cache_dir)

            from pyglossary.glossary_v2 import Glossary
            import pyglossary.glossary_v2 as glossary_v2
            glossary_v2.cacheDir = str(self.cache_dir)
            Glossary.init()
            from pyglossary.plugin_handler import PluginHandler
            import pyglossary.plugin_handler as plugin_handler
            plugin_handler.cacheDir = str(self.cache_dir)
            custom_plugins = Path(__file__).parent / "pyglossary_plugins"
            PluginHandler.loadPlugins(str(custom_plugins))
            try:
                import pyglossary.plugins.aard2_slob.writer as slob_writer
                slob_writer.cacheDir = str(self.cache_dir)
            except ImportError:
                pass
            self._pyglossary_available = True
            return True
        except ImportError:
            logger.warning("Warning: PyGlossary not installed. Install with: pip install pyglossary")
            logger.warning("Dictionary conversion will not be available.")
            self._pyglossary_available = False
            return False

    def clear_cache(self) -> None:
        """Clear SlobDict's PyGlossary conversion cache."""
        if self.cache_dir.exists():
            shutil.rmtree(self.cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _load_metadata(self) -> Dict[str, Dict[str, Any]]:
        """Load dictionary metadata from file."""
        if self.metadata_file.exists():
            try:
                with open(self.metadata_file, 'r') as f:
                    metadata: Dict[str, Dict[str, Any]] = json.load(f)
                    return metadata
            except (json.JSONDecodeError, IOError):
                return {}
        return {}

    def _save_metadata(self) -> None:
        """Save dictionary metadata to file."""
        with open(self.metadata_file, 'w') as f:
            json.dump(self.metadata, f, indent=2)

    def _validate_input_source(self, source_path: str) -> Path:
        """
        Validate that input source exists and is accessible.
        
        Args:
            source_path: Path to dictionary file or directory
            
        Returns:
            Validated Path object
            
        Raises:
            FileNotFoundError: If source doesn't exist
            ValueError: If source is not readable
        """
        source = Path(source_path).resolve()
        
        if not source.exists():
            raise FileNotFoundError(f"Source not found: {source_path}")
        
        if source.is_file():
            if source.stat().st_size == 0:
                raise ValueError(f"Source file is empty: {source_path}")
            try:
                with open(source, 'rb') as f:
                    f.read(1)
            except PermissionError:
                raise PermissionError(f"Permission denied reading file: {source_path}")
        elif source.is_dir():
            # For directories, check if readable
            try:
                list(source.iterdir())
            except PermissionError:
                raise PermissionError(f"Permission denied accessing directory: {source_path}")
        else:
            raise ValueError(f"Source is neither a file nor directory: {source_path}")
        
        return source

    def _convert_to_slob(
        self,
        source_path: Path,
        dest_path: Path,
        source_format: Optional[str] = None
    ) -> bool:
        """
        Convert a dictionary file/directory to SLOB format.
        
        Args:
            source_path: Path to source dictionary file or directory
            dest_path: Path to destination SLOB file
            source_format: Optional PyGlossary format name (e.g., 'StarDict', 'MDict')
            
        Returns:
            True if conversion successful
            
        Raises:
            RuntimeError: If conversion fails
        """
        if not self._pyglossary_available:
            raise RuntimeError("PyGlossary not available for conversion")
        
        try:
            from pyglossary.glossary_v2 import ConvertArgs, Glossary
            
            # Get size info for logging
            if source_path.is_file():
                file_size = source_path.stat().st_size
                file_size_mb = file_size / (1024 * 1024)
                size_info = f"({file_size_mb:.2f} MB)"
            else:
                size_info = "(directory)"
            
            format_info = f" [{source_format}]" if source_format else ""
            logger.debug(f"Converting {source_path.name} {size_info}{format_info} to SLOB...")
            
            glos = Glossary()
            
            # Build ConvertArgs
            inputFormat = "" if source_format is None else source_format
            convert_args = ConvertArgs(
                inputFilename=str(source_path),
                inputFormat=inputFormat,
                outputFilename=str(dest_path),
                outputFormat="Aard2Slob",
                sqlite=True,  # Use SQLite for memory efficiency
            )

            glos.convert(convert_args)
            
            output_size = dest_path.stat().st_size
            output_size_mb = output_size / (1024 * 1024)
            logger.debug(f"Conversion complete. Output: {output_size_mb:.2f} MB")
            
            return True
            
        except Exception as e:
            # Clean up partial output file
            try:
                if dest_path.exists():
                    dest_path.unlink()
            except Exception:
                pass
            raise

    def _copy_slob_file(self, source_path: Path, dest_path: Path) -> bool:
        """
        Copy a SLOB file directly (no conversion needed).
        
        Args:
            source_path: Path to source SLOB file
            dest_path: Path to destination SLOB file
            
        Returns:
            True if copy successful
            
        Raises:
            IOError: If copy fails
        """
        try:
            shutil.copy2(source_path, dest_path)
            
            # Verify copy integrity
            if source_path.stat().st_size != dest_path.stat().st_size:
                dest_path.unlink()
                raise IOError("Copy verification failed: file sizes don't match")
            
            return True
        except Exception as e:
            raise IOError(f"Failed to copy SLOB file: {e}")

    def import_dictionary(
        self,
        source_path: str,
        source_format: Optional[str] = None,
        output_name: Optional[str] = None
    ) -> Optional[str]:
        """
        Import a dictionary file/directory, converting to SLOB if needed.
        
        Supports any format recognized by PyGlossary.
        Transparently converts to SLOB or copies existing SLOB files.
        
        Args:
            source_path: Path to dictionary file or directory
            source_format: Optional PyGlossary format name (e.g., 'StarDict', 'MDict').
                          If not provided, will attempt auto-detection.
            output_name: Optional custom output filename (without extension).
                        If not provided, uses the source name.
                        
        Returns:
            Dictionary filename (*.slob) if successful, None on error
            
        Raises:
            FileNotFoundError: If source doesn't exist
            ValueError: If source is invalid
            PermissionError: If source is not accessible
            RuntimeError: If conversion fails
        """
        try:
            source = self._validate_input_source(source_path)
            
            # Determine output filename
            if output_name:
                slob_filename = output_name + '.slob'
            else:
                slob_filename = source.stem + '.slob'
            
            slob_dest = self.dicts_dir / slob_filename
            
            # Log format info
            format_info = f" (format: {source_format})" if source_format else ""
            logger.debug(f"Importing dictionary: {source.name}{format_info}")
            
            # Check if file already exists
            if slob_dest.exists():
                try:
                    metadata = self._extract_metadata(str(slob_dest), output_name or source.stem)
                except Exception as error:
                    if source == slob_dest.resolve():
                        raise RuntimeError(
                            f"Existing dictionary is not a valid SLOB file: {error or type(error).__name__}"
                        ) from error
                    logger.warning(
                        "Removing invalid existing dictionary output %s: %s",
                        slob_filename,
                        error or type(error).__name__,
                    )
                    slob_dest.unlink(missing_ok=True)
                    if self.metadata.pop(slob_filename, None) is not None:
                        self._save_metadata()
                else:
                    if slob_filename not in self.metadata:
                        metadata['enabled'] = True
                        self.metadata[slob_filename] = metadata
                        self._save_metadata()
                    logger.info("Dictionary already imported: %s", slob_filename)
                    return slob_filename
            
            # Detect if source is already SLOB
            is_slob_source = False
            if source.is_file() and source.suffix.lower() == '.slob':
                is_slob_source = True
            
            # Convert or copy to SLOB
            if is_slob_source:
                logger.debug(f"Copying SLOB file: {source.name}")
                self._copy_slob_file(source, slob_dest)
            else:
                logger.debug(f"Converting to SLOB{' using format: ' + source_format if source_format else ''}...")
                self._convert_to_slob(source, slob_dest, source_format)
            
            # Extract metadata from the SLOB file
            try:
                metadata = self._extract_metadata(str(slob_dest), output_name or source.stem)
            except Exception as e:
                had_metadata = self.metadata.pop(slob_filename, None) is not None
                slob_dest.unlink(missing_ok=True)
                if had_metadata:
                    self._save_metadata()
                reason = str(e) or type(e).__name__
                raise RuntimeError(
                    f"Imported file is incomplete or invalid: {reason}"
                ) from e

            self.metadata[slob_filename] = metadata
            self.metadata[slob_filename]['enabled'] = True
            self._save_metadata()
            logger.debug("✓ Successfully imported: %s", slob_filename)
            
            return slob_filename
            
        except FileNotFoundError as e:
            logger.warning(f"FileNotFoundError: {e}")
            raise
        except ValueError as e:
            logger.warning(f"ValueError: {e}")
            raise
        except PermissionError as e:
            logger.warning(f"PermissionError: {e}")
            raise
        except RuntimeError as e:
            logger.warning(f"RuntimeError: {e}")
            raise
        except Exception as e:
            logger.exception("Unexpected error importing dictionary")
            raise

    def import_catalog_dictionary(self, dictionary, catalog_source: str) -> Optional[str]:
        """Download, verify, and import a catalog dictionary."""
        digest = hashlib.new(dictionary.hash_algo.lower().replace("-", ""))
        parsed_url = urlparse(dictionary.url)
        compression = dictionary.compression or ""
        dictionary_type = dictionary.type
        is_slob = isinstance(dictionary_type, str) and dictionary_type.casefold() == "slob"
        suffix = Path(parsed_url.path).suffix
        if is_slob and not compression:
            suffix = ".slob"
        safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", dictionary.id).strip("._") or "dictionary"
        hash_suffix = hashlib.sha256(dictionary.hash.encode("utf-8")).hexdigest()[:16]
        output_name = f"{safe_name}-{dictionary.version}-{hash_suffix or 'catalog'}"

        with tempfile.NamedTemporaryFile(prefix="slobdict-catalog-", suffix=suffix, delete=False) as tmp_file:
            temp_path = Path(tmp_file.name)
        try:
            size = 0
            request = urllib.request.Request(dictionary.url)
            with urllib.request.urlopen(request, timeout=60) as response, temp_path.open('wb') as output:
                content_length = response.headers.get('Content-Length')
                if content_length is not None:
                    try:
                        reported_size = int(content_length)
                    except ValueError:
                        # Ignore malformed Content-Length; enforce the limit while streaming.
                        reported_size = None
                    if reported_size is not None and reported_size > dictionary.size:
                        raise ValueError(
                            f"Downloaded size exceeds catalog size: "
                            f"expected {dictionary.size}, server reports {reported_size}"
                        )
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    if size + len(chunk) > dictionary.size:
                        raise ValueError(
                            f"Downloaded size exceeds catalog size: expected {dictionary.size}"
                        )
                    size += len(chunk)
                    digest.update(chunk)
                    output.write(chunk)

            if size != dictionary.size:
                raise ValueError(f"Downloaded size mismatch: expected {dictionary.size}, got {size}")
            expected_hash = dictionary.hash
            if re.fullmatch(r"[A-Fa-f0-9]+", expected_hash) and len(expected_hash) == digest.digest_size * 2:
                expected_bytes = bytes.fromhex(expected_hash)
            else:
                padded_hash = expected_hash + "=" * (-len(expected_hash) % 4)
                expected_bytes = base64.b64decode(padded_hash, validate=True)
            if digest.digest() != expected_bytes:
                raise ValueError("Downloaded dictionary hash does not match catalog")

            if compression in ("zip", "tar.gz", "tar.bz2", "deb"):
                with tempfile.TemporaryDirectory(prefix="slobdict-dict-") as extraction_dir:
                    extraction_root = Path(extraction_dir).resolve()
                    if compression == "zip":
                        with zipfile.ZipFile(temp_path) as archive:
                            members = (
                                (member.filename, member, member.is_dir(),
                                 stat.S_ISLNK(member.external_attr >> 16))
                                for member in archive.infolist()
                            )
                            for member_name, member, is_directory, is_symlink in members:
                                destination = (extraction_root / member_name).resolve()
                                try:
                                    destination.relative_to(extraction_root)
                                except ValueError as e:
                                    raise ValueError("Catalog archive contains an unsafe path") from e
                                if is_symlink:
                                    raise ValueError("Catalog archive contains a symbolic link")
                                relative_member_path = destination.relative_to(extraction_root)
                                if _is_archive_metadata(relative_member_path):
                                    continue
                                if is_directory:
                                    destination.mkdir(parents=True, exist_ok=True)
                                else:
                                    destination.parent.mkdir(parents=True, exist_ok=True)
                                    with archive.open(member) as source, destination.open("wb") as output:
                                        shutil.copyfileobj(source, output)
                    else:
                        tar_path = (
                            _extract_deb_data_archive(temp_path, extraction_root)
                            if compression == "deb" else temp_path
                        )
                        tar_mode = "r:*"
                        with tarfile.open(tar_path, mode=tar_mode) as archive:
                            for member in archive:
                                destination = (extraction_root / member.name).resolve()
                                try:
                                    destination.relative_to(extraction_root)
                                except ValueError as e:
                                    raise ValueError("Catalog archive contains an unsafe path") from e
                                relative_member_path = destination.relative_to(extraction_root)
                                if _is_archive_metadata(relative_member_path):
                                    continue
                                if member.isdir():
                                    destination.mkdir(parents=True, exist_ok=True)
                                elif member.isfile():
                                    destination.parent.mkdir(parents=True, exist_ok=True)
                                    source = archive.extractfile(member)
                                    if source is None:
                                        raise ValueError(
                                            f"Could not read catalog archive member: {member.name}"
                                        )
                                    with source, destination.open("wb") as output:
                                        shutil.copyfileobj(source, output)
                                else:
                                    raise ValueError(
                                        "Catalog archive contains an unsupported link or special file"
                                    )

                    files = [
                        child for child in extraction_root.rglob("*")
                        if child.is_file() and not _is_archive_metadata(
                            child.relative_to(extraction_root)
                        )
                    ]
                    if dictionary.path:
                        relative_path = Path(dictionary.path)
                        payload_path = (extraction_root / relative_path).resolve()
                        try:
                            payload_path.relative_to(extraction_root)
                        except ValueError as e:
                            raise ValueError("Catalog archive path is unsafe") from e
                        if not payload_path.exists():
                            raise ValueError(f"Catalog archive path was not found: {dictionary.path}")
                    elif len(files) == 1:
                        payload_path = files[0]
                    else:
                        raise ValueError(
                            f"{compression.upper()} contains multiple files; "
                            "catalog entry must specify path"
                        )

                    if is_slob:
                        filename = self._import_catalog_slob(payload_path, output_name)
                    else:
                        filename = self.import_dictionary(
                            str(payload_path),
                            source_format=dictionary_type or None,
                            output_name=output_name,
                        )
            else:
                if is_slob:
                    filename = self._import_catalog_slob(temp_path, output_name)
                else:
                    filename = self.import_dictionary(
                        str(temp_path),
                        source_format=dictionary_type or None,
                        output_name=output_name,
                    )
            if filename:
                self.metadata[filename].update({
                    "label": dictionary.name,
                    "catalog_source": catalog_source,
                    "catalog_dictionary_id": dictionary.id,
                    "catalog_lang": dictionary.lang,
                    "catalog_category": dictionary.category,
                    "catalog_copyright": dictionary.copyright,
                    "catalog_size": dictionary.size,
                    "catalog_version": dictionary.version,
                    "catalog_hash": dictionary.hash,
                    "catalog_hash_algo": dictionary.hash_algo,
                    "catalog_url": dictionary.url,
                })
                self._save_metadata()
            return filename
        finally:
            temp_path.unlink(missing_ok=True)

    def _import_catalog_slob(self, source_path: Path, output_name: str) -> str:
        """Copy a catalog SLOB directly, without invoking PyGlossary."""
        filename = f"{output_name}.slob"
        destination = self.dicts_dir / filename
        if not destination.exists():
            self._copy_slob_file(source_path, destination)
        try:
            metadata = self._extract_metadata(str(destination), output_name)
        except Exception:
            destination.unlink(missing_ok=True)
            had_metadata = self.metadata.pop(filename, None) is not None
            if had_metadata:
                self._save_metadata()
            raise
        metadata['enabled'] = True
        self.metadata[filename] = metadata
        self._save_metadata()
        return filename

    def _extract_metadata(self, dict_path: str, stem: str) -> Dict[str, Any]:
        """
        Extract metadata from a slob file.
        
        Args:
            dict_path: Path to the .slob file
            stem: Filename stem for fallback label
            
        Returns:
            Dictionary containing metadata
            
        Raises:
            Exception: If metadata extraction fails
        """
        from .slob import open as slob_open
        from ..utils import slob_tags
        
        with slob_open(dict_path) as dictionary:
            metadata = {
                'id': dictionary.id,
                'blob_count': dictionary.blob_count
            }
            metadata.update(dictionary.tags)
            
            if slob_tags.TAG_LABEL not in metadata:
                metadata[slob_tags.TAG_LABEL] = stem
            
            return metadata

    def delete_dictionary(self, filename: str) -> bool:
        """
        Delete a dictionary.
        
        Args:
            filename: Name of the dictionary file
            
        Returns:
            True if successful, False otherwise
        """
        try:
            dict_path = self.dicts_dir / filename
            if dict_path.exists():
                dict_path.unlink()
            
            if filename in self.metadata:
                del self.metadata[filename]
                self._save_metadata()
            
            logger.debug(f"Deleted dictionary: {filename}")
            return True
        except Exception as e:
            logger.warning(f"Error deleting dictionary: {e}")
            return False

    def set_dictionary_enabled(self, filename: str, enabled: bool) -> bool:
        """
        Enable or disable a dictionary.
        
        Args:
            filename: Name of the dictionary file
            enabled: True to enable, False to disable
            
        Returns:
            True if successful, False otherwise
        """
        try:
            if filename in self.metadata:
                self.metadata[filename]['enabled'] = enabled
                self._save_metadata()
                status = "enabled" if enabled else "disabled"
                logger.debug(f"Dictionary {status}: {filename}")
                return True
            return False
        except Exception as e:
            logger.warning(f"Error updating dictionary status: {e}")
            return False

    def get_dictionaries(self) -> List[Dict[str, Any]]:
        """
        Get list of all dictionaries with their metadata.
        
        Returns:
            List of dictionaries with metadata
        """
        dictionaries = []
        for filename, meta in self.metadata.items():
            dict_path = self.dicts_dir / filename
            if dict_path.exists():
                meta['filename'] = filename
                meta['path'] = str(dict_path)
                dictionaries.append(meta)
        
        return dictionaries

    def get_dictionary_info(self, filename: str) -> Optional[Dict[str, Any]]:
        """
        Get information about a specific dictionary.
        
        Args:
            filename: Name of the dictionary file
            
        Returns:
            Dictionary metadata or None
        """
        return self.metadata.get(filename)

    def get_supported_formats(self) -> Dict[str, str]:
        """
        Get list of supported input formats for conversion.
        
        Reads from pyglossary_input_fmts.json in the same directory.
        
        Returns:
            Dictionary mapping format keys to format names
        """
        if not self._pyglossary_available:
            return {}

        try:
            from pyglossary.glossary_v2 import Glossary

            result = {}
            for name in Glossary.readFormats:
                extensions = Glossary.plugins[name].extensions
                description = Glossary.plugins[name].description
                if not description:
                    description = name
                if '(' not in description and len(extensions) > 0:
                    value = description + "(" + ', '.join(extensions) + ")"
                else:
                    value = description
                result[name] = value

            return result
        except FileNotFoundError:
            logger.warning("Warning: pyglossary_input_fmts.json not found")
            return {}
        except json.JSONDecodeError:
            logger.warning("Warning: Invalid JSON in pyglossary_input_fmts.json")
            return {}
        except Exception as e:
            logger.warning(f"Warning: Could not load formats: {e}")
            return {}
