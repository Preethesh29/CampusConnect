from django.urls import path

from .views import (
    AdminUserDetailView,
    AdminUserListCreateView,
    ApplicationListCreateView,
    ApplicationStatusUpdateView,
    DepartmentDetailView,
    DepartmentListCreateView,
    ForgotPasswordView,
    HealthCheckView,
    InterviewDetailView,
    InterviewListCreateView,
    JobPostingApproveView,
    JobPostingDetailView,
    JobPostingListCreateView,
    LoginView,
    MeView,
    PlacementAnalyticsView,
    RecruiterListView,
    RecruiterProfileView,
    RecruiterVerifyView,
    RegisterView,
    ResetPasswordView,
    SkillListCreateView,
    StudentProfileView,
)

urlpatterns = [
    # Auth & Health
    path("health/", HealthCheckView.as_view(), name="health-check"),
    path("auth/register/", RegisterView.as_view(), name="auth-register"),
    path("auth/login/", LoginView.as_view(), name="auth-login"),
    path("auth/me/", MeView.as_view(), name="auth-me"),
    path("auth/forgot-password/", ForgotPasswordView.as_view(), name="auth-forgot-password"),
    path("auth/reset-password/", ResetPasswordView.as_view(), name="auth-reset-password"),
    # Reference data
    path("departments/", DepartmentListCreateView.as_view(), name="department-list"),
    path("departments/<int:pk>/", DepartmentDetailView.as_view(), name="department-detail"),
    path("skills/", SkillListCreateView.as_view(), name="skill-list"),
    # Profiles
    path("student/profile/", StudentProfileView.as_view(), name="student-profile"),
    path("recruiter/profile/", RecruiterProfileView.as_view(), name="recruiter-profile"),
    path("recruiters/", RecruiterListView.as_view(), name="recruiter-list"),
    path("recruiters/<int:pk>/verify/", RecruiterVerifyView.as_view(), name="recruiter-verify"),
    # Jobs
    path("jobs/", JobPostingListCreateView.as_view(), name="job-list"),
    path("jobs/<int:pk>/", JobPostingDetailView.as_view(), name="job-detail"),
    path("jobs/<int:pk>/approve/", JobPostingApproveView.as_view(), name="job-approve"),
    # Applications & Interviews
    path("applications/", ApplicationListCreateView.as_view(), name="application-list"),
    path("applications/<int:pk>/status/", ApplicationStatusUpdateView.as_view(), name="application-status"),
    path("interviews/", InterviewListCreateView.as_view(), name="interview-list"),
    path("interviews/<int:pk>/", InterviewDetailView.as_view(), name="interview-detail"),
    # Analytics & Admin
    path("analytics/", PlacementAnalyticsView.as_view(), name="placement-analytics"),
    path("admin/users/", AdminUserListCreateView.as_view(), name="admin-users"),
    path("admin/users/<int:pk>/", AdminUserDetailView.as_view(), name="admin-user-detail"),
]
