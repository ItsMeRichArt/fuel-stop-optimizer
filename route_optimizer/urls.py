from django.urls import path
from route_optimizer.views import compute_route

urlpatterns = [
    path('route/', compute_route, name='compute-route'),
]
