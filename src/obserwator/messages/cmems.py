"""Messages of Copernicus Marine's provider ``CMEMS`` (ADR-047): its parsers and adapter."""

from obserwator.messages import Text

MESSAGES = {
    "bad_content": Text(
        "{filename} ({where}): {problem}",
        "{filename} ({where}): {problem}",
    ),
    "not_utf8": Text("it is no UTF-8 text", "to nie jest tekst UTF-8"),
    "not_number": Text("{value} is no number", "{value} nie jest liczbą"),
    "platform_header": Text(
        "the header of the platform list (platform_code, date_creation, …, "
        "last_date_observation) is missing or changed",
        "brak nagłówka listy platform (platform_code, date_creation, …, "
        "last_date_observation) albo jest zmieniony",
    ),
    "field_count": Text(
        "{count} fields instead of {expected}",
        "{count} pól zamiast {expected}",
    ),
    "platform_code": Text(
        "{code} is no platform code (letters, digits and hyphens, up to 32)",
        "{code} nie jest kodem platformy (litery, cyfry i łączniki, do 32)",
    ),
    "not_listing": Text(
        "it is no S3 listing (ListBucketResult)",
        "to nie jest lista plików S3 (ListBucketResult)",
    ),
    "listing_entry": Text(
        "an entry without its key, size or time",
        "wpis bez klucza, rozmiaru albo czasu",
    ),
    "not_netcdf": Text(
        "it is no NetCDF file that can be read",
        "to nie jest czytelny plik NetCDF",
    ),
    "no_time": Text("the file has no TIME variable", "plik nie ma zmiennej TIME"),
    "time_units": Text(
        "TIME is not given in days since a date",
        "TIME nie jest podany w dniach od daty",
    ),
    "other_unit": Text(
        "the values are in {unit!r}, not in {expected!r}",
        "wartości są w {unit!r}, a nie w {expected!r}",
    ),
    "needs_extra": Text(
        "Reading Copernicus Marine's NetCDF files needs the package netCDF4",
        "Odczyt plików NetCDF Copernicus Marine wymaga pakietu netCDF4",
    ),
    "hint_extra": Text(
        "Install the extra (netCDF4): {install}",
        "Zainstaluj dodatek (netCDF4): {install}",
    ),
    "files_from_listing": Text(
        "The files of {key} are named by the S3 listing of their directories: store "
        "sync of a raw root downloads them",
        "Pliki zbioru {key} wskazuje lista S3 ich katalogów: wskazują je i pobierają "
        "store sync surowego magazynu",
    ),
}
