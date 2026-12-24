from wtforms import BooleanField, RadioField, SelectChoice, StringField, TextAreaField
from wtforms.validators import InputRequired

from CTFd.forms import BaseForm
from CTFd.forms.fields import SubmitField


class NotificationForm(BaseForm):
    title = StringField("Title", description="Notification title")
    content = TextAreaField(
        "Content",
        description="Notification contents. Can consist of HTML and/or Markdown.",
    )
    type = RadioField(
        "Notification Type",
        choices=[
            SelectChoice("toast", "Toast"),
            SelectChoice("alert", "Alert"),
            SelectChoice("background", "Background"),
        ],
        default="toast",
        description="What type of notification users receive",
        validators=[InputRequired()],
        # Keep the radio buttons free of the HTML "required" attribute
        render_kw={"required": False},
    )
    sound = BooleanField(
        "Play Sound",
        default=True,
        description="Play sound for users when they receive the notification",
    )
    submit = SubmitField("Submit")
