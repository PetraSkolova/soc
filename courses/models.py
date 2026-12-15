from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver


# 1. Profil používateľa (rola, XP body, level a profilová fotka)
class UserProfile(models.Model):
    ROLE_STUDENT = 'student'
    ROLE_LECTURER = 'lecturer'
    ROLE_ADMIN = 'admin'

    ROLE_CHOICES = [
        (ROLE_STUDENT, 'Žiak'),
        (ROLE_LECTURER, 'Lektor'),
        (ROLE_ADMIN, 'Admin'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_STUDENT)
    xp_points = models.IntegerField(default=0)
    level = models.IntegerField(default=1)
    profile_picture = models.ImageField(upload_to='profile_pics/', blank=True, null=True)

    @property
    def is_lecturer(self):
        return self.role == self.ROLE_LECTURER

    @property
    def is_admin(self):
        return self.role == self.ROLE_ADMIN or self.user.is_superuser

    def __str__(self):
        return f"{self.user.username} [{self.get_role_display()}] (Level: {self.level}, XP: {self.xp_points})"


# Žiadosť o rolu lektora
class LecturerRoleRequest(models.Model):
    STATUS_PENDING = 'pending'
    STATUS_APPROVED = 'approved'
    STATUS_REJECTED = 'rejected'

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Čaká na posúdenie'),
        (STATUS_APPROVED, 'Schválená'),
        (STATUS_REJECTED, 'Zamietnutá'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='lecturer_requests')
    reason = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING)
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user.username} -> Lektor ({self.get_status_display()})"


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
    created_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_courses',
    )
    students = models.ManyToManyField(
        User,
        blank=True,
        related_name='enrolled_courses',
    )

    def can_edit(self, user):
        if not user or not user.is_authenticated:
            return False
        profile = getattr(user, 'userprofile', None)
        if user.is_superuser or (profile and profile.is_admin):
            return True
        return bool(profile and profile.is_lecturer and self.created_by_id == user.id)

    def __str__(self):
        return f"{self.title} ({self.get_language_display()})"


# 2b. Kapitoly v kurze
class Chapter(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='chapters')
    title = models.CharField(max_length=200)
    order = models.IntegerField(default=1)
    description = models.TextField(blank=True)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return f"{self.course.title} - {self.order}. {self.title}"


# 3. Podkapitoly / Lekcie / Úlohy
class Lesson(models.Model):
    TOPIC_OUTPUT = 'output'
    TOPIC_CONDITIONS = 'conditions'
    TOPIC_LOOPS = 'loops'

    TOPIC_CHOICES = [
        (TOPIC_OUTPUT, 'Výpisy textov'),
        (TOPIC_CONDITIONS, 'Podmienky'),
        (TOPIC_LOOPS, 'Cykly'),
    ]

    MODE_FULL_CODE = 'full_code'
    MODE_FILL_BLANK = 'fill_blank'

    MODE_CHOICES = [
        (MODE_FULL_CODE, 'Písanie celého kódu'),
        (MODE_FILL_BLANK, 'Dopĺňanie dielu kódu'),
    ]

    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name='lessons')
    chapter = models.ForeignKey(
        Chapter,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='lessons',
    )
    title = models.CharField(max_length=200)
    order = models.IntegerField(default=1)
    topic_type = models.CharField(max_length=20, choices=TOPIC_CHOICES, default=TOPIC_OUTPUT)
    task_mode = models.CharField(max_length=20, choices=MODE_CHOICES, default=MODE_FULL_CODE)
    theory = models.TextField()
    task_description = models.TextField()
    highlighted_commands = models.CharField(
        max_length=255,
        blank=True,
        help_text="Príkazy oddelené čiarkou, napr.: print(),if,elif,else,for,while",
    )
    starter_code = models.TextField(
        blank=True,
        help_text="Predvyplnený kód (napr. kostra pri dopĺňaní dielu kódu).",
    )
    expected_lines = models.TextField(
        blank=True,
        help_text="Voliteľné: očakávané riadky (každý na novom riadku). Ak necháš prázdne, kontroluje sa výstup a syntax.",
    )
    expected_output = models.CharField(max_length=255, default="Ahoj SOČ!")

    class Meta:
        ordering = ['order', 'id']

    def get_command_list(self):
        if not self.highlighted_commands:
            return []
        return [cmd.strip() for cmd in self.highlighted_commands.split(',') if cmd.strip()]

    def get_expected_lines_list(self):
        if not self.expected_lines:
            return []
        return [line.rstrip('\r') for line in self.expected_lines.splitlines() if line.strip()]

    def __str__(self):
        return f"{self.course.title} - {self.title}"


# 4. Sledovanie pokroku (dokončené lekcie + získané body + posledný kód)
class UserProgress(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    lesson = models.ForeignKey(Lesson, on_delete=models.CASCADE)
    student_code = models.TextField(blank=True, default="")
    is_completed = models.BooleanField(default=False)
    earned_xp = models.IntegerField(default=0)
    completed_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        status = "Dokončené" if self.is_completed else "Rozpracované"
        return f"{self.user.username} - {self.lesson.title} ({status})"


@receiver(post_save, sender=User)
def create_user_profile(sender, instance, created, **kwargs):
    if created:
        role = UserProfile.ROLE_ADMIN if instance.is_superuser else UserProfile.ROLE_STUDENT
        UserProfile.objects.create(user=instance, role=role)


@receiver(post_save, sender=User)
def save_user_profile(sender, instance, created, **kwargs):
    if hasattr(instance, 'userprofile'):
        instance.userprofile.save()