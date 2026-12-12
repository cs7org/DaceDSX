from battery_usecase import Battery
from aggregation import FlexibilityAggregator, ProportionalDisaggregator


class BatteryFleet:
    """
    Collection of independent stationary batteries.

    This layer deliberately keeps the original Battery model unchanged.
    """

    def __init__(self, battery_specs):
        if not battery_specs:
            raise ValueError("battery_specs must not be empty")

        ids = [spec["id"] for spec in battery_specs]
        if len(ids) != len(set(ids)):
            raise ValueError("Battery IDs must be unique")

        self.batteries = {}
        for spec in battery_specs:
            self.batteries[spec["id"]] = Battery(
                capacity_kwh=spec["capacity_kwh"],
                soc=spec["soc_init"],
                soc_min=spec["soc_min"],
                soc_max=spec["soc_max"],
                p_max_kw=spec["p_max_kw"],
            )

        self.aggregator = FlexibilityAggregator()
        self.disaggregator = ProportionalDisaggregator()

    def get_individual_flexibility(self, horizon_h):
        result = {}
        for battery_id, battery in self.batteries.items():
            p_min, p_max = battery.calculate_flexibility(horizon_h)
            result[battery_id] = {
                "p_min_kw": p_min,
                "p_max_kw": p_max,
            }
        return result

    def get_aggregate_flexibility(self, horizon_h):
        individual = self.get_individual_flexibility(horizon_h)
        return self.aggregator.aggregate(individual)

    def dispatch_aggregate_request(self, request_kw, horizon_h):
        individual = self.get_individual_flexibility(horizon_h)

        (
            aggregate_setpoint_kw,
            p_min_agg,
            p_max_agg,
            individual_setpoints,
        ) = self.disaggregator.disaggregate(
            request_kw=request_kw,
            individual_flexibility=individual,
        )

        return {
            "aggregate_request_kw": float(request_kw),
            "aggregate_setpoint_kw": aggregate_setpoint_kw,
            "aggregate_p_min_kw": p_min_agg,
            "aggregate_p_max_kw": p_max_agg,
            "individual_flexibility": individual,
            "individual_setpoints": individual_setpoints,
            "clipped": abs(aggregate_setpoint_kw - float(request_kw)) > 1e-9,
        }

    def update_soc(self, individual_setpoints, dt_h):
        for battery_id, setpoint_kw in individual_setpoints.items():
            self.batteries[battery_id].update_soc(setpoint_kw, dt_h)

    def get_soc(self):
        return {
            battery_id: battery.soc
            for battery_id, battery in self.batteries.items()
        }
