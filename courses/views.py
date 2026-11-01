import sys
import io
import subprocess
import tempfile
import os
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib.admin.views.decorators import staff_member_required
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
    code_output = ""
    last_code = ""
    
    if request.user.is_authenticated:
        progress, created = UserProgress.objects.get_or_create(
            user=request.user, 
            lesson=lesson
        )

    if request.method == 'POST':
        student_code = request.POST.get('student_code', '')
        last_code = student_code
        
        execution_success = False
        lang = lesson.course.language  # Zistíme jazyk aktuálneho kurzu ('python', 'csharp', 'cpp')
        
        try:
            if lang == 'python':
                # 1. Spustenie Python kódu
                output_buffer = io.StringIO()
                sys.stdout = output_buffer
                exec(student_code, {})
                sys.stdout = sys.__stdout__
                code_output = output_buffer.getvalue().strip()
                execution_success = True
                
            elif lang == 'cpp':
                # 2. Spustenie C++ kódu (vyžaduje g++ v systéme)
                with tempfile.NamedTemporaryFile(suffix='.cpp', delete=False, mode='w', encoding='utf-8') as f:
                    f.write(student_code)
                    cpp_filename = f.name
                
                exe_filename = cpp_filename + '.exe'
                
                compile_result = subprocess.run(['g++', cpp_filename, '-o', exe_filename], capture_output=True, text=True)
                
                if compile_result.returncode != 0:
                    code_output = f"Kompilačná chyba:\n{compile_result.stderr.strip()}"
                    execution_success = False
                else:
                    run_result = subprocess.run([exe_filename], capture_output=True, text=True, timeout=3)
                    code_output = run_result.stdout.strip()
                    if run_result.stderr:
                        code_output += "\n" + run_result.stderr.strip()
                    execution_success = (run_result.returncode == 0)
                
                if os.path.exists(cpp_filename): os.remove(cpp_filename)
                if os.path.exists(exe_filename): os.remove(exe_filename)

            elif lang == 'csharp':
                # 3. Spustenie C# kódu (vyžaduje .NET SDK / dotnet v systéme)
                with tempfile.TemporaryDirectory() as temp_dir:
                    if "Main" not in student_code and "Console" in student_code:
                        wrapped_code = f"""
                        using System;
                        class Program {{
                            static void Main(string[] args) {{
                                {student_code}
                            }}
                        }}
                        """
                    else:
                        wrapped_code = student_code
                        
                    cs_file = os.path.join(temp_dir, "Program.cs")
                    
                    subprocess.run(['dotnet', 'new', 'console', '--no-restore', '--force', '-o', temp_dir], capture_output=True)
                    with open(cs_file, 'w', encoding='utf-8') as f:
                        f.write(wrapped_code)
                        
                    run_result = subprocess.run(['dotnet', 'run', '--project', temp_dir], capture_output=True, text=True, timeout=5)
                    code_output = run_result.stdout.strip()
                    if run_result.stderr:
                        code_output += "\n" + run_result.stderr.strip()
                    execution_success = (run_result.returncode == 0)
                
        except Exception as e:
            sys.stdout = sys.__stdout__
            code_output = f"Chyba pri spúšťaní: {e}"
            execution_success = False

        expected = lesson.expected_output.strip()

        if execution_success and code_output == expected:
            if request.user.is_authenticated and progress and not progress.is_completed:
                progress.is_completed = True
                progress.earned_xp = 50
                progress.save()

                profile, created = UserProfile.objects.get_or_create(user=request.user)
                profile.xp_points += 50
                profile.level = (profile.xp_points // 100) + 1  
                profile.save()

            messages.success(request, f'Výborne! Výstup "{code_output}" je správny. Získal/a si +50 XP.')
        else:
            if not execution_success and lang != 'cpp':
                messages.error(request, f'Chyba pri behu programu:\n{code_output}')
            else:
                messages.error(request, f'Nesprávny výstup. Očakávalo sa: "{expected}", ale tvoj výstup bol: "{code_output}".')

    context = {
        'lesson': lesson,
        'progress': progress,
        'code_output': code_output,
        'last_code': last_code,
    }
    return render(request, 'courses/lesson_detail.html', context)

@login_required
def dashboard(request):
    profile, created = UserProfile.objects.get_or_create(user=request.user)
    courses = Course.objects.all()
    
    # Získame ID lekcií, ktoré už používateľ úspešne dokončil
    completed_lesson_ids = UserProgress.objects.filter(
        user=request.user, is_completed=True
    ).values_list('lesson_id', flat=True)
    
    # Pre každý kurz vypočítame percento splnenia pre progress bar
    courses_with_progress = []
    for course in courses:
        lessons = course.lessons.all()
        total_lessons = lessons.count()
        
        if total_lessons > 0:
            completed_count = lessons.filter(id__in=completed_lesson_ids).count()
            progress_percent = int((completed_count / total_lessons) * 100)
        else:
            progress_percent = 0
            
        courses_with_progress.append({
            'course': course,
            'progress_percent': progress_percent,
            'completed_count': completed_count if total_lessons > 0 else 0,
            'total_lessons': total_lessons,
        })

    context = {
        'profile': profile,
        'courses_with_progress': courses_with_progress,
        'progress': UserProgress.objects.filter(user=request.user, is_completed=True),
    }
    return render(request, 'courses/dashboard.html', context)

@staff_member_required
def create_lesson(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    
    if request.method == 'POST':
        title = request.POST.get('title')
        order = request.POST.get('order', 1)
        theory = request.POST.get('theory')
        task_description = request.POST.get('task_description')
        expected_output = request.POST.get('expected_output')
        
        Lesson.objects.create(
            course=course,
            title=title,
            order=order,
            theory=theory,
            task_description=task_description,
            expected_output=expected_output
        )
        messages.success(request, f'Lekcia "{title}" bola úspešne vytvorená!')
        return redirect('courses:course_detail', course_id=course.id)
        
    context = {'course': course}
    return render(request, 'courses/create_lesson.html', context)

@staff_member_required
def delete_lesson(request, lesson_id):
    lesson = get_object_or_404(Lesson, id=lesson_id)
    course_id = lesson.course.id
    lesson.delete()
    messages.success(request, 'Lekcia bola úspešne vymazaná.')
    return redirect('courses:course_detail', course_id=course_id)

@staff_member_required
def delete_course(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    course.delete()
    messages.success(request, f'Kurz "{course.title}" bol úspešne vymazaný.')
    return redirect('courses:index')

@staff_member_required
def create_course(request):
    if request.method == 'POST':
        title = request.POST.get('title')
        description = request.POST.get('description')
        language = request.POST.get('language', 'python')
        
        Course.objects.create(
            title=title,
            description=description,
            language=language
        )
        messages.success(request, f'Kurz "{title}" bol úspešne vytvorený!')
        return redirect('courses:index')
        
    return render(request, 'courses/create_course.html')

@login_required
def profile_view(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    
    if request.method == 'POST':
        # Úprava mena a emailu štandardného User modelu
        new_username = request.POST.get('username')
        new_email = request.POST.get('email')
        
        if new_username:
            request.user.username = new_username
        if new_email is not None:
            request.user.email = new_email
        request.user.save()
        
        # Spracovanie profilovej fotky
        if 'profile_picture' in request.FILES:
            profile.profile_picture = request.FILES['profile_picture']
            profile.save()
            
        messages.success(request, 'Profil bol úspešne aktualizovaný!')
        return redirect('courses:profile')

    completed_progress = UserProgress.objects.filter(user=request.user, is_completed=True)
    completed_lessons_count = completed_progress.count()
    recent_progress = completed_progress.order_by('-id')[:5]
    
    context = {
        'profile': profile,
        'completed_lessons_count': completed_lessons_count,
        'recent_progress': recent_progress,
    }
    return render(request, 'courses/profile.html', context)

@login_required
def edit_profile_view(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    
    if request.method == 'POST':
        new_username = request.POST.get('username')
        new_email = request.POST.get('email')
        
        if new_username:
            request.user.username = new_username
        if new_email is not None:
            request.user.email = new_email
        request.user.save()
        
        if 'profile_picture' in request.FILES:
            profile.profile_picture = request.FILES['profile_picture']
            profile.save()
            
        messages.success(request, 'Profil bol úspešne aktualizovaný!')
        return redirect('courses:profile')
        
    return render(request, 'courses/edit_profile.html', {'profile': profile})