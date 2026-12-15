from django.urls import path
from . import views

app_name = 'courses'

urlpatterns = [
    path('', views.index, name='index'),
    path("register/", views.register_view, name="register"),
    path("verify/<str:token>/", views.verify_email_view, name="verify_email"),
    path('course/<int:course_id>/', views.course_detail, name='course_detail'),
    path('lesson/<int:lesson_id>/', views.lesson_detail, name='lesson_detail'), # <-- Nová cesta pre lekciu
    path('dashboard/', views.dashboard, name='dashboard'),
    path('lesson/<int:lesson_id>/delete/', views.delete_lesson, name='delete_lesson'),
    path('course/<int:course_id>/add-lesson/', views.create_lesson, name='create_lesson'),
    path('course/<int:course_id>/delete/', views.delete_course, name='delete_course'),
    path('course/add/', views.create_course, name='create_course'),
    path('profile/', views.profile_view, name='profile'),
    path('profile/edit/', views.edit_profile_view, name='edit_profile'),
    path('role/request-lecturer/', views.request_lecturer_role, name='request_lecturer_role'),
    path('role/lecturer-requests/', views.manage_lecturer_requests, name='manage_lecturer_requests'),
    path('role/lecturer-requests/<int:request_id>/<str:action>/', views.review_lecturer_request, name='review_lecturer_request'),
    path('lesson/<int:lesson_id>/edit/', views.edit_lesson, name='edit_lesson'),
    path('course/<int:course_id>/students/', views.manage_course_students, name='manage_course_students'),
    path('course/<int:course_id>/clone/', views.clone_course, name='clone_course'),
    ]