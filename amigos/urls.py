from django.urls import path

from . import views

urlpatterns = [
    path('', views.Lista.as_view()),
    path('avisos/', views.Avisos.as_view()),
    path('solicitudes/', views.Solicitar.as_view()),
    path('solicitudes/<str:usuario>/aceptar/', views.Aceptar.as_view()),
    path('solicitudes/<str:usuario>/rechazar/', views.Rechazar.as_view()),
    path('invitaciones/<str:usuario>/', views.RechazarInvitacion.as_view()),
    path('<str:usuario>/invitar/', views.Invitar.as_view()),
    path('quitar/<str:usuario>/', views.Quitar.as_view()),
]
