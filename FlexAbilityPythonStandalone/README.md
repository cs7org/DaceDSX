# FlexAbility: standalone flexibility simulation

A modular Python research prototype for the calculation, aggregation and
disaggregation of flexibility from heterogeneous distributed energy resources
(DERs). It provides a common interface for stationary batteries, electric
vehicles (EVs), photovoltaic systems (PV), household loads and heat pumps.
The workflow is not tied to a fixed number of resources. Scenario configurations
specify the participating resources, their parameters, operating profiles,
availability and aggregate power requests.

This standalone implementation is intended as related research software for
**A Modular Simulation Workflow for Flexibility Aggregation and Disaggregation
of Heterogeneous Distributed Energy Resources** (NFDI4Energy 2027). It is
independent of DaceDSX at runtime; integration with the distributed
co-simulation framework is a separate development step.

## Simulation workflow

1. Calculate each DER's feasible absolute power interval at the current step.
2. Aggregate independent intervals by summing their lower and upper bounds.
3. Read the aggregate power request from the scenario configuration.
4. Clip the request to the aggregate feasible interval, if necessary.
5. Allocate the accepted request to individual resources using a suitable
   disaggregation method.
6. Apply setpoints, update storage states and advance the simulation step.
   Recalculate flexibility using the updated states and profiles.

The sign convention is positive for grid consumption/charging and negative for
grid injection/discharging. Intervals describe absolute operating power (kW),
not deviations from a baseline. `baseline_flexibility.py` provides a separate
utility for converting absolute bounds to baseline-relative bounds.

## Methods and applicability

- **Interval aggregation:** exact for independent, valid single-step power
  intervals. It does not impose electrical network constraints.
- **Directional capacity-proportional disaggregation:** distributes charging or
  discharging according to available directional capacity. Use when every
  resource's interval contains zero. The storage fleet examples use this method.
- **Interval-width proportional disaggregation:** distributes the accepted
  target using a common normalized position within each feasible interval.
  Supports intervals that do not contain zero. The general DER fleet
  (`AllDERFleet`) uses this method, including storage-only fleets if desired.

The supplied simulation drivers select their allocation method explicitly;
there is no automatic method selector or dispatch optimizer. The single-battery
example uses direct dispatch as a simple check of the underlying storage model.

## Requirements and quick start

Python 3.10 or later (tested with Python 3.13.5). Simulation and functional tests
use only the Python standard library. Matplotlib is required for generating
plots. No Kafka, Java, DaceDSX services or grid simulator is needed.

Run the following commands from this directory (`FlexAbilityStandalone`):

```sh
python -m venv .venv
```

Activate the virtual environment:

- Linux/macOS: `source .venv/bin/activate`
- Windows PowerShell: `.\.venv\Scripts\Activate.ps1`

```sh
python -m pip install -r requirements.txt
python run_all.py
```

`run_all.py` executes the five existing functional test scripts, runs the four
example simulations and generates their plots. It stops on the first failure.
For a standard-library-only run:

```sh
python run_all.py --tests-only
python run_all.py --no-plots
```

## Example configurations

The examples are reproducible checks, not limits on the general workflow.
Each driver reads its corresponding JSON file next to the script.

| Configuration | Simulation driver | Plot script | Generated directory |
| --- | --- | --- | --- |
| `config.json` | `battery_usecase.py` | `plot_results.py` | `results/` |
| `config_multi_battery.json` | `multi_battery_usecase.py` | `plot_multi_battery_results.py` | `results_multi_battery/` |
| `config_mixed_der.json` | `mixed_der_usecase.py` | `plot_mixed_der_results.py` | `results_mixed_der/` |
| `config_all_der.json` | `all_der_usecase.py` | `plot_all_der_results.py` | `results_all_der/` |

For example:

```sh
python all_der_usecase.py
python plot_all_der_results.py
```

To test another resource composition, edit the `resources` list and simulation
settings in `config_all_der.json`. Use unique resource IDs and valid parameters;
provide a power-profile entry for every applicable simulation step. The
`aggregate_requests_kw` list determines the number of dispatch steps. The
`time_step_h` must be positive and no longer than the positive
`flexibility_horizon_h`. Preserve a copy of the input configuration for any
experiment you wish to reproduce. The scripts overwrite their corresponding
local results on subsequent runs.

## Source structure

| File(s) | Responsibility |
| --- | --- |
| `der_interface.py`, `der_factory.py` | Common DER interface and model construction |
| `stationary_battery_der.py`, `battery_usecase.py`, `ev_der.py` | Storage models, availability and state updates |
| `pv_der.py`, `household_load_der.py`, `heat_pump_der.py` | Profile-based resource models |
| `aggregation.py` | Interval aggregation and directional proportional allocation |
| `interval_disaggregation.py` | Interval-width proportional allocation |
| `fleet_model.py`, `mixed_der_fleet.py`, `all_der_fleet.py` | Fleet coordination and dispatch |
| `*_usecase.py`, `config*.json` | Simulation drivers and example inputs |
| `plot*_results.py`, `plotting_utils.py` | Result visualization |
| `tests*.py`, `run_all.py` | Functional checks and reproducibility runner |

New DER models can be added by implementing `DistributedEnergyResource` and
registering the model in `der_factory.py`. New resource types must provide
valid feasible intervals, apply feasible setpoints and expose the state fields
expected by the simulation driver. This does not imply support for arbitrary
nonconvex or multi-period constraints without model extensions.

## Outputs and interpretation

The examples generate CSV files, textual summaries and PNG plots. Generated
results are excluded from Git and can be recreated using the commands above.
Power and availability are shown as step plots over complete scheduling
intervals; storage SOC is shown at time boundaries with linear connections
consistent with the constant-power, lossless storage assumptions. The
flexibility bands describe scheduling-interval calculations, not continuously
recomputed instantaneous physical bounds.

## Scope and limitations

- This is a deterministic functional prototype, not a grid-level validation or
  comparative performance benchmark.
- Storage is modeled without charging/discharging losses, degradation or EV
  trip consumption and departure-energy targets.
- PV, household and heat-pump profiles are synthetic configured inputs;
  detailed weather, household rebound and building thermal dynamics are not
  represented.
- Requests are predefined. Clipping records infeasibility but does not procure
  alternative flexibility or optimize future dispatch.
- Aggregation assumes independent resource intervals. Network constraints,
  intertemporal optimization and communication effects are outside this scope.

## Related work and future integration

The workflow is inspired by the FlexAbility concept. The next research step is
integration into [DaceDSX](https://github.com/cs7org/DaceDSX), enabling independent
flexibility management, controller and grid simulation components to interact in
a distributed co-simulation environment.

For research reuse, cite the associated publication once available and record
the exact Git commit or versioned release of this software used for an experiment.
