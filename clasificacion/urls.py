from django.urls import path

from . import views

urlpatterns = [
    path('', views.Tabla.as_view()),
    path('yo/', views.Yo.as_view()),
    path('jugadores/<str:usuario>/', views.Perfil.as_view()),
    path('jugadores/<str:usuario>/partidas/', views.PartidasDeUnJugador.as_view()),
    path('detalle/<int:identificador>/', views.Detalle.as_view()),
    path('temporadas/', views.Temporadas.as_view()),
    path('temporadas/<int:numero>/', views.TablaDeUnaTemporada.as_view()),
    path('temporadas/<int:numero>/visto/', views.TemporadaVista.as_view()),
    path('partidas/<str:codigo>/', views.Partida.as_view()),
]
