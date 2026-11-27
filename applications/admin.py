from django import forms
from django.contrib import admin

from .models import APPLICATION_FIELDS, Application
from .profile_catalog import PROFILE_IDS
from .profile_matching import catalog_names
from .prompts import PromptTexts
from .review_models import ReviewCall


class ViewOnlyAdmin(admin.ModelAdmin):
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Application)
class ApplicationAdmin(ViewOnlyAdmin):
    list_display = ("id", "title", "status", "created_at", "submitted_at")
    list_filter = ("status", "created_at")
    search_fields = ("=id", "title")
    ordering = ("-created_at",)
    fields = (
        "id", "status", *APPLICATION_FIELDS, "selected_profile_ids",
        "created_at", "updated_at", "submitted_at",
    )


@admin.register(ReviewCall)
class ReviewCallAdmin(ViewOnlyAdmin):
    list_display = (
        "id", "application", "stage", "status", "provider", "model", "started_at", "cache_read_tokens", "cost_usd",
    )
    list_display_links = ("id",)
    list_select_related = ("application",)
    list_filter = ("stage", "status", "provider", "started_at")
    search_fields = ("=id", "=application__id", "application__title", "model")
    ordering = ("-started_at",)
    fields = (
        "id", "application", "stage", "status", "provider", "model", "operation_key",
        "started_at", "finished_at", "input_tokens", "output_tokens", "cache_read_tokens", "cost_usd",
        "application_fields", "request", "response", "error",
    )


class PromptTextsForm(forms.ModelForm):
    class Meta:
        model = PromptTexts
        fields = ("review", "profile_matcher", "profiles")
        labels = {
            "review": "Промпт проверки заявки",
            "profile_matcher": "Промпт подбора направлений",
            "profiles": "Справочник направлений для ИИ",
        }

    def clean_profiles(self):
        catalog = self.cleaned_data["profiles"]
        if set(catalog_names(catalog)) != PROFILE_IDS:
            raise forms.ValidationError("Сохраните все номера направлений в заголовках справочника.")
        return catalog


@admin.register(PromptTexts)
class PromptTextsAdmin(admin.ModelAdmin):
    form = PromptTextsForm

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
