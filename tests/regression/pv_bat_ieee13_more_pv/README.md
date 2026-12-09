# Reference run: PV + battery in the IEEE 13 bus network (`pv_bat_ieee13_more_pv`)

Frozen results of a complete DaceDSX run. They serve as the reference for future regression
tests: when DaceDSX changes, the same scenario is run again and compared against the files in
`expected/`.

**The reference captures the behaviour at the time of the run, not the physically correct
solution.** Known issues are listed below under [Known weaknesses](#known-weaknesses).

## Contents

| File | Content |
|---|---|
| `scenario.json` | Scenario of the run. Identical in content to `_data/scenarios/sce_pv_bat_ieee13_more_pv.json`, except for the fixed `scenarioID` `regression_pv_bat_ieee13_more_pv` (the reference run used `pv_bat_ieee13_eot_more_pv_2`). |
| `provenance.json` | Commit, time of the run, Kafka and package versions, and the checksum of the network file. |
| `expected/PW1_bus.csv` | pandapower, sheet `Bus`: `time, bus, name, v_mag, v_ang, p, q` (p/q in MW/Mvar) |
| `expected/PW1_line.csv` | pandapower, sheet `Line`: `time, line, name, p0, q1` |
| `expected/PV.csv`, `PV2.csv`, `PV3.csv`, `PV4.csv` | pvlib: `bus, time, p_ac` (p_ac in W) |
| `expected/Battery.csv` | liionpack: `time, requested_power, power, current, voltage, soc` (power in W) |

The CSV files are a lossless conversion of the `results.xlsx` files in
`_data/results/pv_bat_ieee13_eot_more_pv_2/<instance>/` (one sheet per file, row order unchanged,
floating-point numbers at full precision). The values are only bit-identical when the CSV is read
with `pd.read_csv(..., float_precision="round_trip")`. The default pandas parser differs in the
last digit.

## Scenario

- Simulation time 0 to 60, `stepLength` 15 for all participants, i.e. 4 steps (t = 15, 30, 45, 60).
- 7 synchronized participants, `randomSeed` 23.
- Network: `_data/resources/ieee_13.p`.

| Instance | Wrapper | Layer | Connection / parameters |
|---|---|---|---|
| PW1 | pandapowerWrapper | Bus | Copy buses 634, 680, 646, 652, 633, 611; single-phase |
| PV | pvlibWrapper | PV | Bus 680 |
| PV2 | pvlibWrapper | PV | Bus 646 |
| PV3 | pvlibWrapper | PV | Bus 652 |
| PV4 | pvlibWrapper | PV | Bus 633 |
| Battery | liionpackWrapper | Battery | Bus 634, SoC 0.75, slack `Grid_115kV` |
| translatorID | energy_ontology_transformer | PV, Bus ↔ Bus, Battery | no parameters, i.e. `planMode` legacy |

All PV systems use the same time series (2025-05-01, 09:00 to 10:00), so the values in `PV*.csv`
are identical except for the `bus` column.

## Run

- Produced on 2026-12-03 with `cs7org/DaceDSX`, branch `kube-launcher`, commit `40da2cf`, SimService with `executor=process`.
- Kafka via the `docker-compose.yml` in the repository root (Confluent 7.5.2).
- Details and package versions: `provenance.json`.

**Reproducibility:** Two earlier runs of the same scenario on the branch
`feature/coupling-planner` (`pv_bat_ieee13_eot_more_pv_17` from 2026-11-10 and `_19` from
2026-11-13) produced bit-identical values in all result tables.

The **logs** are not suitable as a reference and are therefore not included: the order of Kafka
messages, the timestamps and some startup messages (`UNKNOWN_TOPIC_OR_PART`,
`TOPIC_ALREADY_EXISTS`) change from run to run. What stays the same is the number of messages per
topic and the number of translations performed by the translator (15).

### Running it again

Follow the main README (start Kafka, start the SimService), then:

```bash
java -jar SimService/target/SendScenarioObject.jar tests/regression/pv_bat_ieee13_more_pv/scenario.json
```

The results are written to `_data/results/regression_pv_bat_ieee13_more_pv/`. The Kafka topics
contain the `scenarioID` in their names. If the same scenario is sent again, the messages end up in
the topics of the previous run. Reset Kafka first (`docker-compose down`, then `up -d --wait`
again) or temporarily change the `scenarioID` for the run.

## Known weaknesses

These issues are part of the reference. If a change fixes one of them, the results will differ.
In that case, regenerate the reference deliberately and update this section.

1. **Duplicate PV timestamps.** Each PV table has two rows per timestamp. The second row of a time
   step equals the first row of the next time step
   (09:00 → 758,600 W and 818,225 W, 09:15 → 818,225 W and 873,729 W, …).
2. **PV feed-in reaches the grid two steps late.** At t = 15 and t = 30 the PV buses in
   `PW1_bus.csv` have p = 0, although the PV systems are already producing. At t = 45 −0.818 MW
   appears, i.e. the second value of 09:00. The first PV value (758,600 W) never reaches the grid.
3. **Battery power is missing in the grid.** From t = 45 the battery discharges at 255,601 W, but
   bus 634 in `PW1_bus.csv` stays at p = 0.4 MW / q = 0.2 Mvar in every step.
4. **Battery reacts to stale or unexpected grid values.** At t = 15 and t = 30 the grid imports
   3.88 MW, yet the battery is asked for 0 W. At t = 45 the request matches the grid import of
   that step (≈ 0.256 MW). At t = 60 the grid imports only 0.030 MW, but 255,601 W are still
   requested.

It has not yet been clarified which of these are intended (for example a deliberate coupling
offset) and which are bugs.

## Automated regression check

Build both SimService JARs, start Kafka and Schema Registry on the default local ports,
and keep that test broker dedicated to the regression worker. From the repository root,
run the following with a Python 3.12 virtual environment active:

```bash
python -m pip install -r tests/regression/pv_bat_ieee13_more_pv/requirements.txt
python tests/regression/pv_bat_ieee13_more_pv/run_regression.py
```

The runner creates a fresh scenario ID and waits for SimService to report that every
wrapper has finished. It checks column names, row counts, IDs, labels, and timestamps
exactly, including the order of duplicate PV timestamps. Measurements use a relative
tolerance of `1e-6` and an absolute tolerance of `1e-8`. Logs and a copy of the results
are kept under `SimService/target/pv-battery-regression/`.

The **PV and battery regression** GitHub Actions workflow runs the same command for
relevant pull requests and on manual dispatch. Failed runs upload the logs and any
result files that were produced.
