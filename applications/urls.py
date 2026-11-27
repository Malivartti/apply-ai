from django.urls import path

from . import profile_views, views


urlpatterns = [
    path("draft/", views.draft, name="draft"),
    path("draft/<int:application_id>/cancel/", views.cancel_draft, name="cancel_draft"),
    path("review/", views.review, name="review"),
    path("profiles/", profile_views.profile_catalog, name="profile_catalog"),
    path("profile-matcher/", profile_views.match_profiles, name="profile_matcher"),
    path("submit/", profile_views.submit, name="submit"),
]
