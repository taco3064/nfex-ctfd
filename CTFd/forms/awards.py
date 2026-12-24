from wtforms import IntegerField, RadioField, SelectChoice, StringField, TextAreaField

from CTFd.forms import BaseForm
from CTFd.forms.fields import SubmitField


class AwardCreationForm(BaseForm):
    name = StringField("Name")
    value = IntegerField("Value")
    category = StringField("Category")
    description = TextAreaField("Description")
    submit = SubmitField("Create")
    icon = RadioField(
        "Icon",
        choices=[
            SelectChoice("", "None"),
            SelectChoice("shield", "Shield"),
            SelectChoice("bug", "Bug"),
            SelectChoice("crown", "Crown"),
            SelectChoice("crosshairs", "Crosshairs"),
            SelectChoice("ban", "Ban"),
            SelectChoice("lightning", "Lightning"),
            SelectChoice("skull", "Skull"),
            SelectChoice("brain", "Brain"),
            SelectChoice("code", "Code"),
            SelectChoice("cowboy", "Cowboy"),
            SelectChoice("angry", "Angry"),
        ],
    )
