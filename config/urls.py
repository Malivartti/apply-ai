from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path

from applications.pages import application_page


def health(request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("", application_page, name="application_page"),
    path("manage-1a60d0f968fd7e64d995/", admin.site.urls),
    path("health/", health),
    path("api/", include("applications.urls")),
]
