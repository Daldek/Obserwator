"""
Public data models for IMGW data.

These models provide type-safe access to data returned by IMGW APIs.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from numbers import Real
from typing import Any, ClassVar, Literal, cast

from pydantic import BaseModel, Field, computed_field

from obserwator._install import install_command
from obserwator.datasets import Kind
from obserwator.exceptions import ObserwatorValidationError
from obserwator.messages import message

Flag = Literal["value", "missing", "no_phenomenon", "accumulated", "provider_error"]
Precision = Literal["year", "month", "day", "hour", "minute"]
"""How exactly a provider gives the time of an extremum (ADR-059)."""
Tier = Literal["verified", "telemetry", "operational"]
"""What a point of a sub-daily series is (ADR-030 D1, ADR-031): the tier of its input."""


@dataclass(frozen=True)
class Measurement:
    """
    Single measured value with its data-quality flag.

    Attributes
    ----------
    value : float or None
        Measured value; None when missing or known to be wrong, ``0`` for
        ``"no_phenomenon"``.
    flag : {"value", "missing", "no_phenomenon", "accumulated", "provider_error"}
        ``"value"`` for a regular measurement, ``"missing"`` for no data,
        ``"no_phenomenon"`` when the phenomenon did not occur,
        ``"accumulated"`` for a sum covering preceding missing days,
        ``"provider_error"`` in a series where the provider published a value
        known to be wrong (ADR-059): no value.
    quality : int or None, optional
        ČHMÚ ``QUALITY`` code 0-5 (0 good, 1 suspect, 2 poor, 3 estimated,
        4 missing, 5 unknown), kept as published; it never changes ``value``
        or ``flag``. None when the source publishes no quality (IMGW-PIB,
        ČHMÚ hydrology) or leaves it empty.
    source_flag : str or None, optional
        ČHMÚ ``FLAG`` verbatim, also codes outside the ČHMÚ dictionary (e.g.
        ``"T"`` unmeasurable trace of precipitation, ``"M"`` manual gauge);
        None when absent.
    tier : {"verified", "telemetry", "operational"} or None, optional
        The tier of the input a value of a sub-daily series came from (ADR-031):
        a higher tier replaces a lower one per station, variable and hour; None
        without a value and for every other series (an optional field of
        ``obserwator-record/1``, written only when set).
    """

    value: float | None
    flag: Flag
    quality: int | None = None
    source_flag: str | None = None
    tier: Tier | None = field(default=None, metadata={"omit_none": True})


@dataclass(frozen=True)
class NormalizedRecord:
    """
    Dataset-independent record of one station and one time unit.

    Attributes
    ----------
    station_code : str
        Station code: nine IMGW-PIB digits or a ČHMÚ WIGOS identifier
        (e.g. ``"0-203-1-001000"``).
    dataset : str
        Full dataset key, e.g. ``"pl.imgw.hydro_daily"`` or
        ``"cz.chmu.hydro_daily"``.
    date : date
        Calendar start of the time unit (day, first day of the month or
        start of the half-year period); the UTC day of an hour.
    hydro_year : int
        Hydrological year (November-October) of the unit.
    period : {"winter", "summer", "annual"} or None
        Half-year period for semi-annual data, None otherwise.
    measurements : Mapping of str to Measurement
        Values keyed by variable code, only for columns physically present
        in the input.
    attributes : Mapping of str to str or None, optional
        Qualitative attributes kept as text, e.g. ``"precip_type"``.
    extrema_dates : Mapping of str to tuple of (datetime or None, datetime or None), optional
        Start and end time of an extremum, keyed by variable column, e.g.
        ``"Q_max"``. When IMGW publishes several occurrences of the same
        extremum value, the earliest start and the latest end.
    extrema_occurrences : Mapping of str to int, optional
        Number of IMGW rows (occurrences of the extremum) merged into the
        value of a semi-annual column, keyed like ``extrema_dates``.
    extrema_precision : Mapping of str to tuple of (str or None, str or None) or None, optional
        How exactly the provider gives the start and the end of
        ``extrema_dates``: ``"year"``, ``"month"``, ``"day"``, ``"hour"`` or
        ``"minute"``; what it does not give is the first of the unit (a month
        alone its first day, 00:00). None where it is not known (a series built
        before ADR-059) and for other units (an optional field of
        ``obserwator-record/1``, written only when set).
    time : datetime or None, optional
        The start of the hour of a sub-daily series (UTC, ADR-031); None for
        every other unit (an optional field of ``obserwator-record/1``,
        written only when set).
    """

    SCHEMA: ClassVar[str] = "obserwator-record/1"

    station_code: str
    dataset: str
    date: date
    hydro_year: int
    period: Literal["winter", "summer", "annual"] | None
    measurements: Mapping[str, Measurement]
    attributes: Mapping[str, str | None] = field(default_factory=dict)
    extrema_dates: Mapping[str, tuple[datetime | None, datetime | None]] = field(
        default_factory=dict
    )
    extrema_occurrences: Mapping[str, int] = field(default_factory=dict)
    time: datetime | None = field(default=None, metadata={"omit_none": True})
    extrema_precision: (
        Mapping[str, tuple[Precision | None, Precision | None]] | None
    ) = field(default=None, metadata={"omit_none": True})


# The 27 probabilities [%] of every PMAXTP table, the same for each duration (measured
# on the real API). IMGW writes the keys of the tables as plain numbers, so a
# whole percentage has no decimal point ("1", not "1.0"): it is an ``int`` here and the
# key is ``str(value)``.
_PMAXTP_PROBABILITIES: tuple[float, ...] = (
    0.01,
    0.02,
    0.03,
    0.05,
    0.1,
    0.2,
    0.3,
    0.5,
    1,
    2,
    3,
    5,
    10,
    20,
    30,
    40,
    50,
    60,
    70,
    80,
    90,
    95,
    98,
    98.5,
    99,
    99.5,
    99.9,
)
_PROBABILITY_KEYS: Mapping[float, str] = {
    value: str(value) for value in _PMAXTP_PROBABILITIES
}


def _probability_key(probability_percent: float) -> str:
    """
    Key of a probability in the PMAXTP tables.

    ``50`` and ``50.0`` are the same percentage and give ``"50"``; a number that is
    not one of the published probabilities (also ``nan``, a ``bool`` or a value that
    is no number) is refused instead of reading as an absent value.

    Raises
    ------
    ObserwatorValidationError
        If ``probability_percent`` is not a published probability
        (``details`` ``option``, ``value`` and ``allowed``).
    """
    key = (
        _PROBABILITY_KEYS.get(cast(float, probability_percent))
        if isinstance(probability_percent, Real)
        and not isinstance(probability_percent, bool)
        else None
    )
    if key is None:
        raise ObserwatorValidationError(
            message(
                "models.unknown_pmaxtp_probability_allowed",
                probability=probability_percent,
                allowed=", ".join(_PROBABILITY_KEYS.values()),
            ),
            details={
                "option": "probability_percent",
                "value": str(probability_percent),
                "allowed": list(_PMAXTP_PROBABILITIES),
            },
        )
    return key


def _quantile(
    table: Mapping[str, Mapping[str, float]],
    duration_minutes: int,
    probability_percent: float,
) -> float | None:
    """Read one cell of a PMAXTP table; None when the duration or value is absent."""
    probability_key = _probability_key(probability_percent)
    return table.get(str(duration_minutes), {}).get(probability_key)


class PMaXTPData(BaseModel):
    """
    PMAXTP precipitation quantiles for all durations and probabilities.

    Each attribute is a nested dict of the form
    ``{duration: {probability: value}}``, where both keys are plain numbers
    written as strings: durations in minutes (5, 10, 15, 30, 45, 60, 90, 120,
    180, 360, 720, 1080, 1440, 2160, 2880 and 4320) and probabilities in
    percent, 27 values from ``"0.01"`` to ``"99.9"`` (``"1"``, ``"50"``,
    ``"98.5"``; a whole percentage has no decimal point). The accessors
    ``get_precipitation``, ``get_confidence_bound`` and
    ``get_estimation_error`` take the probability as a number, ``50`` or
    ``0.01``, and refuse a number that is not one of the 27.

    Attributes
    ----------
    ks : dict of str to dict of str to float
        Precipitation quantiles [mm].
    sg : dict of str to dict of str to float
        Upper confidence bounds [mm].
    rb : dict of str to dict of str to float
        Estimation errors [mm].

    Examples
    --------
    >>> data.ks["15"]["50"]  # 15-min precipitation, 50% probability
    5.1
    """

    ks: dict[str, dict[str, float]] = Field(
        default_factory=dict,
        description="Maximum precipitation quantiles [mm]",
    )
    sg: dict[str, dict[str, float]] = Field(
        default_factory=dict,
        description="Upper confidence bounds [mm]",
    )
    rb: dict[str, dict[str, float]] = Field(
        default_factory=dict,
        description="Quantile estimation errors [mm]",
    )

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> PMaXTPData:
        """Parse raw API response into PMaXTPData."""
        # API returns data nested under "data" key
        if "data" in data:
            data = data["data"]
        return cls(
            ks=data.get("ks", {}),
            sg=data.get("sg", {}),
            rb=data.get("rb", {}),
        )

    def get_precipitation(
        self,
        duration_minutes: int,
        probability_percent: float,
    ) -> float | None:
        """
        Get precipitation value for given duration and probability.

        Parameters
        ----------
        duration_minutes : int
            Duration in minutes (5, 10, 15, 30, 45, 60, 90, 120, 180, 360, 720,
            1080, 1440, 2160, 2880 or 4320).
        probability_percent : float
            Probability in percent, one of the 27 published values: 0.01, 0.02,
            0.03, 0.05, 0.1, 0.2, 0.3, 0.5, 1, 2, 3, 5, 10, 20, 30, 40, 50, 60,
            70, 80, 90, 95, 98, 98.5, 99, 99.5 or 99.9. ``50`` and ``50.0`` are
            the same percentage.

        Returns
        -------
        float or None
            Precipitation in mm, or None if the data holds no value for the
            duration and probability.

        Raises
        ------
        ObserwatorValidationError
            If ``probability_percent`` is not one of the published values
            (``details`` ``option``, ``value`` and ``allowed``).

        Examples
        --------
        >>> data.get_precipitation(15, 50)
        5.1
        """
        return _quantile(self.ks, duration_minutes, probability_percent)

    def get_confidence_bound(
        self,
        duration_minutes: int,
        probability_percent: float,
    ) -> float | None:
        """
        Get upper confidence bound for given duration and probability.

        Takes and refuses the same values as `get_precipitation`.
        """
        return _quantile(self.sg, duration_minutes, probability_percent)

    def get_estimation_error(
        self,
        duration_minutes: int,
        probability_percent: float,
    ) -> float | None:
        """
        Get estimation error for given duration and probability.

        Takes and refuses the same values as `get_precipitation`.
        """
        return _quantile(self.rb, duration_minutes, probability_percent)

    def to_dataframe(self) -> Any:
        """
        Convert to pandas DataFrame.

        Requires pandas to be installed.

        Returns
        -------
        pandas.DataFrame
            DataFrame with columns: duration, probability, ks_mm, sg_mm, rb_mm.

        Raises
        ------
        ImportError
            If pandas is not installed.
        """
        try:
            import pandas as pd
        except ImportError as e:
            raise ImportError(
                message("models.pandas_required", install=install_command("pandas"))
            ) from e

        rows = []
        for duration, probs in self.ks.items():
            for prob, value in probs.items():
                rows.append(
                    {
                        "duration": duration,
                        "probability": prob,
                        "ks_mm": value,
                        "sg_mm": self.sg.get(duration, {}).get(prob),
                        "rb_mm": self.rb.get(duration, {}).get(prob),
                    }
                )
        return pd.DataFrame(rows)


class PMaXTPResult(BaseModel):
    """Complete PMAXTP result with metadata."""

    SCHEMA: ClassVar[str] = "obserwator-pmaxtp-result/1"

    method: str = Field(description="Calculation method: POT or AMP")
    latitude: float = Field(description="Latitude of the point (WGS84)")
    longitude: float = Field(description="Longitude of the point (WGS84)")
    data: PMaXTPData = Field(description="PMAXTP precipitation data (ks, sg, rb)")
    edition: str | None = Field(
        default=None,
        description=(
            "Edition of the PMAXTP atlas: the years of the series its values come "
            "from, e.g. 1996-2025"
        ),
    )
    fetched_at: str | None = Field(
        default=None,
        description="When IMGW-PIB gave the values (UTC, ISO 8601 with Z)",
    )
    source: Literal["live", "kept", "store"] | None = Field(
        default=None,
        description=(
            "Where the values were read: live (IMGW-PIB just gave them), kept (an "
            "answer kept of the same grid cell) or store (the cell in the raw root)"
        ),
    )


class HydroCurrentData(BaseModel):
    """
    Current hydrological measurement from IMGW API.

    Data comes from: https://danepubliczne.imgw.pl/api/data/hydro

    IMGW-PIB keeps publishing the last flow of a station after it stops
    computing new ones (e.g. canalized reaches of the Odra since the flood of
    September 2024), next to a current water level; `flow_stale` tells such a
    flow from a current one.
    """

    SCHEMA: ClassVar[str] = "obserwator-hydro-current/1"
    FLOW_STALE_AFTER: ClassVar[timedelta] = timedelta(hours=3)

    station_code: str = Field(description="Station code")
    station_name: str = Field(description="Station name")
    river: str | None = Field(default=None, description="River name")
    province: str | None = Field(default=None, description="Voivodeship")
    latitude: float | None = Field(default=None, description="Latitude (WGS84)")
    longitude: float | None = Field(default=None, description="Longitude (WGS84)")
    water_level_cm: float | None = Field(default=None, description="Water level [cm]")
    water_level_date: str | None = Field(
        default=None, description="Date of the water level measurement (UTC)"
    )
    flow_m3s: float | None = Field(default=None, description="Flow [m³/s]")
    flow_date: str | None = Field(
        default=None, description="Date of the flow measurement (UTC)"
    )
    water_temp_c: float | None = Field(
        default=None, description="Water temperature [°C]"
    )
    water_temp_date: str | None = Field(
        default=None, description="Date of the water temperature measurement (UTC)"
    )
    ice_phenomenon: str | None = Field(default=None, description="Ice phenomenon code")
    ice_phenomenon_date: str | None = Field(
        default=None, description="Date of the ice phenomenon observation (UTC)"
    )
    overgrowth: str | None = Field(default=None, description="Overgrowth code")
    overgrowth_date: str | None = Field(
        default=None, description="Date of the overgrowth observation (UTC)"
    )

    @computed_field(  # type: ignore[prop-decorator]
        description=(
            "Whether the flow was measured more than 3 hours before the water "
            "level (IMGW-PIB still publishes the last flow of a station that no "
            "longer computes one); None without a flow or without both dates"
        )
    )
    @property
    def flow_stale(self) -> bool | None:
        """
        Whether the flow is older than the water level by more than 3 hours.

        Returns
        -------
        bool or None
            True when `flow_date` precedes `water_level_date` by more than
            `FLOW_STALE_AFTER`; None without a flow or when either date is
            missing or unreadable.
        """
        if self.flow_m3s is None:
            return None
        level_at = _api_datetime(self.water_level_date)
        flow_at = _api_datetime(self.flow_date)
        if level_at is None or flow_at is None:
            return None
        return level_at - flow_at > self.FLOW_STALE_AFTER

    @computed_field(description="Flow [m³/s]")  # type: ignore[prop-decorator]
    @property
    def flow_m3_per_s(self) -> float | None:
        """The present name of `flow_m3s`, which goes in 4.0.0 (ADR-069)."""
        return self.flow_m3s

    @computed_field(description="Water temperature [°C]")  # type: ignore[prop-decorator]
    @property
    def water_temp_degc(self) -> float | None:
        """The present name of `water_temp_c`, which goes in 4.0.0 (ADR-069)."""
        return self.water_temp_c

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> HydroCurrentData:
        """
        Parse one record of the IMGW hydro endpoint.

        Parameters
        ----------
        data : dict
            Record with the API keys (``id_stacji``, ``stacja``, ``lat``,
            ``lon``, ``stan_wody``, ...).

        Returns
        -------
        HydroCurrentData
            Parsed measurement; unparsable numbers become None, as does a location at
            0°, 0° (IMGW-PIB's mark of a station without one).
        """
        latitude, longitude = _api_point(data)
        return cls(
            station_code=data.get("id_stacji", ""),
            station_name=data.get("stacja", ""),
            river=data.get("rzeka"),
            province=data.get("wojewodztwo", data.get("województwo")),
            latitude=latitude,
            longitude=longitude,
            water_level_cm=_safe_float(data.get("stan_wody")),
            water_level_date=data.get("stan_wody_data_pomiaru"),
            flow_m3s=_safe_float(data.get("przeplyw")),
            flow_date=data.get("przeplyw_data", data.get("przeplyw_data_pomiaru")),
            water_temp_c=_safe_float(data.get("temperatura_wody")),
            water_temp_date=data.get("temperatura_wody_data_pomiaru"),
            ice_phenomenon=data.get("zjawisko_lodowe"),
            ice_phenomenon_date=data.get("zjawisko_lodowe_data_pomiaru"),
            overgrowth=data.get("zjawisko_zarastania"),
            overgrowth_date=data.get("zjawisko_zarastania_data_pomiaru"),
        )


def _api_point(data: Mapping[str, Any]) -> tuple[float | None, float | None]:
    """The latitude and longitude of a record of the IMGW API; None for 0°, 0°."""
    latitude, longitude = _safe_float(data.get("lat")), _safe_float(data.get("lon"))
    return (None, None) if latitude == longitude == 0 else (latitude, longitude)


def _api_datetime(text: str | None) -> datetime | None:
    """A measurement time of the IMGW API (``YYYY-MM-DD HH:MM:SS``, UTC), or None."""
    if not text:
        return None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


class MeteoCurrentData(BaseModel):
    """
    Current measurement of an automatic meteorological station from IMGW API.

    Data comes from: https://danepubliczne.imgw.pl/api/data/meteo

    IMGW-PIB keeps publishing the last value of a sensor that stopped, days or years
    old, so each value has its own date.
    """

    SCHEMA: ClassVar[str] = "obserwator-meteo-current/1"

    station_code: str = Field(description="Station code")
    station_name: str = Field(description="Station name")
    latitude: float | None = Field(default=None, description="Latitude (WGS84)")
    longitude: float | None = Field(default=None, description="Longitude (WGS84)")
    air_temp_c: float | None = Field(default=None, description="Air temperature [°C]")
    air_temp_date: str | None = Field(
        default=None, description="Date of the air temperature measurement (UTC)"
    )
    wind_speed_ms: float | None = Field(
        default=None, description="Mean wind speed [m/s]"
    )
    wind_speed_date: str | None = Field(
        default=None, description="Date of the wind speed measurement (UTC)"
    )
    humidity_percent: float | None = Field(
        default=None, description="Relative humidity [%]"
    )
    humidity_date: str | None = Field(
        default=None, description="Date of the humidity measurement (UTC)"
    )
    precipitation_10min_mm: float | None = Field(
        default=None, description="Precipitation of 10 minutes [mm]"
    )
    precipitation_10min_date: str | None = Field(
        default=None, description="Date of the precipitation measurement (UTC)"
    )

    @computed_field(description="Air temperature [°C]")  # type: ignore[prop-decorator]
    @property
    def air_temp_degc(self) -> float | None:
        """The present name of `air_temp_c`, which goes in 4.0.0 (ADR-069)."""
        return self.air_temp_c

    @computed_field(description="Mean wind speed [m/s]")  # type: ignore[prop-decorator]
    @property
    def wind_speed_m_per_s(self) -> float | None:
        """The present name of `wind_speed_ms`, which goes in 4.0.0 (ADR-069)."""
        return self.wind_speed_ms

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> MeteoCurrentData:
        """
        Parse one record of the IMGW meteo endpoint.

        Parameters
        ----------
        data : dict
            Record with the API keys (``kod_stacji``, ``nazwa_stacji``,
            ``lat``, ``lon``, ``temperatura_powietrza``, ...).

        Returns
        -------
        MeteoCurrentData
            Parsed measurement; a missing or unparsable value is None.
        """
        latitude, longitude = _api_point(data)
        return cls(
            station_code=data.get("kod_stacji", ""),
            station_name=data.get("nazwa_stacji", ""),
            latitude=latitude,
            longitude=longitude,
            air_temp_c=_safe_float(data.get("temperatura_powietrza")),
            air_temp_date=data.get("temperatura_powietrza_data"),
            wind_speed_ms=_safe_float(data.get("wiatr_srednia_predkosc")),
            wind_speed_date=data.get("wiatr_srednia_predkosc_data"),
            humidity_percent=_safe_float(data.get("wilgotnosc_wzgledna")),
            humidity_date=data.get("wilgotnosc_wzgledna_data"),
            precipitation_10min_mm=_safe_float(data.get("opad_10min")),
            precipitation_10min_date=data.get("opad_10min_data"),
        )


class SynopData(BaseModel):
    """
    Current synoptic measurement from IMGW API.

    Data comes from: https://danepubliczne.imgw.pl/api/data/synop
    """

    SCHEMA: ClassVar[str] = "obserwator-synop/1"

    station_code: str = Field(description="Station code")
    station_name: str = Field(description="Station name")
    measurement_date: str | None = Field(
        default=None, description="Date of the measurement (UTC)"
    )
    measurement_hour: int | None = Field(
        default=None, description="Hour of the measurement (UTC)"
    )
    temperature_c: float | None = Field(
        default=None, description="Air temperature [°C]"
    )
    wind_speed_ms: float | None = Field(default=None, description="Wind speed [m/s]")
    wind_direction: int | None = Field(default=None, description="Wind direction [°]")
    humidity_percent: float | None = Field(
        default=None, description="Relative humidity [%]"
    )
    precipitation_mm: float | None = Field(
        default=None, description="Precipitation total [mm]"
    )
    pressure_hpa: float | None = Field(
        default=None, description="Atmospheric pressure [hPa]"
    )
    visibility_m: int | None = Field(default=None, description="Visibility [m]")
    cloud_cover: int | None = Field(default=None, description="Cloud cover [oktas]")

    @computed_field(description="Air temperature [°C]")  # type: ignore[prop-decorator]
    @property
    def temperature_degc(self) -> float | None:
        """The present name of `temperature_c`, which goes in 4.0.0 (ADR-069)."""
        return self.temperature_c

    @computed_field(description="Wind speed [m/s]")  # type: ignore[prop-decorator]
    @property
    def wind_speed_m_per_s(self) -> float | None:
        """The present name of `wind_speed_ms`, which goes in 4.0.0 (ADR-069)."""
        return self.wind_speed_ms

    @classmethod
    def from_api_response(cls, data: dict[str, Any]) -> SynopData:
        """
        Parse one record of the IMGW synop endpoint.

        Parameters
        ----------
        data : dict
            Record with the API keys (``id_stacji``, ``stacja``,
            ``temperatura``, ...).

        Returns
        -------
        SynopData
            Parsed measurement; unparsable numbers become None.
        """
        return cls(
            station_code=data.get("id_stacji", ""),
            station_name=data.get("stacja", ""),
            measurement_date=data.get("data_pomiaru"),
            measurement_hour=_safe_int(data.get("godzina_pomiaru")),
            temperature_c=_safe_float(data.get("temperatura")),
            wind_speed_ms=_safe_float(data.get("predkosc_wiatru")),
            wind_direction=_safe_int(data.get("kierunek_wiatru")),
            humidity_percent=_safe_float(data.get("wilgotnosc_wzgledna")),
            precipitation_mm=_safe_float(data.get("suma_opadu")),
            pressure_hpa=_safe_float(data.get("cisnienie")),
            visibility_m=_safe_int(data.get("widzialnosc")),
            cloud_cover=_safe_int(data.get("zachmurzenie_ogolne")),
        )


class WarningData(BaseModel):
    """
    Hydrological or meteorological warning from IMGW API.

    Data comes from: https://danepubliczne.imgw.pl/api/data/warningshydro
    and https://danepubliczne.imgw.pl/api/data/warningsmeteo
    """

    SCHEMA: ClassVar[str] = "obserwator-warning/1"

    id: str = Field(
        description="Warning identifier (the id of a meteo warning, "
        "the number of a hydro warning)"
    )
    kind: Literal["hydro", "meteo"] = Field(description="Kind of the warning")
    event: str | None = Field(default=None, description="Name of the phenomenon")
    level: int | None = Field(default=None, description="Level of the warning")
    region: str | None = Field(default=None, description="Area of the warning")
    description: str | None = Field(default=None, description="Text of the warning")
    valid_from: str | None = Field(
        default=None, description="Start of validity (date and time)"
    )
    valid_to: str | None = Field(
        default=None, description="End of validity (date and time)"
    )
    probability: int | None = Field(default=None, description="Probability [%]")

    @classmethod
    def from_api_response(
        cls, data: dict[str, Any], *, kind: Literal["hydro", "meteo"]
    ) -> WarningData:
        """
        Parse one record of an IMGW warnings endpoint.

        Parameters
        ----------
        data : dict
            Record of ``warningsmeteo`` (``id``, ``nazwa_zdarzenia``,
            ``stopien``, ``obowiazuje_od``, ``tresc``, ``teryt``, ...) or
            ``warningshydro`` (``numer``, ``zdarzenie``, ``stopień``,
            ``data_od``, ``przebieg``, ``obszary``, ...).
        kind : {"hydro", "meteo"}
            Family of the endpoint the record comes from.

        Returns
        -------
        WarningData
            Parsed warning; the area is the comma-separated list of
            provinces (hydro) or TERYT codes (meteo).
        """
        return cls(
            id=str(data.get("id", data.get("numer", ""))),
            kind=kind,
            event=data.get("nazwa_zdarzenia", data.get("zdarzenie")),
            level=_safe_int(data.get("stopien", data.get("stopień"))),
            region=_warning_region(data),
            description=data.get("tresc", data.get("przebieg")),
            valid_from=data.get("obowiazuje_od", data.get("data_od")),
            valid_to=data.get("obowiazuje_do", data.get("data_do")),
            probability=_safe_int(data.get("prawdopodobienstwo")),
        )


class HydroState(BaseModel):
    """
    Hydrological station with its location and current water state.

    Data comes from the map API of https://hydro.imgw.pl
    (``hydro-back.imgw.pl/map/stations/hydrologic``).
    """

    SCHEMA: ClassVar[str] = "obserwator-hydro-state/1"

    station_code: str = Field(description="Station code")
    name: str = Field(description="Station name")
    river: str | None = Field(default=None, description="River name")
    latitude: float | None = Field(default=None, description="Latitude (WGS84)")
    longitude: float | None = Field(default=None, description="Longitude (WGS84)")
    water_state: str | None = Field(
        default=None,
        description="Water state against the characteristic states (values: alarm, "
        "warning, high, medium, low, …)",
    )


def _warning_region(data: Mapping[str, Any]) -> str | None:
    """Comma-separated provinces of ``obszary`` or TERYT codes of ``teryt``."""
    areas = data.get("obszary")
    if isinstance(areas, list):
        names = [
            str(area["wojewodztwo"])
            for area in areas
            if isinstance(area, dict) and area.get("wojewodztwo")
        ]
        return ", ".join(dict.fromkeys(names)) or None
    codes = data.get("teryt")
    if isinstance(codes, list):
        return ", ".join(str(code) for code in codes) or None
    return None


def _safe_float(value: Any) -> float | None:
    """Safely convert to float, returning None for invalid values."""
    if value is None:
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def _safe_int(value: Any) -> int | None:
    """Safely convert to int, returning None for invalid values."""
    if value is None:
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


@dataclass(frozen=True)
class StationListEntry:
    """
    One station of a provider station list (hydrological, meteorological or groundwater).

    A live search (`find_stations`) gives the rows of the providers' lists; a
    search of the store gives the stations of the current station catalogs of
    a data root (ADR-017), which hold the same fields except ``short_code``.

    Attributes
    ----------
    kind : {"hydro", "meteo", "groundwater"}
        Station family of the list the row comes from (``groundwater``: ČHMÚ's
        boreholes and springs, ADR-032).
    station_code : str
        Station code as text, kept verbatim (nine IMGW-PIB digits or a
        ČHMÚ WIGOS identifier).
    name : str
        Station name.
    river : str or None
        Hydro only: river name without the IMGW hydrographic code suffix;
        ČHMÚ ``STREAM_NAME``.
    hydrographic_code : str or None
        Hydro only: IMGW hydrographic code from the parentheses of the river
        column, as the list publishes it (a short number, ``"14"`` for the
        Barycz), or ČHMÚ ``HLGP4`` (e.g. ``"1-05-02-0720"``), kept as text
        (leading zeros preserved).
    river_order : int or None
        Hydro only: fourth column of the IMGW list, without assigned
        hydrological meaning; None for ČHMÚ.
    short_code : str or None
        Meteo only: third column of the IMGW list (short station number),
        kept as text without surrounding whitespace; None for ČHMÚ and for a
        station of a catalog.
    latitude : float or None
        Latitude (WGS84): of a station of a catalog its location (None for a
        station without one); of a live list as published, without
        validation against the country border: for IMGW-PIB the ``lat`` of
        the current-data API (``api/data/hydro``, ``api/data/meteo``), None
        for a listed station the API does not report (closed or not
        reporting now), for ČHMÚ that of the station metadata.
    longitude : float or None
        Longitude (WGS84), as ``latitude``.
    provider : str, optional
        Provider identifier of the list: ``"IMGW"`` (default) or
        ``"CHMU"``.
    groundwater_kind : {"bore", "spring"} or None, optional
        Groundwater only: ČHMÚ's ``OBJECT_TYPE`` of the object, a borehole or a
        spring (PIG-PIB: ``spring`` for the type „źródło”, ``bore`` for every other,
        ADR-035); None for the other families (and left out of the
        ``obserwator-station/1`` document then, an optional field, ECO-085).
    hydrogeology : Mapping of str to object or None, optional
        A PIG-PIB point's hydrogeological description as published (the type of the
        point, the confinement, stratigraphy, lithology and medium, the depths of the
        bore and the water, the screen, the years observed, the numbers of PSH, CBDH
        and JCWPd, the EU code, the kinds of monitoring and whether the point is
        automatic; ADR-035 W6); None for every other station (left out of the
        document then, an optional field, ECO-085).
    """

    SCHEMA: ClassVar[str] = "obserwator-station/1"

    kind: Kind
    station_code: str
    name: str
    river: str | None = None
    hydrographic_code: str | None = None
    river_order: int | None = None
    short_code: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    provider: str = "IMGW"
    groundwater_kind: Literal["bore", "spring"] | None = field(
        default=None, metadata={"omit_none": True}
    )
    hydrogeology: Mapping[str, object] | None = field(
        default=None, metadata={"omit_none": True}
    )


class HydroArchiveStation(BaseModel):
    """Station metadata found in hydrological archive data CSV files."""

    station_code: str
    station_name: str
    river_name: str | None = None


class HydroDailyRecord(BaseModel):
    """
    Daily hydrological measurement from an IMGW archive CSV.

    Attributes
    ----------
    station_code : str
        Station code.
    station_name : str or None
        Station name.
    river_name : str or None
        River name.
    hydro_year : int
        Hydrological year (November-October).
    hydro_month : int
        Hydrological month 1-12 (1 = November, 12 = October).
    day : int
        Day of the month (1-31).
    calendar_month : int or None
        Calendar month 1-12 from the archive, if present.
    water_level_cm : float or None
        Water level [cm]; None when missing.
    flow_m3s : float or None
        Flow [m3/s]; None when missing.
    water_temp_c : float or None
        Water temperature [degC]; None when missing.
    measurement_date : str or None
        Calendar date in ISO format, None if it cannot be determined.
    """

    station_code: str
    station_name: str | None = None
    river_name: str | None = None
    hydro_year: int
    hydro_month: int = Field(ge=1, le=12)
    day: int = Field(ge=1, le=31)
    calendar_month: int | None = Field(default=None, ge=1, le=12)
    water_level_cm: float | None = None
    flow_m3s: float | None = None
    water_temp_c: float | None = None
    measurement_date: str | None = None


class HydroMonthlyRecord(BaseModel):
    """
    Monthly hydrological extremum from an IMGW archive CSV.

    Attributes
    ----------
    station_code : str
        Station code.
    station_name : str or None
        Station name.
    river_name : str or None
        River name.
    hydro_year : int
        Hydrological year (November-October).
    hydro_month : int
        Hydrological month 1-12 (1 = November, 12 = October).
    calendar_month : int or None
        Calendar month 1-12 from the archive, if present.
    extremum : str
        Statistic of the values: ``"min"``, ``"mean"`` or ``"max"``.
    water_level_cm : float or None
        Water level [cm]; None when missing.
    flow_m3s : float or None
        Flow [m3/s]; None when missing.
    water_temp_c : float or None
        Water temperature [degC]; None when missing.
    """

    station_code: str
    station_name: str | None = None
    river_name: str | None = None
    hydro_year: int
    hydro_month: int = Field(ge=1, le=12)
    calendar_month: int | None = Field(default=None, ge=1, le=12)
    extremum: str
    water_level_cm: float | None = None
    flow_m3s: float | None = None
    water_temp_c: float | None = None


class HydroSemiAnnualRecord(BaseModel):
    """
    Semi-annual or annual hydrological extremum from an IMGW archive CSV.

    Attributes
    ----------
    station_code : str
        Station code.
    station_name : str or None
        Station name.
    river_name : str or None
        River name.
    hydro_year : int
        Hydrological year (November-October).
    period : str
        ``"winter"`` (November-April), ``"summer"`` (May-October) or
        ``"annual"`` (whole hydrological year).
    param : str
        Parameter: ``"H"`` (water level), ``"Q"`` (flow) or ``"T"`` (water
        temperature).
    extremum : str
        Statistic of the value: ``"min"``, ``"mean"`` or ``"max"``.
    value : float or None
        Value of the statistic; None when missing.
    extremum_start_date : str or None
        Start of the extremum as ``YYYY-MM-DD`` with ``HH:MM`` when IMGW
        publishes the hour; a month or day missing in the source is the first
        of the published unit. None for means or when unknown.
    extremum_end_date : str or None
        End of the extremum in the same format; None for means or when
        unknown.
    extremum_start_precision : str or None
        How exactly IMGW gives the start: ``"year"``, ``"month"``, ``"day"``,
        ``"hour"`` or ``"minute"``; None without a start.
    extremum_end_precision : str or None
        How exactly IMGW gives the end, in the same words.
    """

    station_code: str
    station_name: str | None = None
    river_name: str | None = None
    hydro_year: int
    period: str
    param: str
    extremum: str
    value: float | None = None
    extremum_start_date: str | None = None
    extremum_end_date: str | None = None
    extremum_start_precision: Precision | None = None
    extremum_end_precision: Precision | None = None
