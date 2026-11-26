from django.urls import include, path

from .views import QuienEres

urlpatterns = [
    path('auth/', include('cuentas.urls')),
    path('salas/', include('salas.urls')),
    path('cola/', include('salas.urls_cola')),
    path('clasificacion/', include('clasificacion.urls')),
    path('amigos/', include('amigos.urls')),
    path('servidor/', QuienEres.as_view()),
]
