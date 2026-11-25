from django.urls import path

from . import views

urlpatterns = [
    path('', views.Tabla.as_view()),
    path('yo/', views.Yo.as_view()),
    path('jugadores/<str:usuario>/', views.Perfil.as_view()),
    path('partidas/<str:codigo>/', views.Partida.as_view()),
]
