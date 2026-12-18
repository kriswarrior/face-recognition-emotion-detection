"""Check DOM targets and local assets without requiring a browser or network."""
from html.parser import HTMLParser
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parent.parent
STATIC=ROOT/"face_detector/static"


class Document(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids=[]
        self.assets=[]
        self.stack=[]

    def handle_starttag(self,tag,attrs):
        attrs=dict(attrs)
        if tag not in {"area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"}:
            self.stack.append(tag)
        if "id" in attrs:self.ids.append(attrs["id"])
        for name in ("src","href"):
            value=attrs.get(name,"")
            if name=="src" or tag=="link":
                assert not value.startswith(("https://","http://","//")),"Unexpected external resource"
            if value.startswith("/static/"):self.assets.append(value.removeprefix("/static/"))
        assert "onclick" not in attrs,"Inline event handlers violate the CSP"

    def handle_endtag(self,tag):
        assert self.stack and self.stack[-1]==tag,f"Unbalanced HTML: {tag}, stack={self.stack}"
        self.stack.pop()


def check():
    for html,js in [("index.html","app.js"),("api.html","api.js")]:
        document=Document();document.feed((STATIC/html).read_text())
        assert len(document.ids)==len(set(document.ids)),f"Duplicate DOM IDs: {html}"
        source=(STATIC/js).read_text()
        references=set(re.findall(r'\$\("([^"\n]+)"\)',source))
        references.update(re.findall(r'getElementById\("([^"\n]+)"\)',source))
        assert not references-set(document.ids),f"Missing DOM targets: {references-set(document.ids)}"
        if html=="index.html":
            assert document.ids.index("source-kind") < document.ids.index("stage") < document.ids.index("stat-faces"),"Source controls must precede preview and metrics must follow it"
        for asset in document.assets:assert (STATIC/asset).is_file(),f"Missing asset: {asset}"
        assert not document.stack,f"Unclosed HTML tags: {document.stack}"
    print("HTML, DOM targets and local assets: OK")


if __name__=="__main__":check()
