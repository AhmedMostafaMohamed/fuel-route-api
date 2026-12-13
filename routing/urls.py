from django.urls import path

from . import views

urlpatterns = [
    path("trip/", views.TripPlanView.as_view(), name="trip-plan"),
    path("trip/map/", views.TripMapView.as_view(), name="trip-map"),
    path("health/", views.HealthView.as_view(), name="health"),
]
