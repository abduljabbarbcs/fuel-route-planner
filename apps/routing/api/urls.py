from django.urls import path

from . import views

app_name = "routing"

urlpatterns = [
    path("route-plan/", views.RoutePlanView.as_view(), name="route-plan"),
    path("route-plan/map/", views.route_plan_map, name="route-plan-map"),
]
