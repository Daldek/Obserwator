# Provider note: IMGW-PIB, what its published values are not

IMGW-PIB's verified archives (danepubliczne.imgw.pl) read against their own format descriptions on 2026-12-23 and 2026-12-24: 19.9 million daily hydrological rows, 0.8 million half-year rows and 16.2 million daily meteorological ones. The rules are in [ADR-059](../DECISIONS.md#adr-059-values-a-provider-published-that-are-known-to-be-wrong).

## Values known to be wrong

A series gives these as no value with the flag `provider_error`; the raw files keep them. The evidence of each is in `src/obserwator/_data/provider_errors.json`; `tests/unit/test_provider_errors.py` compares this table with it.

| Dataset | Variable | Station | Days (value published) | Why |
|---|---|---|---|---|
| `pl.imgw.meteo_synop_daily` | `pressure_sea` | 350150510 | 1993-06-01 to 2015-03-31, outside 960–1080 | the height of the 850 hPa surface in metres, not a pressure |
| `pl.imgw.meteo_synop_daily` | `pressure_sea` | 349190650 | 1993-08-01 to 2015-04-30, outside 960–1080 | the height of the 850 hPa surface in metres, not a pressure |
| `pl.imgw.meteo_synop_daily` | `pressure_sea` | 349190625 | 1998-06-01 to 2015-03-31, outside 960–1080 | the height of the 925 hPa surface in metres, not a pressure |
| `pl.imgw.hydro_daily` | `Q` | 151239994 | 1993-08-18 (70000) | a damaged code of a missing value (99999.999), no discharge of any river |
| `pl.imgw.hydro_daily` | `Q` | 149220090 | 2005-10-21 (91000) | a damaged code of a missing value (99999.999), no discharge of any river |
| `pl.imgw.hydro_daily` | `Q` | 154170050 | 1985-09-30 (20000) | a damaged code of a missing value (99999.999), no discharge of any river |
| `pl.imgw.meteo_synop_daily` | `sunshine` | 349190600 | 1973-06-01 (17.1), 2017-10-09 (12.2) | sunshine longer than the time from sunrise to sunset |
| `pl.imgw.meteo_synop_daily` | `sunshine` | 349190650 | 1983-09-02 (14.4), 2009-08-20 (15.5) | sunshine longer than the time from sunrise to sunset |
| `pl.imgw.meteo_synop_daily` | `sunshine` | 350150510 | 2005-10-19 (12.3), 2005-10-27 (11.2) | sunshine longer than the time from sunrise to sunset |
| `pl.imgw.meteo_synop_daily` | `sunshine` | 350190550 | 2022-01-31 (18) | sunshine longer than the time from sunrise to sunset |
| `pl.imgw.meteo_synop_daily` | `sunshine` | 350200570 | 2024-01-10 (9) | sunshine longer than the time from sunrise to sunset |
| `pl.imgw.meteo_synop_daily` | `sunshine` | 351160418 | 2016-11-28 (12.3), 2017-01-05 (18), 2017-01-06 (18), 2017-01-07 (12.6), 2017-01-08 (12.8), 2017-01-10 (12.4), 2017-01-11 (12.5), 2017-02-10 (12.7), 2017-02-11 (18), 2017-02-12 (18), 2017-02-13 (18), 2018-11-29 (12.7), 2018-11-30 (8.9) | sunshine longer than the time from sunrise to sunset |
| `pl.imgw.meteo_synop_daily` | `sunshine` | 351180435 | 2021-08-25 (15), 2021-09-03 (14.4) | sunshine longer than the time from sunrise to sunset |
| `pl.imgw.meteo_synop_daily` | `sunshine` | 351180455 | 2020-07-01 (17.9), 2020-07-02 (17.8), 2020-07-04 (17.8), 2020-07-05 (17.9) | sunshine longer than the time from sunrise to sunset |
| `pl.imgw.meteo_synop_daily` | `sunshine` | 351190469 | 2014-05-22 (16.6) | sunshine longer than the time from sunrise to sunset |
| `pl.imgw.meteo_synop_daily` | `sunshine` | 352200375 | 2016-06-27 (18) | sunshine longer than the time from sunrise to sunset |
| `pl.imgw.meteo_synop_daily` | `sunshine` | 354170125 | 2017-05-01 (18) | sunshine longer than the time from sunrise to sunset |
| `pl.imgw.meteo_synop_daily` | `sunshine` | 354190160 | 1991-10-12 (11.8) | sunshine longer than the time from sunrise to sunset |
| `pl.imgw.meteo_synop_daily` | `snow_cover_occurrence` | 349200628 | 2020-05-08 to 2020-05-08, outside 0–1 | neither 0 nor 1 in a field that says whether a phenomenon occurred |
| `pl.imgw.meteo_synop_daily` | `snow_cover_occurrence` | 354210185 | 2021-01-08 to 2021-01-08, outside 0–1 | neither 0 nor 1 in a field that says whether a phenomenon occurred |
| `pl.imgw.meteo_synop_daily` | `lightning_occurrence` | 351160418 | 1987-07-01 to 1987-07-01, outside 0–1 | neither 0 nor 1 in a field that says whether a phenomenon occurred |
| `pl.imgw.meteo_synop_daily` | `lightning_occurrence` | 353210285 | 1994-01-01 to 1994-03-31, outside 0–1 | neither 0 nor 1 in a field that says whether a phenomenon occurred |
| `pl.imgw.meteo_synop_daily` | `wind_10_duration` | 354150100 | 2019-09-17 (24.5) | more hours than a day has |
| `pl.imgw.meteo_precip_daily` | `fresh_snow` | 249190930 | 2022-01-07 (31) | fresh snow deeper than the whole snow cover; the cover rose by a tenth of it, so the value is in millimetres, not centimetres |
| `pl.imgw.meteo_precip_daily` | `fresh_snow` | 250150020 | 2011-01-20 (53), 2011-01-21 (35), 2011-01-22 (33), 2011-01-24 (31), 2011-01-26 (53) | fresh snow deeper than the whole snow cover; the cover rose by a tenth of it, so the value is in millimetres, not centimetres |
| `pl.imgw.meteo_precip_daily` | `fresh_snow` | 250150170 | 2016-02-21 (95) | fresh snow deeper than the whole snow cover; the cover rose by a tenth of it, so the value is in millimetres, not centimetres |
| `pl.imgw.meteo_precip_daily` | `fresh_snow` | 250150210 | 2011-05-03 (105), 2011-05-04 (175) | fresh snow deeper than the whole snow cover; the cover rose by a tenth of it, so the value is in millimetres, not centimetres |
| `pl.imgw.meteo_precip_daily` | `fresh_snow` | 250160160 | 2013-03-13 (41) | fresh snow deeper than the whole snow cover; the cover rose by a tenth of it, so the value is in millimetres, not centimetres |
| `pl.imgw.meteo_precip_daily` | `fresh_snow` | 250180210 | 2023-12-02 (71) | fresh snow deeper than the whole snow cover; the cover rose by a tenth of it, so the value is in millimetres, not centimetres |
| `pl.imgw.meteo_precip_daily` | `fresh_snow` | 250180450 | 2022-12-11 (22) | fresh snow deeper than the whole snow cover; the cover rose by a tenth of it, so the value is in millimetres, not centimetres |
| `pl.imgw.meteo_precip_daily` | `fresh_snow` | 251150130 | 2013-02-13 (91) | fresh snow deeper than the whole snow cover; the cover rose by a tenth of it, so the value is in millimetres, not centimetres |
| `pl.imgw.meteo_precip_daily` | `fresh_snow` | 251150390 | 2012-01-17 (154) | fresh snow deeper than the whole snow cover; the cover rose by a tenth of it, so the value is in millimetres, not centimetres |
| `pl.imgw.meteo_precip_daily` | `fresh_snow` | 251160020 | 2016-01-07 (44) | fresh snow deeper than the whole snow cover; the cover rose by a tenth of it, so the value is in millimetres, not centimetres |
| `pl.imgw.meteo_precip_daily` | `fresh_snow` | 252170030 | 2016-01-07 (51) | fresh snow deeper than the whole snow cover; the cover rose by a tenth of it, so the value is in millimetres, not centimetres |
| `pl.imgw.meteo_climate_daily` | `Tground` | 249180010 | 2007-12-27 (9.7) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 249190350 | 1979-01-03 (12.2) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 249190680 | 2005-04-18 (38) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 249200180 | 1966-01-08 (20.5), 1971-04-18 (32.4), 1977-07-16 (30.8), 2005-01-29 (28.8) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 249200370 | 1963-12-10 (12.7) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 249210140 | 2012-02-11 (26.5) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 249220040 | 1987-05-08 (30), 2017-01-23 (18), 2024-03-01 (33.1) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 249220210 | 2017-01-24 (20) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 249229989 | 1993-07-15 (99) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 250160520 | 1965-02-01 (35.1) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 250170240 | 2001-12-23 (17.6) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 250180380 | 1999-02-11 (7.9) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 250190160 | 2018-03-20 (9.4) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 250200280 | 2006-01-30 (14.7) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 250210050 | 2012-12-14 (17.2), 2018-02-24 (17.2), 2023-11-29 (12.9) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 250210240 | 2011-01-29 (11) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 250240010 | 2025-12-25 (16.1) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 251160150 | 2010-02-08 (9.8), 2010-02-09 (9.5) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 251160170 | 2013-06-03 (73.6) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 251170090 | 2004-12-22 (18.6) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 251170290 | 2002-12-20 (14.9), 2010-01-28 (14.5), 2013-01-24 (8) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 251170320 | 1999-03-09 (-96.5) | a minimum temperature at the ground that Poland has never had, far below the air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 251180090 | 2004-10-16 (47) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 251190050 | 2002-10-06 (33) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 251210040 | 2013-03-14 (12.7) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 251220070 | 2003-02-22 (17.9) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 251229996 | 1975-11-25 (2.6), 1975-11-26 (7.7), 1976-01-05 (7.5), 1976-01-07 (8.7), 1976-01-08 (14.4), 1976-01-15 (10.3), 1976-01-16 (12.2), 1976-01-18 (10), 1976-01-26 (5.2), 1976-01-27 (4), 1976-01-28 (3.3), 1976-01-30 (4.6), 1976-01-31 (7.6), 1980-03-20 (7.7), 1980-03-21 (9.5), 1980-03-22 (10) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 252150120 | 2002-12-12 (16) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 252160110 | 1985-01-03 (8.6) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 252170110 | 2004-01-06 (12), 2004-01-23 (19.3) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 252230120 | 1991-01-28 (10.7) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 252239998 | 1972-01-16 (26.8) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 253150190 | 2001-12-24 (8.7) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 253160090 | 2004-03-08 (13.5) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 253170210 | 2000-01-13 (10.1) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 253210130 | 2009-12-21 (21) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 253220070 | 2012-02-01 (25.1) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 254170140 | 2009-02-21 (18.6) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |
| `pl.imgw.meteo_climate_daily` | `Tground` | 254180170 | 2005-12-19 (12.2) | a minimum temperature at the ground above zero and more than 10 °C above the highest air temperature of the day |

The heights of the 850 and 925 hPa surfaces are in the column PPPM of the raw `s_d_t` files.

## Values that are doubtful

They stay values: nothing proves which number is wrong.

- **Mean air temperature outside the day's minimum and maximum:** 17 days of climate stations, 35 of synoptic ones. One of the three is wrong, not known which.
- **Mean relative humidity above 100 %:** 13 days from 2020-11 to 2024-03 at 350190550, 351190469, 351220495 and 352140310, at most 101.9 %.
- **Fresh snow deeper than the snow cover** on further days, where the cover does not show a value in millimetres (e.g. 250160190 on 2012-02-17: 87 cm with 57 cm of cover).
- **Sunshine up to half an hour longer than the day,** 25 days: within the error of the computed day and of the horizon.
- **A ground minimum near 0 °C in hard frost** (e.g. 349220690 in December 1961): possible under snow.
- **Levels of the telemetry from −1240 to 2232 cm** in 2008-01 at eight stations (e.g. 150170050, 149190350, 149190020, 151190030). The telemetry is not verified, and its tier says so.
- **The station 123456789,** „ABBA” on the river Kuroch: a placeholder with a full hydrological year 1997. It is kept as published.

## The daily water level before and after 2009-11-01

The format description calls it „Stan wody [cm]”. Compared with the hourly telemetry of the same stations, up to 70 a month, on the days on which the reading of 06:00 UTC and the mean of 00:00–23:00 UTC differ by more than 1.5 cm:

| Months | Within 1 cm of the 06:00 UTC reading | Within 1 cm of the mean of the day |
|---|---|---|
| ten from 2008-01 to 2009-10 | 24–46 % | 12–26 % |
| five from 2009-11 to 2010-03 | 0–0.5 % | 93–96 % |

May of each year from 2010 to 2025 agrees with the mean too (62–85 % within 0.5 cm). So the hydrological year 2010 starts a series of daily means. There is no telemetry before 2008, so earlier years were not checked. The discharge shows no such change.

## 999 in the telemetry

No file description of the telemetry was found that names a code of no value. All 4,521 records of 999 from 2008-01 to 2026-11 stand beside records near them (4,509 discharges, most at the lower Vistula; 12 levels, nine of them in the flood of May 2010), at 787 full hours in 115 months.

## Times of half-year extremes

31,344 of the 495,788 rows of minima and maxima give the month alone (`1951,09,,`), most of them after 1970; 14 give the year alone in the merged series; `<V>_start_precision` and `<V>_end_precision` say so.

## The synoptic terms

The files `s_t` read for [ADR-074](../DECISIONS.md#adr-074-the-synoptic-terms-as-an-hourly-series) on 2026-12-25: 352200375 (1991–1995, 2023), 350150510 (1966–1970, 1981–1985, 2015), 354150100 (1966–1970, 2005, 2024) and the country's October 2026, 209,326 rows.

- **UTC.** The precipitation of 6 hours has values at 00, 06, 12 and 18 alone (10 other rows in 1991–1995), and in the files of 2024 and 2026 the extremes of 12 hours stand at 06 and 18 alone: the main hours of synoptic reports, which are UTC.
- **Whole m/s:** every wind speed and gust. The directions are in steps of 10° in the files to 2005 and in whole degrees from 2015.
- **Hours:** 3-hourly or hourly, changing with the station and the year (352200375: eight terms a day to 1992, every hour from 1993; pressure and humidity at the older hourly stations at every third hour alone).
- **Direction 0** occurs only with the speed 0. **999** is a variable wind (1,622 of 32,128 rows of 352200375 in 1991–1995, none in 2023).
- **Known to be wrong:** 350150510, 1966-07-28 13:00, direction 630.
- **Doubtful, kept as values:** relative humidity 0 % and dew point -50 °C at 350150510 in 1966–1970.
- **Pressure at sea level** of 350150510 holds the height of the 850 hPa surface, as the daily file does; the hourly series does not have the column.
