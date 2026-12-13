from django.conf import settings
from rest_framework import serializers


class TripRequestSerializer(serializers.Serializer):
    start = serializers.CharField(max_length=200)
    finish = serializers.CharField(max_length=200)
    corridor_miles = serializers.FloatField(
        required=False, min_value=1, max_value=settings.ROUTING["MAX_CORRIDOR_MILES"]
    )
    start_fuel = serializers.FloatField(required=False, min_value=0, max_value=1)
    stop_penalty = serializers.FloatField(required=False, min_value=0, max_value=1000)
