from django import forms
from .parser import POST_END, POST_START

EXAMPLE_FILE = f"""https://www.linkedin.com/posts/example-post
{POST_START}
We are hiring a Backend Engineer with Python and Django experience.
Apply using the link in the post.
{POST_END}
"""


class IngestionUploadForm(forms.Form):
    file = forms.FileField(label="LinkedIn posts (.txt)")

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        if not uploaded.name.lower().endswith(".txt"):
            raise forms.ValidationError("Please upload a .txt file.")
        if uploaded.size > 2 * 1024 * 1024:
            raise forms.ValidationError("File must be 2 MB or smaller.")
        try:
            uploaded.read().decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise forms.ValidationError("File must be UTF-8 encoded.") from exc
        finally:
            uploaded.seek(0)
        return uploaded
