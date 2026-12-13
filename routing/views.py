from urllib.parse import urlencode

from django.shortcuts import render
from django.urls import reverse
from rest_framework.response import Response
from rest_framework.views import APIView

from .serializers import TripRequestSerializer
from .services.exceptions import RoutePlanningError
from .services.planner import TripOptions, plan_trip


def _plan_from(data):
    serializer = TripRequestSerializer(data=data)
    if not serializer.is_valid():
        return None, Response({"errors": serializer.errors}, status=400)
    v = serializer.validated_data
    try:
        options = TripOptions.build(v.get("corridor_miles"), v.get("start_fuel"), v.get("stop_penalty"))
        result = plan_trip(v["start"], v["finish"], options)
    except RoutePlanningError as exc:
        return None, Response({"error": exc.message}, status=exc.status_code)
    return (result, v), None


class TripPlanView(APIView):
    def get(self, request):
        return self._handle(request, request.query_params)

    def post(self, request):
        return self._handle(request, request.data)

    def _handle(self, request, data):
        planned, error = _plan_from(data)
        if error:
            return error
        result, params = planned
        query = urlencode({k: v for k, v in params.items()})
        result["map_url"] = request.build_absolute_uri(f"{reverse('trip-map')}?{query}")
        return Response(result)


class TripMapView(APIView):
    def get(self, request):
        planned, error = _plan_from(request.query_params)
        if error:
            return error
        result, _ = planned
        return render(request, "routing/map.html", {"plan": result})


class HealthView(APIView):
    def get(self, request):
        from .services.station_index import get_index

        return Response({"status": "ok", "stations_loaded": len(get_index())})
