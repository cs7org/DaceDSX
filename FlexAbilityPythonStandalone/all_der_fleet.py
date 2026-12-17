from aggregation import FlexibilityAggregator
from der_factory import create_der
from interval_disaggregation import IntervalProportionalDisaggregator


class AllDERFleet:
    """
    Fleet containing stationary batteries, EVs, PV, household loads,
    and heat pumps.
    """

    def __init__(self, der_specs):
        if not der_specs:
            raise ValueError("der_specs must not be empty")

        ids = [spec["id"] for spec in der_specs]
        if len(ids) != len(set(ids)):
            raise ValueError("DER IDs must be unique")

        self.resources = {
            spec["id"]: create_der(spec)
            for spec in der_specs
        }

        self.aggregator = FlexibilityAggregator()
        self.disaggregator = IntervalProportionalDisaggregator()

    def get_individual_flexibility(self, horizon_h, step):
        result = {}

        for der_id, resource in self.resources.items():
            p_min, p_max = resource.calculate_flexibility(
                horizon_h=horizon_h,
                step=step,
            )
            state = resource.get_state(step)

            result[der_id] = {
                "p_min_kw": p_min,
                "p_max_kw": p_max,
                "der_type": state["der_type"],
                "available": state["available"],
            }

        return result

    def dispatch_aggregate_request(self, request_kw, horizon_h, step):
        individual = self.get_individual_flexibility(
            horizon_h=horizon_h,
            step=step,
        )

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
            "clipped": abs(
                aggregate_setpoint_kw - float(request_kw)
            ) > 1e-9,
        }

    def apply_dispatch(self, individual_setpoints, dt_h, step):
        for der_id, setpoint_kw in individual_setpoints.items():
            self.resources[der_id].apply_setpoint(
                power_kw=setpoint_kw,
                dt_h=dt_h,
                step=step,
            )

    def get_states(self, step):
        return {
            der_id: resource.get_state(step)
            for der_id, resource in self.resources.items()
        }
