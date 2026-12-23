from django.urls import path

from django_startr.account import views

app_name = "account"
urlpatterns = [
    path("", views.home, name="home"),
    path("two-step/", views.two_step, name="two_step"),
]
