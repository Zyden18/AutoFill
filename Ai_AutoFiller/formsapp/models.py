from django.db import models


class FormTemplate(models.Model):
    source_url = models.URLField(max_length=1000, unique=True)
    title = models.CharField(max_length=500)
    description = models.TextField(blank=True)
    schema = models.JSONField(default=list)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.title


class SubmissionLog(models.Model):
    form = models.ForeignKey(FormTemplate, on_delete=models.SET_NULL, null=True, blank=True)
    form_url = models.URLField(max_length=1000)
    status_code = models.PositiveSmallIntegerField(null=True, blank=True)
    outcome = models.CharField(max_length=32)
    detail = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
