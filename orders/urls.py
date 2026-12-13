from django.urls import path
from . import views

urlpatterns = [
    path('register/', views.register, name='register'),

    path('', views.orders_list, name='orders_list'),
    path('dashboard/', views.dashboard, name='main_dashboard'),

    path('refunds/', views.refund_dashboard, name='refund_dashboard'),
    path('refunds/<int:refund_id>/update/', views.update_refund_status, name='update_refund_status'),
    path('refunds/request/<int:order_id>/', views.request_refund, name='request_refund'),
    path('<int:order_id>/', views.order_detail, name='order_detail'),
]