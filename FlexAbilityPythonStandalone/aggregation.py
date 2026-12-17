class FlexibilityAggregator:
    """
    Aggregate independent DER flexibility intervals.

    For independent batteries:
        P_min,agg = sum(P_min,i)
        P_max,agg = sum(P_max,i)
    """

    @staticmethod
    def aggregate(individual_flexibility):
        if not individual_flexibility:
            raise ValueError("individual_flexibility must not be empty")

        p_min_agg = sum(values["p_min_kw"] for values in individual_flexibility.values())
        p_max_agg = sum(values["p_max_kw"] for values in individual_flexibility.values())
        return p_min_agg, p_max_agg


class ProportionalDisaggregator:
    """
    Allocate an aggregate request to individual batteries.

    Strategy:
    - charging request (> 0): allocate proportional to each battery's P_max
    - discharging request (< 0): allocate proportional to each battery's
      available discharge magnitude (-P_min)

    The aggregate request is clipped to the aggregate feasible interval first.
    """

    @staticmethod
    def disaggregate(request_kw, individual_flexibility):
        if not individual_flexibility:
            raise ValueError("individual_flexibility must not be empty")

        p_min_agg, p_max_agg = FlexibilityAggregator.aggregate(
            individual_flexibility
        )

        request_kw = float(request_kw)
        aggregate_setpoint_kw = max(
            p_min_agg,
            min(request_kw, p_max_agg),
        )

        setpoints = {battery_id: 0.0 for battery_id in individual_flexibility}

        if abs(aggregate_setpoint_kw) < 1e-12:
            return aggregate_setpoint_kw, p_min_agg, p_max_agg, setpoints

        if aggregate_setpoint_kw > 0:
            available = {
                battery_id: max(0.0, values["p_max_kw"])
                for battery_id, values in individual_flexibility.items()
            }
        else:
            available = {
                battery_id: max(0.0, -values["p_min_kw"])
                for battery_id, values in individual_flexibility.items()
            }

        total_available = sum(available.values())
        if total_available <= 0:
            return 0.0, p_min_agg, p_max_agg, setpoints

        for battery_id, capacity_kw in available.items():
            share = capacity_kw / total_available
            setpoints[battery_id] = aggregate_setpoint_kw * share

        return aggregate_setpoint_kw, p_min_agg, p_max_agg, setpoints
