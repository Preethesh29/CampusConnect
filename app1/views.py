from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import connection
from django.db.models import Avg, Count, Max, Q
from django.db.models.functions import TruncMonth
from django.shortcuts import get_object_or_404
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode
from rest_framework import generics, status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    Application,
    Department,
    Interview,
    JobPosting,
    RecruiterProfile,
    Skill,
    StudentProfile,
    UserProfile,
)
from .permissions import (
    IsAdminRole,
    IsPlacementOfficer,
    IsRecruiter,
    IsStudent,
    IsVerifiedRecruiter,
)
from .serializers import (
    ApplicationSerializer,
    DepartmentSerializer,
    InterviewSerializer,
    JobPostingSerializer,
    RecruiterProfileSerializer,
    RegisterSerializer,
    SkillSerializer,
    StudentProfileSerializer,
    UserSerializer,
    check_student_eligibility,
)


class HealthCheckView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        connection.ensure_connection()
        return Response({"status": "ok"})


class RegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        token, _ = Token.objects.get_or_create(user=user)
        return Response(
            {"token": token.key, "user": UserSerializer(user).data},
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        identifier = request.data.get("username") or request.data.get("email") or ""
        password = request.data.get("password")
        user = authenticate(username=identifier, password=password)
        if not user and "@" in identifier:
            from django.contrib.auth import get_user_model
            User = get_user_model()
            matched = User.objects.filter(email__iexact=identifier).first()
            if matched:
                user = authenticate(username=matched.username, password=password)
        if not user:
            return Response(
                {"detail": "Invalid credentials."},
                status=status.HTTP_401_UNAUTHORIZED,
            )
        token, _ = Token.objects.get_or_create(user=user)
        return Response({"token": token.key, "user": UserSerializer(user).data})


class MeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response(UserSerializer(request.user).data)


class ForgotPasswordView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        identifier = (request.data.get("email") or request.data.get("username") or "").strip()
        if not identifier:
            return Response(
                {"detail": "Email or username is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        User = get_user_model()
        user = (
            User.objects.filter(email__iexact=identifier).first()
            or User.objects.filter(username=identifier).first()
        )
        if user and getattr(getattr(user, "profile", None), "role", None) == UserProfile.Role.STUDENT:
            uid = urlsafe_base64_encode(force_bytes(user.pk))
            token = default_token_generator.make_token(user)
            reset_url = request.build_absolute_uri(
                f"/reset-password/?uid={uid}&token={token}"
            )
            send_mail(
                subject="CampusConnect Password Reset",
                message=f"Reset your CampusConnect password using this link:\n\n{reset_url}",
                from_email=None,
                recipient_list=[user.email or "noreply@campusconnect.edu"],
                fail_silently=True,
            )
        return Response(
            {"detail": "If an account exists, a password reset link has been sent."}
        )


class ResetPasswordView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        uid = request.data.get("uid", "")
        token = request.data.get("token", "")
        new_password = request.data.get("new_password", "")
        if len(new_password) < 8:
            return Response(
                {"detail": "Password must be at least 8 characters."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        User = get_user_model()
        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=user_id)
        except Exception:
            return Response(
                {"detail": "Invalid reset link."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if getattr(getattr(user, "profile", None), "role", None) != UserProfile.Role.STUDENT:
            return Response(
                {"detail": "Password reset is only available for student accounts."},
                status=status.HTTP_403_FORBIDDEN,
            )
        if not default_token_generator.check_token(user, token):
            return Response(
                {"detail": "Reset link is invalid or expired."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        user.set_password(new_password)
        user.save()
        return Response({"detail": "Password reset successful. You can now sign in."})


class DepartmentListCreateView(generics.ListCreateAPIView):
    queryset = Department.objects.all().order_by("code")
    serializer_class = DepartmentSerializer

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated()]
        return [IsPlacementOfficer()]


class DepartmentDetailView(generics.RetrieveDestroyAPIView):
    queryset = Department.objects.all()
    serializer_class = DepartmentSerializer
    permission_classes = [IsPlacementOfficer]


class SkillListCreateView(generics.ListCreateAPIView):
    queryset = Skill.objects.all().order_by("name")
    serializer_class = SkillSerializer
    permission_classes = [IsAuthenticated]


class StudentProfileView(APIView):
    permission_classes = [IsStudent]

    def get(self, request):
        profile = get_object_or_404(StudentProfile, user=request.user)
        return Response(StudentProfileSerializer(profile).data)

    def post(self, request):
        if hasattr(request.user, "student_profile"):
            return Response(
                {"detail": "Student profile already exists. Use PATCH/PUT to update."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = StudentProfileSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(user=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def patch(self, request):
        profile = get_object_or_404(StudentProfile, user=request.user)
        serializer = StudentProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class RecruiterProfileView(APIView):
    permission_classes = [IsRecruiter]

    def get(self, request):
        profile = get_object_or_404(RecruiterProfile, user=request.user)
        return Response(RecruiterProfileSerializer(profile).data)

    def post(self, request):
        if hasattr(request.user, "recruiter_profile"):
            return Response(
                {"detail": "Recruiter profile already exists. Use PATCH to update."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = RecruiterProfileSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save(user=request.user)
        return Response(serializer.data, status=status.HTTP_201_CREATED)

    def patch(self, request):
        profile = get_object_or_404(RecruiterProfile, user=request.user)
        serializer = RecruiterProfileSerializer(profile, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class RecruiterListView(generics.ListAPIView):
    queryset = RecruiterProfile.objects.all().order_by("company_name")
    serializer_class = RecruiterProfileSerializer
    permission_classes = [IsPlacementOfficer]


class RecruiterVerifyView(APIView):
    permission_classes = [IsPlacementOfficer]

    def post(self, request, pk):
        recruiter = get_object_or_404(RecruiterProfile, pk=pk)
        recruiter.is_verified = bool(request.data.get("is_verified", True))
        recruiter.save()
        return Response(RecruiterProfileSerializer(recruiter).data)


class JobPostingListCreateView(generics.ListCreateAPIView):
    serializer_class = JobPostingSerializer

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated()]
        return [IsVerifiedRecruiter()]

    def get_queryset(self):
        user = self.request.user
        role = getattr(getattr(user, "profile", None), "role", None)
        qs = JobPosting.objects.select_related("recruiter").prefetch_related(
            "allowed_departments", "required_skills"
        )
        if role == "STUDENT":
            return qs.filter(status=JobPosting.Status.APPROVED).order_by("-created_at")
        if role == "RECRUITER":
            return qs.filter(recruiter__user=user).order_by("-created_at")
        return qs.order_by("-created_at")

    def perform_create(self, serializer):
        serializer.save(recruiter=self.request.user.recruiter_profile)


class JobPostingDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = JobPosting.objects.all()
    serializer_class = JobPostingSerializer

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated()]
        return [IsVerifiedRecruiter()]


class JobPostingApproveView(APIView):
    permission_classes = [IsPlacementOfficer]

    def post(self, request, pk):
        job = get_object_or_404(JobPosting, pk=pk)
        new_status = request.data.get("status", JobPosting.Status.APPROVED)
        if new_status not in JobPosting.Status.values:
            return Response(
                {"detail": "Invalid status."}, status=status.HTTP_400_BAD_REQUEST
            )
        job.status = new_status
        job.save()
        return Response(JobPostingSerializer(job, context={"request": request}).data)


class ApplicationListCreateView(generics.ListCreateAPIView):
    serializer_class = ApplicationSerializer

    def get_permissions(self):
        if self.request.method == "POST":
            return [IsStudent()]
        return [IsAuthenticated()]

    def get_queryset(self):
        user = self.request.user
        role = getattr(getattr(user, "profile", None), "role", None)
        qs = Application.objects.select_related("student", "job", "job__recruiter")
        if role == "STUDENT":
            return qs.filter(student__user=user).order_by("-applied_at")
        if role == "RECRUITER":
            return qs.filter(job__recruiter__user=user).order_by("-applied_at")
        return qs.order_by("-applied_at")

    def create(self, request, *args, **kwargs):
        student = get_object_or_404(StudentProfile, user=request.user)
        job = get_object_or_404(
            JobPosting, pk=request.data.get("job"), status=JobPosting.Status.APPROVED
        )
        if Application.objects.filter(student=student, job=job).exists():
            return Response(
                {"detail": "You have already applied for this job."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        eligible, reason = check_student_eligibility(student, job)
        if not eligible:
            return Response({"detail": reason}, status=status.HTTP_400_BAD_REQUEST)

        resume = request.FILES.get("resume")
        application = Application.objects.create(student=student, job=job, resume=resume)
        return Response(
            ApplicationSerializer(application, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )


class ApplicationStatusUpdateView(APIView):
    permission_classes = [IsVerifiedRecruiter | IsPlacementOfficer]

    def patch(self, request, pk):
        application = get_object_or_404(Application, pk=pk)
        new_status = request.data.get("status")
        if new_status not in Application.Status.values:
            return Response(
                {"detail": "Invalid application status."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        application.status = new_status
        application.save()
        return Response(ApplicationSerializer(application).data)


class InterviewListCreateView(generics.ListCreateAPIView):
    serializer_class = InterviewSerializer

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated()]
        return [(IsVerifiedRecruiter | IsPlacementOfficer)()]

    def get_queryset(self):
        user = self.request.user
        role = getattr(getattr(user, "profile", None), "role", None)
        qs = Interview.objects.select_related("application__job", "application__student")
        if role == "STUDENT":
            return qs.filter(application__student__user=user).order_by("scheduled_at")
        if role == "RECRUITER":
            return qs.filter(application__job__recruiter__user=user).order_by("scheduled_at")
        return qs.order_by("scheduled_at")


class InterviewDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Interview.objects.all()
    serializer_class = InterviewSerializer

    def get_permissions(self):
        if self.request.method == "GET":
            return [IsAuthenticated()]
        return [(IsVerifiedRecruiter | IsPlacementOfficer)()]


class PlacementAnalyticsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        selected_apps = Application.objects.filter(status=Application.Status.SELECTED)
        pkg_agg = JobPosting.objects.filter(status=JobPosting.Status.APPROVED).aggregate(
            avg_pkg=Avg("package_lpa"),
            max_pkg=Max("package_lpa"),
        )

        dept_stats = []
        for dept in Department.objects.all().order_by("code"):
            total_stu = dept.students.count()
            placed_stu = (
                selected_apps.filter(student__department=dept)
                .values("student")
                .distinct()
                .count()
            )
            rate = round((placed_stu / total_stu) * 100, 1) if total_stu else 0
            dept_stats.append(
                {
                    "code": dept.code,
                    "name": dept.name,
                    "total_students": total_stu,
                    "placed_students": placed_stu,
                    "rate": rate,
                }
            )

        recruiter_stats = []
        for rec in RecruiterProfile.objects.filter(is_verified=True).order_by("company_name"):
            rec_apps = Application.objects.filter(job__recruiter=rec)
            total_rec_apps = rec_apps.count()
            offers = rec_apps.filter(status=Application.Status.SELECTED).count()
            avg_ctc = rec.job_postings.aggregate(avg=Avg("package_lpa"))["avg"]
            conv = round((offers / total_rec_apps) * 100, 1) if total_rec_apps else 0
            recruiter_stats.append(
                {
                    "company_name": rec.company_name,
                    "offers": offers,
                    "avg_ctc": float(round(avg_ctc, 2)) if avg_ctc else 0,
                    "conversion": conv,
                }
            )

        month_counts = {
            row["m"].month: row["cnt"]
            for row in selected_apps.annotate(m=TruncMonth("updated_at"))
            .values("m")
            .annotate(cnt=Count("id"))
            if row["m"]
        }
        months = [(8, "Aug"), (9, "Sep"), (10, "Oct"), (11, "Nov"), (12, "Dec")]
        running = 0
        monthly_offers = []
        for m_num, m_label in months:
            running += month_counts.get(m_num, 0)
            monthly_offers.append({"label": m_label, "count": running})

        return Response(
            {
                "total_students": UserProfile.objects.filter(
                    role=UserProfile.Role.STUDENT
                ).count(),
                "total_recruiters": RecruiterProfile.objects.count(),
                "verified_recruiters": RecruiterProfile.objects.filter(is_verified=True).count(),
                "total_jobs": JobPosting.objects.count(),
                "approved_jobs": JobPosting.objects.filter(status=JobPosting.Status.APPROVED).count(),
                "total_applications": Application.objects.count(),
                "shortlisted_applications": Application.objects.filter(
                    status=Application.Status.SHORTLISTED
                ).count(),
                "selected_applications": selected_apps.count(),
                "scheduled_interviews": Interview.objects.count(),
                "avg_package_lpa": float(round(pkg_agg["avg_pkg"], 2)) if pkg_agg["avg_pkg"] else 0,
                "max_package_lpa": float(round(pkg_agg["max_pkg"], 2)) if pkg_agg["max_pkg"] else 0,
                "department_stats": dept_stats,
                "recruiter_stats": recruiter_stats,
                "monthly_offers": monthly_offers,
            }
        )


class AdminUserListCreateView(APIView):
    permission_classes = [IsAdminRole]

    def get(self, request):
        User = get_user_model()
        users = User.objects.select_related("profile").order_by("-date_joined")
        return Response(UserSerializer(users, many=True).data)

    def post(self, request):
        User = get_user_model()
        username = request.data.get("username") or request.data.get("email")
        email = request.data.get("email", "")
        password = request.data.get("password", "CampusPass2026!")
        role = request.data.get("role", UserProfile.Role.STUDENT)
        if not username:
            return Response({"detail": "Username or email is required."}, status=status.HTTP_400_BAD_REQUEST)
        if User.objects.filter(username=username).exists():
            return Response({"detail": "User already exists."}, status=status.HTTP_400_BAD_REQUEST)
        user = User.objects.create_user(username=username, email=email, password=password)
        UserProfile.objects.create(user=user, role=role)
        if role == UserProfile.Role.RECRUITER:
            RecruiterProfile.objects.create(
                user=user,
                company_name=request.data.get("company_name") or username,
                is_verified=True,
            )
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class AdminUserDetailView(APIView):
    permission_classes = [IsAdminRole]

    def patch(self, request, pk):
        User = get_user_model()
        user = get_object_or_404(User, pk=pk)
        if "is_active" in request.data:
            user.is_active = bool(request.data["is_active"])
            user.save(update_fields=["is_active"])
        return Response(UserSerializer(user).data)
