import ast
import io
import os
import re
import subprocess
import sys
import tempfile

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core import signing
from django.core.mail import send_mail
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .models import (
    Chapter,
    Course,
    LecturerRoleRequest,
    Lesson,
    UserProfile,
    UserProgress,
)


def _is_lecturer_or_admin(user):
    if not user.is_authenticated:
        return False
    profile = getattr(user, 'userprofile', None)
    return bool(user.is_superuser or (profile and (profile.is_lecturer or profile.is_admin)))


def _build_course_students_overview(course):
    total_lessons = course.lessons.count()
    students_data = []
    for student in course.students.select_related('userprofile').order_by('username'):
        completed_count = UserProgress.objects.filter(
            user=student,
            lesson__course=course,
            is_completed=True,
        ).count()
        percent = int((completed_count / total_lessons) * 100) if total_lessons > 0 else 0
        students_data.append({
            'user': student,
            'completed_count': completed_count,
            'total_lessons': total_lessons,
            'percent': percent,
        })
    return students_data


def _analyze_code_lines(code: str, lang: str, expected_lines: list[str] | None = None, compile_stderr: str = ""):
    raw_lines = code.splitlines() if code else [""]
    reports = []

    python_syntax_error = None
    if lang == 'python':
        try:
            ast.parse(code, mode='exec')
        except SyntaxError as exc:
            python_syntax_error = {
                'line': exc.lineno or 1,
                'message': f"Chyba syntaxe Pythonu: {exc.msg}",
            }

    compiler_error_lines = {}
    if lang in ('cpp', 'csharp') and compile_stderr:
        for match in re.finditer(r":(\d+):\d*:\s*(?:fatal\s+)?error:\s*(.+)", compile_stderr):
            line_num = int(match.group(1))
            msg = match.group(2).strip()
            compiler_error_lines[line_num] = f"Chyba kompilátora: {msg}"

    for idx, line_text in enumerate(raw_lines, start=1):
        stripped = line_text.strip()
        status = 'ok'
        message = 'Riadok je v poriadku.'

        if not stripped:
            status = 'neutral'
            message = 'Prázdny riadok.'
        elif lang == 'python' and python_syntax_error and python_syntax_error['line'] == idx:
            status = 'error'
            message = python_syntax_error['message']
        elif (
            lang == 'python'
            and stripped.startswith(('if ', 'elif ', 'else', 'for ', 'while ', 'def ', 'class ', 'try', 'except', 'finally'))
            and not stripped.endswith(':')
        ):
            status = 'error'
            message = "Na konci hlavičky bloku v Pythone chýba dvojbodka ':'."
        elif lang in ('cpp', 'csharp') and idx in compiler_error_lines:
            status = 'error'
            message = compiler_error_lines[idx]
        elif expected_lines and idx <= len(expected_lines):
            exp_line = expected_lines[idx - 1].strip()
            if exp_line and stripped != exp_line:
                status = 'error'
                message = f"Nesedí očakávaný riadok. Očakávané: {exp_line}"

        reports.append({
            'line': idx,
            'code': line_text,
            'status': status,
            'message': message,
        })

    has_line_errors = any(r['status'] == 'error' for r in reports)
    return reports, has_line_errors


def index(request):
    courses = Course.objects.all()
    context = {'courses': courses}
    return render(request, 'courses/index.html', context)


def register_view(request):
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '')

        if not username or not email or not password:
            messages.error(request, 'Vyplň používateľské meno, e-mail aj heslo.')
            return render(request, 'courses/register.html')

        if User.objects.filter(username__iexact=username).exists():
            messages.error(request, 'Toto používateľské meno už existuje.')
            return render(request, 'courses/register.html')

        if User.objects.filter(email__iexact=email).exists():
            messages.error(request, 'Tento e-mail je už zaregistrovaný.')
            return render(request, 'courses/register.html')

        payload = {
            'username': username,
            'email': email,
            'password': password,
        }
        token = signing.dumps(payload, salt='soc-email-verify')
        verify_url = request.build_absolute_uri(
            reverse('courses:verify_email', args=[token])
        )

        send_mail(
            subject='Potvrdenie registrácie | SOČ EdTech',
            message=(
                f'Ahoj {username},\n\n'
                f'pre dokončenie registrácie a vytvorenie účtu klikni na tento odkaz:\n'
                f'{verify_url}\n\n'
                f'Odkaz je platný 24 hodín.'
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[email],
            fail_silently=False,
        )

        messages.success(
            request,
            'Poslali sme ti potvrdzovací e-mail. Účet sa vytvorí až po kliknutí na odkaz v ňom.',
        )
        return redirect('login')

    return render(request, 'courses/register.html')


def verify_email_view(request, token):
    try:
        data = signing.loads(token, salt='soc-email-verify', max_age=86400)
    except signing.SignatureExpired:
        messages.error(request, 'Potvrdzovací odkaz vypršal. Zaregistruj sa znova.')
        return redirect('courses:register')
    except signing.BadSignature:
        messages.error(request, 'Neplatný potvrdzovací odkaz.')
        return redirect('courses:register')

    username = data['username']
    email = data['email']
    password = data['password']

    if (
        User.objects.filter(username__iexact=username).exists()
        or User.objects.filter(email__iexact=email).exists()
    ):
        messages.error(request, 'Účet s týmto menom alebo e-mailom už medzitým vznikol.')
        return redirect('courses:register')

    user = User.objects.create_user(username=username, email=email, password=password)
    UserProfile.objects.get_or_create(user=user)
    login(request, user)

    messages.success(request, 'E-mail potvrdený, účet bol vytvorený a si prihlásená.')
    return redirect('courses:dashboard')


def course_detail(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    chapters = course.chapters.prefetch_related('lessons').order_by('order', 'id')
    lessons = course.lessons.all().order_by('order', 'id')
    can_manage = course.can_edit(request.user)
    students_overview = _build_course_students_overview(course) if can_manage else []
    available_students = (
        User.objects.filter(userprofile__role=UserProfile.ROLE_STUDENT)
        .exclude(id__in=course.students.values_list('id', flat=True))
        .order_by('username')
        if can_manage else []
    )

    context = {
        'course': course,
        'chapters': chapters,
        'lessons': lessons,
        'can_manage': can_manage,
        'can_clone': _is_lecturer_or_admin(request.user),
        'students_overview': students_overview,
        'available_students': available_students,
    }
    return render(request, 'courses/course_detail.html', context)


def lesson_detail(request, lesson_id):
    lesson = get_object_or_404(Lesson, id=lesson_id)
    course = lesson.course
    can_manage = course.can_edit(request.user)
    progress = None
    code_output = ""
    last_code = ""
    line_reports = []
    has_line_errors = False

    if request.user.is_authenticated:
        progress, _ = UserProgress.objects.get_or_create(
            user=request.user,
            lesson=lesson
        )

    if request.method == 'POST':
        student_code = request.POST.get('student_code', '')
        last_code = student_code

        if request.user.is_authenticated and progress:
            progress.student_code = student_code
            progress.save()

        execution_success = False
        compile_stderr = ""
        lang = lesson.course.language

        try:
            if lang == 'python':
                ast.parse(student_code, mode='exec')
                output_buffer = io.StringIO()
                sys.stdout = output_buffer
                exec(student_code, {})
                sys.stdout = sys.__stdout__
                code_output = output_buffer.getvalue().strip()
                execution_success = True

            elif lang == 'cpp':
                with tempfile.NamedTemporaryFile(suffix='.cpp', delete=False, mode='w', encoding='utf-8') as f:
                    f.write(student_code)
                    cpp_filename = f.name

                exe_filename = cpp_filename + '.exe'
                compile_result = subprocess.run(['g++', cpp_filename, '-o', exe_filename], capture_output=True, text=True)

                if compile_result.returncode != 0:
                    compile_stderr = compile_result.stderr.strip()
                    code_output = f"Kompilačná chyba:\n{compile_stderr}"
                    execution_success = False
                else:
                    run_result = subprocess.run([exe_filename], capture_output=True, text=True, timeout=3)
                    code_output = run_result.stdout.strip()
                    if run_result.stderr:
                        code_output += "\n" + run_result.stderr.strip()
                    execution_success = (run_result.returncode == 0)

                if os.path.exists(cpp_filename):
                    os.remove(cpp_filename)
                if os.path.exists(exe_filename):
                    os.remove(exe_filename)

            elif lang == 'csharp':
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
                    compile_stderr = run_result.stderr.strip()
                    code_output = run_result.stdout.strip()
                    if run_result.stderr:
                        code_output += "\n" + run_result.stderr.strip()
                    execution_success = (run_result.returncode == 0)

        except SyntaxError as e:
            sys.stdout = sys.__stdout__
            code_output = f"Chyba syntaxe na riadku {e.lineno or '?'}: {e.msg}"
            execution_success = False
        except Exception as e:
            sys.stdout = sys.__stdout__
            code_output = f"Chyba pri spúšťaní: {e}"
            execution_success = False

        line_reports, has_line_errors = _analyze_code_lines(
            code=student_code,
            lang=lang,
            expected_lines=lesson.get_expected_lines_list(),
            compile_stderr=compile_stderr,
        )

        expected = lesson.expected_output.strip()

        if execution_success and not has_line_errors and code_output == expected:
            if request.user.is_authenticated and progress and not progress.is_completed:
                progress.is_completed = True
                progress.earned_xp = 50
                progress.save()

                profile, _ = UserProfile.objects.get_or_create(user=request.user)
                profile.xp_points += 50
                profile.level = (profile.xp_points // 100) + 1
                profile.save()

            messages.success(request, f'Výborne! Výstup "{code_output}" je správny. Získal/a si +50 XP.')
        else:
            if not execution_success or has_line_errors:
                messages.error(request, 'V kóde sa našla chyba. Pozri zvýraznené riadky a výstup konzoly.')
            else:
                messages.error(request, f'Nesprávny výstup. Očakávalo sa: "{expected}", ale tvoj výstup bol: "{code_output}".')

    lesson_students_sidebar = []
    if can_manage:
        completed_ids = set(
            UserProgress.objects.filter(lesson=lesson, is_completed=True).values_list('user_id', flat=True)
        )
        for student in course.students.order_by('username'):
            lesson_students_sidebar.append({
                'user': student,
                'completed': student.id in completed_ids,
            })

    initial_code = last_code or (progress.student_code if progress and progress.student_code else lesson.starter_code)

    context = {
        'lesson': lesson,
        'progress': progress,
        'code_output': code_output,
        'last_code': initial_code,
        'line_reports': line_reports,
        'has_line_errors': has_line_errors,
        'command_chips': lesson.get_command_list(),
        'can_manage': can_manage,
        'lesson_students_sidebar': lesson_students_sidebar,
    }
    return render(request, 'courses/lesson_detail.html', context)


@login_required
def dashboard(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    courses = Course.objects.all()

    completed_lesson_ids = UserProgress.objects.filter(
        user=request.user, is_completed=True
    ).values_list('lesson_id', flat=True)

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


@login_required
def create_lesson(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    if not course.can_edit(request.user):
        messages.error(request, 'Lekcie a testy môžeš pridávať iba do svojich vlastných kurzov.')
        return redirect('courses:course_detail', course_id=course.id)

    chapters = course.chapters.order_by('order', 'id')

    if request.method == 'POST':
        title = request.POST.get('title')
        order = request.POST.get('order', 1)
        chapter_id = request.POST.get('chapter_id')
        topic_type = request.POST.get('topic_type', Lesson.TOPIC_OUTPUT)
        task_mode = request.POST.get('task_mode', Lesson.MODE_FULL_CODE)
        theory = request.POST.get('theory')
        task_description = request.POST.get('task_description')
        highlighted_commands = request.POST.get('highlighted_commands', '')
        starter_code = request.POST.get('starter_code', '')
        expected_lines = request.POST.get('expected_lines', '')
        expected_output = request.POST.get('expected_output')

        chapter = chapters.filter(id=chapter_id).first() if chapter_id else None

        Lesson.objects.create(
            course=course,
            chapter=chapter,
            title=title,
            order=order,
            topic_type=topic_type,
            task_mode=task_mode,
            theory=theory,
            task_description=task_description,
            highlighted_commands=highlighted_commands,
            starter_code=starter_code,
            expected_lines=expected_lines,
            expected_output=expected_output,
        )
        messages.success(request, f'Lekcia "{title}" bola úspešne vytvorená!')
        return redirect('courses:course_detail', course_id=course.id)

    context = {'course': course, 'chapters': chapters}
    return render(request, 'courses/create_lesson.html', context)


@login_required
def edit_lesson(request, lesson_id):
    lesson = get_object_or_404(Lesson, id=lesson_id)
    if not lesson.course.can_edit(request.user):
        messages.error(request, 'Môžeš upravovať iba testy a lekcie vo svojich vlastných kurzoch.')
        return redirect('courses:lesson_detail', lesson_id=lesson.id)

    chapters = lesson.course.chapters.order_by('order', 'id')

    if request.method == 'POST':
        lesson.title = request.POST.get('title', lesson.title)
        lesson.order = request.POST.get('order', lesson.order)
        chapter_id = request.POST.get('chapter_id')
        lesson.chapter = chapters.filter(id=chapter_id).first() if chapter_id else None
        lesson.topic_type = request.POST.get('topic_type', lesson.topic_type)
        lesson.task_mode = request.POST.get('task_mode', lesson.task_mode)
        lesson.theory = request.POST.get('theory', lesson.theory)
        lesson.task_description = request.POST.get('task_description', lesson.task_description)
        lesson.highlighted_commands = request.POST.get('highlighted_commands', lesson.highlighted_commands)
        lesson.starter_code = request.POST.get('starter_code', lesson.starter_code)
        lesson.expected_lines = request.POST.get('expected_lines', lesson.expected_lines)
        lesson.expected_output = request.POST.get('expected_output', lesson.expected_output)
        lesson.save()
        messages.success(request, f'Lekcia / test "{lesson.title}" bola upravená.')
        return redirect('courses:course_detail', course_id=lesson.course.id)

    return render(request, 'courses/edit_lesson.html', {'lesson': lesson, 'chapters': chapters})


@login_required
def delete_lesson(request, lesson_id):
    lesson = get_object_or_404(Lesson, id=lesson_id)
    if not lesson.course.can_edit(request.user):
        messages.error(request, 'Môžeš mazať iba lekcie vo svojich vlastných kurzoch.')
        return redirect('courses:lesson_detail', lesson_id=lesson.id)

    course_id = lesson.course.id
    lesson.delete()
    messages.success(request, 'Lekcia bola úspešne vymazaná.')
    return redirect('courses:course_detail', course_id=course_id)


@login_required
def delete_course(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    if not course.can_edit(request.user):
        messages.error(request, 'Môžeš vymazať iba svoje vlastné kurzy.')
        return redirect('courses:course_detail', course_id=course.id)

    course.delete()
    messages.success(request, f'Kurz "{course.title}" bol úspešne vymazaný.')
    return redirect('courses:index')


@login_required
def create_course(request):
    if not _is_lecturer_or_admin(request.user):
        messages.error(request, 'Kurzy môže vytvárať iba lektor alebo admin.')
        return redirect('courses:index')

    if request.method == 'POST':
        title = request.POST.get('title')
        description = request.POST.get('description')
        language = request.POST.get('language', 'python')

        course = Course.objects.create(
            title=title,
            description=description,
            language=language,
            created_by=request.user,
        )

        # Predpripravíme 3 základné kapitoly (Výpisy textov, Podmienky, Cykly)
        Chapter.objects.create(course=course, title='Výpisy textov', order=1)
        Chapter.objects.create(course=course, title='Podmienky', order=2)
        Chapter.objects.create(course=course, title='Cykly', order=3)

        messages.success(request, f'Kurz "{title}" bol úspešne vytvorený spolu s kapitolami!')
        return redirect('courses:course_detail', course_id=course.id)

    return render(request, 'courses/create_course.html')


@login_required
def manage_course_students(request, course_id):
    course = get_object_or_404(Course, id=course_id)
    if not course.can_edit(request.user):
        messages.error(request, 'Žiakov môžeš priraďovať iba do svojich vlastných kurzov.')
        return redirect('courses:course_detail', course_id=course.id)

    if request.method == 'POST':
        action = request.POST.get('action')
        student_id = request.POST.get('student_id')
        student = get_object_or_404(User, id=student_id)

        if action == 'add':
            course.students.add(student)
            messages.success(request, f'Žiak {student.username} bol pridaný do kurzu.')
        elif action == 'remove':
            course.students.remove(student)
            messages.info(request, f'Žiak {student.username} bol odobratý z kurzu.')

    return redirect('courses:course_detail', course_id=course.id)


@login_required
def clone_course(request, course_id):
    if not _is_lecturer_or_admin(request.user):
        messages.error(request, 'Požičať a upraviť kurz si môže iba lektor alebo admin.')
        return redirect('courses:course_detail', course_id=course_id)

    original = get_object_or_404(Course, id=course_id)
    if request.method == 'POST':
        copied_course = Course.objects.create(
            title=f"{original.title} (kópia - {request.user.username})",
            description=original.description,
            language=original.language,
            image=original.image,
            created_by=request.user,
        )

        chapter_map = {}
        for ch in original.chapters.all().order_by('order', 'id'):
            new_ch = Chapter.objects.create(
                course=copied_course,
                title=ch.title,
                order=ch.order,
                description=ch.description,
            )
            chapter_map[ch.id] = new_ch

        for lesson in original.lessons.all().order_by('order', 'id'):
            Lesson.objects.create(
                course=copied_course,
                chapter=chapter_map.get(lesson.chapter_id),
                title=lesson.title,
                order=lesson.order,
                topic_type=lesson.topic_type,
                task_mode=lesson.task_mode,
                theory=lesson.theory,
                task_description=lesson.task_description,
                highlighted_commands=lesson.highlighted_commands,
                starter_code=lesson.starter_code,
                expected_lines=lesson.expected_lines,
                expected_output=lesson.expected_output,
            )
        messages.success(
            request,
            f'Kurz "{original.title}" bol skopírovaný do tvojich kurzov. Teraz ho môžeš ľubovoľne upravovať.',
        )
        return redirect('courses:course_detail', course_id=copied_course.id)

    return redirect('courses:course_detail', course_id=course_id)


@login_required
def profile_view(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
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


@login_required
def request_lecturer_role(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    existing_pending = LecturerRoleRequest.objects.filter(
        user=request.user,
        status=LecturerRoleRequest.STATUS_PENDING,
    ).first()

    if request.method == 'POST':
        if profile.role == UserProfile.ROLE_LECTURER or profile.is_admin:
            messages.info(request, 'Už máš rolu lektora alebo admina.')
            return redirect('courses:request_lecturer_role')

        if existing_pending:
            messages.info(request, 'Už máš odoslanú žiadosť, ktorá čaká na posúdenie.')
            return redirect('courses:request_lecturer_role')

        reason = request.POST.get('reason', '').strip()
        LecturerRoleRequest.objects.create(user=request.user, reason=reason)
        messages.success(request, 'Žiadosť o rolu lektora bola odoslaná adminovi.')
        return redirect('courses:request_lecturer_role')

    requests_history = LecturerRoleRequest.objects.filter(user=request.user).order_by('-created_at')
    return render(request, 'courses/request_lecturer.html', {
        'profile': profile,
        'existing_pending': existing_pending,
        'requests_history': requests_history,
    })


@login_required
def manage_lecturer_requests(request):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if not profile.is_admin:
        messages.error(request, 'Na správu žiadostí o rolu lektora nemáš oprávnenie.')
        return redirect('courses:dashboard')

    pending_requests = LecturerRoleRequest.objects.filter(
        status=LecturerRoleRequest.STATUS_PENDING
    ).select_related('user', 'user__userprofile').order_by('created_at')

    return render(request, 'courses/manage_lecturer_requests.html', {
        'pending_requests': pending_requests,
    })


@login_required
def review_lecturer_request(request, request_id, action):
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    if not profile.is_admin:
        messages.error(request, 'Na toto nemáš oprávnenie.')
        return redirect('courses:dashboard')

    if request.method == 'POST':
        role_req = get_object_or_404(LecturerRoleRequest, id=request_id)
        target_profile, _ = UserProfile.objects.get_or_create(user=role_req.user)

        if action == 'approve':
            role_req.status = LecturerRoleRequest.STATUS_APPROVED
            role_req.reviewed_at = timezone.now()
            role_req.save()

            target_profile.role = UserProfile.ROLE_LECTURER
            target_profile.save()
            messages.success(request, f'Rola lektora bola schválená pre používateľa {role_req.user.username}.')
        elif action == 'reject':
            role_req.status = LecturerRoleRequest.STATUS_REJECTED
            role_req.reviewed_at = timezone.now()
            role_req.save()
            messages.info(request, f'Žiadosť používateľa {role_req.user.username} bola zamietnutá.')

    return redirect('courses:manage_lecturer_requests')