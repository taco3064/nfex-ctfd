"""
Read the form controls out of rendered HTML, so that tests can compare elements
and attributes without depending on the order in which attributes are written.
"""

from html.parser import HTMLParser


class _Parser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.controls = []
        self.forms = []
        self.labels = {}
        self._form = None
        self._open = {}
        self._text = []

    def handle_starttag(self, tag, attrs):
        # A valueless attribute such as "required" keeps the value None
        attrs = dict(attrs)
        if tag == "form":
            self._form = []
            self.forms.append(self._form)
        elif tag in ("input", "select", "textarea"):
            # "before" is the page text since the previous control
            control = {"tag": tag, "attrs": attrs, "before": " ".join(self._text)}
            self._text = []
            if tag == "select":
                control["options"] = []
            if tag == "textarea":
                control["text"] = ""
            if tag != "input":
                self._open[tag] = control
            self.controls.append(control)
            if self._form is not None:
                self._form.append(control)
        elif tag == "option":
            option = {"attrs": attrs, "label": ""}
            self._open["option"] = option
            self._open["select"]["options"].append(option)
        elif tag == "label" and "for" in attrs:
            self._open["label"] = attrs["for"]
            self.labels[attrs["for"]] = ""

    def handle_endtag(self, tag):
        if tag == "form":
            self._form = None
        else:
            self._open.pop(tag, None)

    def handle_data(self, data):
        self._text.append(data.strip())
        if "option" in self._open:
            self._open["option"]["label"] += data
        if "textarea" in self._open:
            self._open["textarea"]["text"] += data
        if "label" in self._open:
            self.labels[self._open["label"]] += data


def _finish(control):
    if control["tag"] == "select":
        control["options"] = [
            (
                o["attrs"].get("value", o["label"].strip()),
                o["label"].strip(),
                "selected" in o["attrs"],
            )
            for o in control["options"]
        ]
    elif control["tag"] == "textarea":
        # A browser drops the line break that directly follows <textarea>
        text = control["text"]
        for newline in ("\r\n", "\n"):
            if text.startswith(newline):
                control["text"] = text[len(newline) :]
                break


def _parse(html):
    parser = _Parser()
    parser.feed(str(html))
    parser.close()
    for control in parser.controls:
        _finish(control)
    return parser


def elements(html):
    """
    The controls of a rendered field, as {"tag", "attrs"} with the options of a
    select, the text of a textarea and the label of a radio button
    """
    parser = _parse(html)
    for control in parser.controls:
        del control["before"]
        if control["attrs"].get("type") == "radio":
            control["label"] = parser.labels.get(control["attrs"]["id"], "").strip()
    return parser.controls


def page_form(html, field):
    """The controls of the first form on a page that has a control named `field`"""
    for form in _parse(html).forms:
        if any(c["attrs"].get("name") == field for c in form):
            return form
    raise AssertionError(f"No form on the page has a field named {field!r}")


def named(controls):
    return {c["attrs"]["name"]: c for c in controls if c["attrs"].get("name")}


def submitted(controls):
    """The values a browser would send for a form"""
    values = {}
    for control in controls:
        attrs = control["attrs"]
        name = attrs.get("name")
        kind = attrs.get("type")
        if not name or kind in ("file", "submit", "button", "reset"):
            continue
        if control["tag"] == "select":
            options = control["options"]
            if options:
                chosen = [value for value, _, selected in options if selected]
                values[name] = chosen[0] if chosen else options[0][0]
        elif control["tag"] == "textarea":
            values[name] = control["text"]
        elif kind in ("checkbox", "radio"):
            if "checked" in attrs:
                values[name] = attrs.get("value", "on")
        else:
            values[name] = attrs.get("value") or ""
    return values
