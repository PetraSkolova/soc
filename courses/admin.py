from django.contrib import admin
from .models import UserProfile, Course, Lesson, UserProgress

# Zaregistrujeme modely, aby boli viditeľné v administrácii
admin.site.register(UserProfile)
admin.site.register(Course)
admin.site.register(Lesson)
admin.site.register(UserProgress)