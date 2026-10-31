from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib import messages
from .models import Course, Lesson, UserProgress, UserProfile

def index(request):
    courses = Course.objects.all()
    context = {'courses': courses}
    return render(request, 'courses/index.html', context)

def register(request):
    if request.method == 'POST':
        form = UserCreationForm(request.POST)
        if form.is_valid():
            form.save()
            username = form.cleaned_data.get('username')
            messages.success(request, f'Účet pre {username} bol úspešne vytvorený! Teraz sa môžeš prihlásiť.')
            return redirect('login')
    else:
        form = UserCreationForm()
    
    context = {'form': form}
    return render(request, 'courses/register.html', context)

def course_detail(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    lessons = course.lessons.all().order_by('order')
    
    context = {
        'course': course,
        'lessons': lessons,
    }
    return render(request, 'courses/course_detail.html', context)

def lesson_detail(request, lesson_id):
    lesson = get_object_or_404(Lesson, id=lesson_id)
    progress = None
    
    if request.user.is_authenticated:
        progress, created = UserProgress.objects.get_or_create(
            user=request.user, 
            lesson=lesson
        )

        if request.method == 'POST':
            student_code = request.POST.get('student_code', '')
            
            # Jednoduché overenie správnosti kódu (môže obsahovať print alebo byť vyplnený)
            if "print" in student_code or len(student_code.strip()) > 3:
                if not progress.is_completed:
                    progress.is_completed = True
                    progress.earned_xp = 50
                    progress.save()

                    profile, created = UserProfile.objects.get_or_create(user=request.user)
                    profile.xp_points += 50
                    profile.level = (profile.xp_points // 100) + 1  
                    profile.save()

                messages.success(request, 'Výborne! Kód je správny, získal/a si +50 XP.')
                return redirect('courses:course_detail', course_id=lesson.course.id)
            else:
                messages.error(request, 'Kód nespĺňa zadanie alebo je prázdny. Skús to znova.')

    context = {
        'lesson': lesson,
        'progress': progress,
    }
    return render(request, 'courses/lesson_detail.html', context)

@login_required
def dashboard(request):
    profile, created = UserProfile.objects.get_or_create(user=request.user)
    courses = Course.objects.all()
    progress = UserProgress.objects.filter(user=request.user, is_completed=True)
    
    context = {
        'profile': profile,
        'courses': courses,
        'progress': progress,
    }
    return render(request, 'courses/dashboard.html', context)