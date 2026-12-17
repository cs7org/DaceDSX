from abc import ABC, abstractmethod


class DistributedEnergyResource(ABC):
    """Common interface for all DER models.

    Sign convention:
        power > 0: consumption/charging from the grid
        power < 0: injection/discharging to the grid
    """

    def __init__(self, der_id):
        self.der_id = str(der_id)

    @abstractmethod
    def calculate_flexibility(self, horizon_h, step):
        """Return absolute feasible interval (p_min_kw, p_max_kw)."""
        raise NotImplementedError

    @abstractmethod
    def apply_setpoint(self, power_kw, dt_h, step):
        """Apply one feasible setpoint for one time step."""
        raise NotImplementedError

    @abstractmethod
    def get_state(self, step):
        """Return the current DER state as a dictionary."""
        raise NotImplementedError
