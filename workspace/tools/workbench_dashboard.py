"""Compile local and owner-only views from one UI. No user data is read at build time."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "dashboard"
FILES = ("view.html", "map.js", "map.css")


def sources(root=ROOT):
    return {name: (root / "worker" / name).read_text(encoding="utf-8") for name in FILES}


def render(files, target):
    if target not in ("local", "hosted"):
        raise ValueError(target)
    lines, mode = [], None
    for line in files["view.html"].splitlines():
        if line in ("/*@local*/", "/*@hosted*/", "/*@end*/"):
            switch = line[3:-2]
            if switch == "end" and mode is None or switch == "local" and mode or switch == "hosted" and mode != "local":
                raise ValueError("Invalid dashboard section")
            mode = None if switch == "end" else switch
        elif mode is None or mode == target:
            lines.append(line)
    page = "\n".join(lines) + "\n"
    if mode or any(page.count(token) != 1 for token in ("/*MAP*/","/*MAPCSS*/","/*DATA*/","/*BUILD*/")):
        raise ValueError("Dashboard template incomplete")
    page = page.replace("/*MAP*/", files["map.js"]).replace("/*MAPCSS*/", files["map.css"])
    if target == "hosted" and any(t in page for t in ("127.0.0.1", "file:", "data.reports", "b.checkout", "data.jobs")):
        raise ValueError("Local view leaked into private dashboard")
    return page


def build_id(template):
    return hashlib.sha256(template.encode()).hexdigest()[:16]


def local(root=ROOT):
    files = sources(root)
    return render(files, "local").replace("/*BUILD*/", build_id(render(files, "hosted")))


def compose(root=ROOT):
    template = render(sources(root), "hosted")
    build = build_id(template)
    handler = (root/"worker/handler.js").read_text(encoding="utf8")
    output = f"const build={json.dumps(build)};\nconst template={json.dumps(template)};\n" + handler
    (root/"worker/index.js").write_text(output, encoding="utf8", newline="\n")
    return build


if __name__ == "__main__":
    print(compose())
