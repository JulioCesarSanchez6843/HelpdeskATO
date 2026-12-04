from django.contrib import admin
from django.urls import path, include

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("apps.accounts.urls")),
    path("tickets/", include("apps.tickets.urls")),
    path("catalogo/", include("apps.catalog.urls")),
    path("reportes/", include("apps.dashboard.urls")),
    path("actividad/", include("apps.actividad.urls")),
    path("manuales/", include("apps.manuales.urls")),
]