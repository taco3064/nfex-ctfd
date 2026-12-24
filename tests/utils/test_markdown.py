import pytest

from CTFd.utils import markdown
from tests.helpers import create_ctfd, destroy_ctfd, gen_page


def test_markdown():
    """
    Test that our markdown function renders properly
    """
    # Allow raw HTML / potentially unsafe HTML
    assert (
        markdown("<iframe src='https://example.com'></iframe>").strip()
        == "<iframe src='https://example.com'></iframe>"
    )


# The expected strings are compared in full, so that a cmarkgfm release which
# changes any tag, attribute, escape or line break of existing content fails here
@pytest.mark.parametrize(
    "md, html",
    [
        pytest.param(
            "# One\n\n###### Six #\n\nSetext\n===\n\nSub\n---",
            "<h1>One</h1>\n<h6>Six</h6>\n<h1>Setext</h1>\n<h2>Sub</h2>\n",
            id="headings",
        ),
        pytest.param(
            "####### seven\n\n#nospace",
            "<p>####### seven</p>\n<p>#nospace</p>\n",
            id="not-a-heading",
        ),
        pytest.param(
            "- a\n- b\n  - c\n\n3. x\n4. y",
            "<ul>\n<li>a</li>\n<li>b\n<ul>\n<li>c</li>\n</ul>\n</li>\n</ul>\n"
            '<ol start="3">\n<li>x</li>\n<li>y</li>\n</ol>\n',
            id="nested-and-ordered-list",
        ),
        pytest.param(
            "- a\n\n- b",
            "<ul>\n<li>\n<p>a</p>\n</li>\n<li>\n<p>b</p>\n</li>\n</ul>\n",
            id="loose-list",
        ),
        pytest.param(
            "- [ ] todo\n- [x] done",
            "<ul>\n<li>[ ] todo</li>\n<li>[x] done</li>\n</ul>\n",
            id="task-list-stays-text",
        ),
        pytest.param(
            '[t](https://e.com "T") [r][x] [rel](/challenges) <https://a.com>'
            "\n\n[x]: /u",
            '<p><a href="https://e.com" title="T">t</a> <a href="/u">r</a> '
            '<a href="/challenges">rel</a> '
            '<a href="https://a.com">https://a.com</a></p>\n',
            id="links",
        ),
        pytest.param(
            '![alt *x*](/files/a.png "T")',
            '<p><img src="/files/a.png" alt="alt x" title="T" /></p>\n',
            id="image",
        ),
        pytest.param(
            '```python\nif a < b & c:\n    print("x")\n```',
            '<pre><code class="language-python">if a &lt; b &amp; c:\n'
            "    print(&quot;x&quot;)\n</code></pre>\n",
            id="code-block-with-language",
        ),
        pytest.param(
            "> q\n> r\n>\n> > n",
            "<blockquote>\n<p>q\nr</p>\n<blockquote>\n<p>n</p>\n"
            "</blockquote>\n</blockquote>\n",
            id="quote",
        ),
        pytest.param(
            "See https://example.com/a?b=1&c=2. www.example.com, me@example.com "
            "(http://x.com/a_(b))",
            '<p>See <a href="https://example.com/a?b=1&amp;c=2">'
            "https://example.com/a?b=1&amp;c=2</a>. "
            '<a href="http://www.example.com">www.example.com</a>, '
            '<a href="mailto:me@example.com">me@example.com</a> '
            '(<a href="http://x.com/a_(b)">http://x.com/a_(b)</a>)</p>\n',
            id="automatic-links",
        ),
        pytest.param(
            "| L | C | R | N |\n|:--|:-:|--:|---|\n"
            "| a | b | c | `d` |\n| x \\| y | **z** |",
            '<table>\n<thead>\n<tr>\n<th align="left">L</th>\n'
            '<th align="center">C</th>\n<th align="right">R</th>\n<th>N</th>\n'
            "</tr>\n</thead>\n<tbody>\n<tr>\n"
            '<td align="left">a</td>\n<td align="center">b</td>\n'
            '<td align="right">c</td>\n<td><code>d</code></td>\n</tr>\n<tr>\n'
            '<td align="left">x | y</td>\n'
            '<td align="center"><strong>z</strong></td>\n'
            '<td align="right"></td>\n<td></td>\n</tr>\n</tbody>\n</table>\n',
            id="table",
        ),
        pytest.param(
            "~~gone~~ ~one~ ~~~no",
            "<p><del>gone</del> <del>one</del> ~~~no</p>\n",
            id="strikethrough",
        ),
        pytest.param(
            '<div class="x">\n*raw*\n</div>\n\n'
            'a <b onclick="f()">b</b> <!-- c -->\n\n<script>alert(1)</script>',
            '<div class="x">\n*raw*\n</div>\n'
            '<p>a <b onclick="f()">b</b> <!-- c --></p>\n'
            "<script>alert(1)</script>\n",
            id="raw-html-kept",
        ),
        pytest.param(
            "<div>\n\n*md*\n\n</div>",
            "<div>\n<p><em>md</em></p>\n</div>\n",
            id="markdown-inside-raw-html",
        ),
        pytest.param(
            "<title>x</title> <textarea>",
            "<title>x</title> <textarea>\n",
            id="tags-github-would-filter",
        ),
        pytest.param(
            "& < > \" ' &amp; &copy; &#35; \\* {ctf_name} {{ x }}",
            "<p>&amp; &lt; &gt; &quot; ' &amp; © # * {ctf_name} {{ x }}</p>\n",
            id="special-characters",
        ),
        pytest.param(
            "中文 **粗體** é 🚩 العربية\n\n[連結](/頁?q=旗) https://例え.jp/パス",
            "<p>中文 <strong>粗體</strong> é 🚩 العربية</p>\n"
            '<p><a href="/%E9%A0%81?q=%E6%97%97">連結</a> '
            '<a href="https://%E4%BE%8B%E3%81%88.jp/%E3%83%91%E3%82%B9">'
            "https://例え.jp/パス</a></p>\n",
            id="non-ascii",
        ),
        pytest.param("", "", id="empty"),
        pytest.param(" \n\n", "", id="blank"),
    ],
)
def test_markdown_output(md, html):
    assert markdown(md) == html


@pytest.mark.parametrize(
    "md, html",
    [
        pytest.param(
            "para **b**\n\n" * 20000,
            "<p>para <strong>b</strong></p>\n" * 20000,
            id="many-paragraphs",
        ),
        pytest.param(
            "a" * 1_000_000,
            "<p>" + "a" * 1_000_000 + "</p>\n",
            id="one-long-line",
        ),
    ],
)
def test_markdown_very_long_text(md, html):
    # Compare outside the assert so a failure does not print a huge diff
    matches = markdown(md) == html
    assert matches


def test_markdown_page_with_sanitizing():
    """
    Test that a page is displayed as expected when HTML sanitizing is on
    """
    content = """# Rules

[Home](/challenges) www.example.com ~~old~~ 中文

![Logo](/files/logo.png)

- one
- two

> quoted

```python
print("a < b")
```

| L | R |
|:--|--:|
| a | b |

<b onclick="alert(1)">raw</b>

<script>alert(1)</script>
"""
    expected = """<h1>Rules</h1>
<p><a href="/challenges" rel="noopener noreferrer nofollow">Home</a> \
<a href="http://www.example.com" rel="noopener noreferrer nofollow">www.example.com</a> \
<del>old</del> 中文</p>
<p><img src="/files/logo.png" alt="Logo"></p>
<ul>
<li>one</li>
<li>two</li>
</ul>
<blockquote>
<p>quoted</p>
</blockquote>
<pre><code class="language-python">print("a &lt; b")
</code></pre>
<table>
<thead>
<tr>
<th align="left">L</th>
<th align="right">R</th>
</tr>
</thead>
<tbody>
<tr>
<td align="left">a</td>
<td align="right">b</td>
</tr>
</tbody>
</table>
<p><b>raw</b></p>
"""
    app = create_ctfd()
    app.config["HTML_SANITIZATION"] = True
    with app.app_context():
        gen_page(app.db, title="Rules", route="rules", content=content)
        with app.test_client() as client:
            r = client.get("/rules")
            assert r.status_code == 200
            response = r.get_data(as_text=True)
            assert expected in response
            assert "alert(1)" not in response
    destroy_ctfd(app)
