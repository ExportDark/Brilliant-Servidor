from django.urls import path

from . import views_cola

urlpatterns = [
    path('', views_cola.Cola.as_view(), name='cola'),
    path('aceptar/', views_cola.Aceptar.as_view(), name='cola-aceptar'),
    path('rechazar/', views_cola.Rechazar.as_view(), name='cola-rechazar'),
    path('salir/', views_cola.Salir.as_view(), name='cola-salir'),
]
