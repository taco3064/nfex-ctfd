from wtforms import SubmitField as _SubmitField


class SubmitField(_SubmitField):
    """
    A submit button that is named "_submit" unless another name is given.

    A form control named or identified as "submit" hides the browser's
    form.submit() method from JavaScript, and WTForms names a field after its
    attribute, which is usually "submit".
    """

    def __new__(cls, *args, **kwargs):
        kwargs.setdefault("name", "_submit")
        return super().__new__(cls, *args, **kwargs)
