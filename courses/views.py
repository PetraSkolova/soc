from django.shortcuts import render, redirect
from django.contrib.auth.forms import UserCreationForm
from django.contrib import messages
from .models import Course
from django.shortcuts import render, get_object_or_404
from .models import Course, Lesson
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from .models import Lesson, UserProgress

def index(request):
    courses = Course.objects.all()
    context = {'courses': courses}
    return render(request, 'courses/index.html', context)

# Nová funkcia pre registráciu
def register(request):
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            form.save()
            username = form.cleaned_data.get('username')
            messages.success(request, f'Účet pre {username} bol úspešne vytvorený! Teraz sa môžeš prihlásiť.')
            return redirect('courses:index') # Po registrácii ho presmerujeme na úvodnú stránku
    else:
        form = UserCreationForm()
    
    context = {'form': form}
    return render(request, 'courses/register.html', context)

def course_detail(request, course_id):
    # Vyhľadá kurz podľa ID alebo vráti chybu 404, ak neexistuje
    course = get_object_or_404(Course, id=course_id)
    # Získa všetky lekcie patriace do tohto kurzu, zoradené podľa poradia
    lessons = course.lessons.all().order_by('order')
    
    context = {
        'course': course,
        'lessons': lessons,
    }
    return render(request, 'courses/course_detail.html', context)

@login_required
def lesson_detail(request, lesson_id):
    lesson = get_object_or_404(Lesson, id=lesson_id)
    
    # Zistíme, či už záznam o pokroku pre tohto používateľa a lekciu existuje
    progress, created = UserProgress.objects.get_or_create(
        user=request.user, 
        lesson=lesson
    )

    if request.method == 'POST':
        # Ak lekcia ešte nebola dokončená, pripočítame body
        if not progress.is_completed:
            progress.is_completed = True
            progress.earned_xp = 50  # Hodnota XP za úspešné splnenie lekcie
            progress.save()

            # Aktualizujeme celkové XP a level používateľa
            profile = request.user.userprofile
            profile.xp_points += 50
            profile.level = (profile.xp_points // 100) + 1  # Každých 100 XP = nový level
            profile.save()

        return redirect('courses:course_detail', course_id=lesson.course.id)

    context = {
        'lesson': lesson,
        'progress': progress,
    }
    return render(request, 'courses/lesson_detail.html', context)