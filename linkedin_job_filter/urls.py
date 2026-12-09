from django.contrib import admin
from django.urls import include, path
from job_agent.views import home

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", home, name="home"),
    path("ingest/", include("job_ingestor.urls")),
    path("agent/", include("job_agent.urls")),
]
