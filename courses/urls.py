from django.urls import path
from . import views

app_name = 'courses'

urlpatterns = [
    path('', views.index, name='index'),
    path('register/', views.register, name='register'),
    path('course/<int:course_id>/', views.course_detail, name='course_detail'),
    path('lesson/<int:lesson_id>/', views.lesson_detail, name='lesson_detail'), # <-- Nová cesta pre lekciu
    path('dashboard/', views.dashboard, name='dashboard'),
    path('lesson/<int:lesson_id>/delete/', views.delete_lesson, name='delete_lesson'),
    path('course/<int:course_id>/add-lesson/', views.create_lesson, name='create_lesson'),
    path('course/<int:course_id>/delete/', views.delete_course, name='delete_course'),
    path('course/add/', views.create_course, name='create_course'),
    path('profile/', views.profile_view, name='profile'),
    path('profile/edit/', views.edit_profile_view, name='edit_profile'),
    ]