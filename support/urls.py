from django.urls import path
from . import views

urlpatterns = [
    path('chat/<int:order_id>/', views.chat, name="chat"),

    path('dashboard/', views.dashboard, name="support_dashboard"),

    path('manager-dashboard/', views.manager_dashboard, name="manager_dashboard"),

    path('risk-dashboard/', views.risk_dashboard, name='risk_dashboard'),

    path('dashboard/<int:conversation_id>/', views.conversation_detail, name="conversation_detail"),

    path('dashboard/stream/<int:conversation_id>/', views.conversation_stream, name="conversation_stream"),

    
]