from django.urls import path
from . import views

app_name = 'api'

urlpatterns = [
    path('auth/login/', views.api_login, name='api_login'),
    path('auth/logout/', views.api_logout, name='api_logout'),
    path('auth/me/', views.api_me, name='api_me'),
    path('sync/pull/', views.sync_pull, name='sync_pull'),
    path('sync/push/', views.sync_push, name='sync_push'),
    path('cierre/crear/', views.api_cierre_crear, name='api_cierre_crear'),
]
