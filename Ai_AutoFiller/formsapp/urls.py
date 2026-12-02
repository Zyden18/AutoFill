from django.urls import path
from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("api/parse/", views.parse_form, name="parse_form"),
    path("api/prefill/", views.prefill, name="prefill"),
    path("api/submit/", views.submit_form, name="submit_form"),
]
