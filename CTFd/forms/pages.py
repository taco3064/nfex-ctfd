from wtforms import (
    BooleanField,
    HiddenField,
    MultipleFileField,
    SelectChoice,
    SelectField,
    StringField,
    TextAreaField,
)
from wtforms.validators import InputRequired

from CTFd.forms import BaseForm


class PageEditForm(BaseForm):
    title = StringField(
        "Title", description="This is the title shown on the navigation bar"
    )
    route = StringField(
        "Route",
        description="This is the URL route that your page will be at (e.g. /page). You can also enter links to link to that page.",
    )
    draft = BooleanField("Draft")
    hidden = BooleanField("Hidden")
    auth_required = BooleanField("Authentication Required")
    content = TextAreaField("Content")
    format = SelectField(
        "Format",
        choices=[SelectChoice("markdown", "Markdown"), SelectChoice("html", "HTML")],
        default="markdown",
        validators=[InputRequired()],
        description="The markup format used to render the page",
    )
    link_target = SelectField(
        "Target",
        choices=[SelectChoice("", "Current Page"), SelectChoice("_blank", "New Tab")],
        default="",
        validators=[],
        description="Context to open page in",
    )


class PageFilesUploadForm(BaseForm):
    file = MultipleFileField(
        "Upload Files",
        description="Attach multiple files using Control+Click or Cmd+Click.",
        validators=[InputRequired()],
    )
    # WTForms leaves "required" off hidden inputs, so ask for it explicitly
    type = HiddenField(
        "Page Type",
        default="page",
        validators=[InputRequired()],
        render_kw={"required": True},
    )
