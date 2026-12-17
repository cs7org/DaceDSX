class IntervalProportionalDisaggregator:
    """
    Disaggregate an aggregate absolute power target across arbitrary
    individual feasible intervals [p_min_i, p_max_i].

    This is needed once PV and loads are introduced because their feasible
    intervals do not necessarily contain zero.

    Method:
        1. Clip aggregate target to the summed feasible interval.
        2. Start every DER at p_min_i.
        3. Move all DERs proportionally through their interval width until
           the aggregate target is reached.

    For alpha in [0, 1]:
        p_i = p_min_i + alpha * (p_max_i - p_min_i)
    """

    @staticmethod
    def disaggregate(request_kw, individual_flexibility):
        if not individual_flexibility:
            raise ValueError("individual_flexibility must not be empty")

        p_min_agg = sum(
            values["p_min_kw"]
            for values in individual_flexibility.values()
        )
        p_max_agg = sum(
            values["p_max_kw"]
            for values in individual_flexibility.values()
        )

        request_kw = float(request_kw)
        aggregate_setpoint_kw = max(
            p_min_agg,
            min(request_kw, p_max_agg),
        )

        widths = {
            der_id: values["p_max_kw"] - values["p_min_kw"]
            for der_id, values in individual_flexibility.items()
        }
        total_width = sum(widths.values())

        if total_width <= 1e-12:
            setpoints = {
                der_id: values["p_min_kw"]
                for der_id, values in individual_flexibility.items()
            }
            return (
                aggregate_setpoint_kw,
                p_min_agg,
                p_max_agg,
                setpoints,
            )

        alpha = (
            aggregate_setpoint_kw - p_min_agg
        ) / total_width

        alpha = max(0.0, min(alpha, 1.0))

        setpoints = {}
        for der_id, values in individual_flexibility.items():
            setpoints[der_id] = (
                values["p_min_kw"]
                + alpha * widths[der_id]
            )

        return (
            aggregate_setpoint_kw,
            p_min_agg,
            p_max_agg,
            setpoints,
        )
