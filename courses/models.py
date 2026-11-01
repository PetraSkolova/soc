from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver

# 1. Profil používateľa (XP body a level)
class UserProfile(models.Model):
    user = models.OneToOneField(User, on_delete=models.CASCADE)
    xp_points = models.IntegerField(default=0)
    level = models.IntegerField(default=1)
    profile_picture = models.ImageField(upload_to='profile_pics/', blank=True, null=True) # <-- Pridané pole pre fotku

    def __str__(self):
        return f"{self.user.username} (Level: {self.level}, XP: {self.xp_points})"

# 2. Kurzy
class Course(models.Model):
    LANGUAGE_CHOICES = [
        ('python', 'Python'),
        ('csharp', 'C#'),
        ('cpp', 'C++'),
    ]
    
    title = models.CharField(max_length=200)
    description = models.TextField()
    language = models.CharField(max_length=20, choices=LANGUAGE_CHOICES, default='python')
    image = models.ImageField(upload_to='courses/', blank=True, null=True)

    def __str__(self):
        return f"{self.title} ({self.get_language_display()})"

# 3. Lekcie
class Lesson(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='lessons')
    title = models.CharField(max_length=200)
    order = models.IntegerField(default=1)
    theory = models.TextField()
    task_description = models.TextField()
    expected_output = models.CharField(max_length=255, default="Ahoj SOČ!") # <- Toto pole bude obsahovať očakávaný výstup

    def __str__(self):
        return f"{self.course.title} - {self.title}"

# 4. Sledovanie pokroku (dokončené lekcie + získané body)
class UserProgress(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE)
    is_completed = models.BooleanField(default=False)
    earned_xp = models.IntegerField(default=0)  # Sledovanie bodov získaných za túto lekciu
    completed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        status = "Dokončené" if self.is_completed else "Rozpracované"
        return f"{self.user.username} - {self.lesson.title} ({status})"

@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.create(user=instance)

@receiver(post_save, sender=User)
def save_user_profile(sender, instance, created, **kwargs):
    # Ošetrí, aby sa profil uložil pri každej aktualizácii usera
    if hasattr(instance, 'userprofile'):
        instance.userprofile.save()