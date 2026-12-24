# Provider note: ČHMÚ, what its published values are not

ČHMÚ's daily series (opendata.chmi.cz) read on 2026-12-24: 786 hydrological and 1,535 meteorological stations. The rules are in [ADR-059](../DECISIONS.md#adr-059-values-a-provider-published-that-are-known-to-be-wrong) and [ADR-060](../DECISIONS.md#adr-060-bounds-of-a-variable-steps-of-a-level-and-a-months-first-hour); no value of ČHMÚ is in the list of known errors.

## Values beyond the bounds

A series gives a water temperature below −1 °C as no value with the flag `provider_error`: the sensor was in ice or in the air. 62 days at 13 stations: `0-203-1-059000` (15 days), `077000` (10), `114700` (8), `061000` (6, to −4.2 °C on 2008-02-17), `136500` (5), `154900`, `165600`, `174000`, `462000` (3 each), `162000`, `171000` (2 each), `014100`, `037000` (1 each). The hourly series of 2026-11 has such hours at further stations, to −5.8 °C at `0-203-1-473000`.

## Doubtful, and left as values

- Water temperature from −0.1 to −1.0 °C, at up to 48 stations: a river cools to −0.2 °C at most, the rest is the sensor's error.
- `H` at `0-203-1-199200` on five days of 2013-03-26 to 2013-06-05, up to 4,007 cm (median 102).
- `Q` below zero on six days at `0-203-1-270200` and `0-203-1-386000` (to −0.09 m³/s).
- `H` at `0-203-1-169000` steps by 6.1 m between 1994-10-31 and 2006-01-01, a gap of eleven years: its analyses carry the notice `level_datum_step`.
