"""Resolve Flet storage directories, the SQLite file, and ``csv_files/``.

``FilePathManager`` is initialized once at application startup. The database
file sits beside ``csv_files/``, not inside it, so a catalog scan cannot treat
it as a learning set. TTS audio cache lives under ``tts_cache/``. Prefer these
helpers over hard-coded absolute paths.
"""

import os


class FilePathManager:
    """Manage application storage paths for CSV catalogs and learning sets.

    Reads ``FLET_APP_STORAGE_DATA`` and ``FLET_APP_STORAGE_TEMP`` from the
    environment. When the data root is unset, ``csv_files`` resolution falls
    back to the process current working directory.
    """

    _data_dir = os.getenv("FLET_APP_STORAGE_DATA")
    _temp_dir = os.getenv("FLET_APP_STORAGE_TEMP")
    _initialized = False

    @classmethod
    def initialize(cls) -> None:
        """Create the CSV directory if needed and mark the manager ready.

        Safe to call more than once; later calls are no-ops.
        """
        if cls._initialized:
            return

        if cls._data_dir:
            cls._csv_dir = os.path.join(cls._data_dir, "csv_files")
            os.makedirs(cls._csv_dir, exist_ok=True)
        else:
            # If environment variable is not available (e.g., in web mode),
            # use the current directory
            cls._csv_dir = os.getcwd()

        cls._initialized = True

    @classmethod
    def get_csv_path(cls, file_name: str) -> str:
        """Return the absolute path for a set CSV basename or path.

        Args:
            file_name: Set file basename (for example ``animals_words.csv``)
                or an absolute path already under the CSV directory.

        Returns:
            Absolute path to use for load or save.
        """
        cls.initialize()
        if cls._data_dir and os.path.dirname(file_name):
            csv_dir = os.path.realpath(cls._csv_dir)
            candidate = os.path.realpath(file_name)
            try:
                if os.path.commonpath([csv_dir, candidate]) == csv_dir and candidate != csv_dir:
                    return candidate
            except ValueError:
                pass
        basename = os.path.basename(file_name)
        if basename in ("", ".", ".."):
            raise ValueError(f"Invalid CSV file name: {file_name!r}")
        return os.path.join(cls._csv_dir, basename)

    @classmethod
    def get_files_data_path(cls) -> str:
        """Return the absolute path of the set catalog ``files.csv``."""
        cls.initialize()
        return os.path.join(cls._csv_dir, "files.csv")

    @classmethod
    def get_data_dir(cls) -> str | None:
        """Return ``FLET_APP_STORAGE_DATA``, or ``None`` when unset."""
        cls.initialize()
        return cls._data_dir

    @classmethod
    def get_temp_dir(cls) -> str | None:
        """Return ``FLET_APP_STORAGE_TEMP``, or ``None`` when unset."""
        cls.initialize()
        return cls._temp_dir

    @classmethod
    def get_csv_dir(cls) -> str:
        """Return the directory that holds set CSVs and ``files.csv``."""
        cls.initialize()
        return cls._csv_dir

    @classmethod
    def get_db_path(cls) -> str:
        """Return the SQLite file path beside ``csv_files/``, not inside it.

        When ``FLET_APP_STORAGE_DATA`` is set, the file is
        ``<data>/learning.sqlite`` and the CSVs are ``<data>/csv_files/``.
        """
        cls.initialize()
        if cls._data_dir:
            return os.path.join(cls._data_dir, "learning.sqlite")
        parent = os.path.dirname(cls._csv_dir)
        if not parent:
            parent = cls._csv_dir
        return os.path.join(parent, "learning.sqlite")

    @classmethod
    def get_tts_cache_dir(cls) -> str:
        """Return the directory for persisted TTS MP3 files.

        Uses ``FLET_APP_STORAGE_DATA/tts_cache`` when the data root is set so
        cache survives app restarts. Falls back to ``<cwd>/tts_cache`` when
        the data root is unset (for example web mode).

        Returns:
            Absolute path to the TTS cache directory. Created if missing.
        """
        cls.initialize()
        if cls._data_dir:
            path = os.path.join(cls._data_dir, "tts_cache")
        else:
            path = os.path.join(os.getcwd(), "tts_cache")
        os.makedirs(path, exist_ok=True)
        return path
