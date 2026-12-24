from wtforms import SelectChoice, SelectField, StringField
from wtforms.validators import InputRequired

from CTFd.forms import BaseForm
from CTFd.forms.fields import SubmitField


class SubmissionSearchForm(BaseForm):
    field = SelectField(
        "Search Field",
        choices=[
            SelectChoice("provided", "Provided"),
            SelectChoice("id", "ID"),
            SelectChoice("account_id", "Account ID"),
            SelectChoice("challenge_id", "Challenge ID"),
            SelectChoice("challenge_name", "Challenge Name"),
        ],
        default="provided",
        validators=[InputRequired()],
    )
    q = StringField("Parameter", validators=[InputRequired()])
    submit = SubmitField("Search")
