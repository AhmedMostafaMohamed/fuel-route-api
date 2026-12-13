class RoutePlanningError(Exception):
    status_code = 400

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class LocationNotFound(RoutePlanningError):
    status_code = 400


class LocationOutsideUSA(RoutePlanningError):
    status_code = 400


class NoRouteFound(RoutePlanningError):
    status_code = 422


class NoFeasibleFuelPlan(RoutePlanningError):
    status_code = 422


class UpstreamServiceError(RoutePlanningError):
    status_code = 502
