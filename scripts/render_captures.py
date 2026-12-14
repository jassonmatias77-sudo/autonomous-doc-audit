"""Renderiza as capturas reais (worker log, API report, testes) como PNGs estilo terminal."""
import json
import os
import textwrap

from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "linkedin_media")
os.makedirs(OUT, exist_ok=True)

FONT_PATH = os.path.join(os.environ.get("WINDIR", "C:\\Windows"), "Fonts", "consola.ttf")
BG = (24, 24, 30)
FG = (200, 220, 200)
ACCENT = (130, 200, 255)


def render(title: str, lines: list[str], out_name: str) -> str:
    font = ImageFont.truetype(FONT_PATH, 14)
    title_font = ImageFont.truetype(FONT_PATH, 16)
    wrapped = []
    for line in lines:
        wrapped.extend(textwrap.wrap(line, 84) or [""])
    height = 44 + 20 * len(wrapped) + 16
    img = Image.new("RGB", (740, height), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 740, 34], fill=(40, 44, 52))
    d.text((12, 9), title, fill=ACCENT, font=title_font)
    y = 44
    for line in wrapped:
        d.text((12, y), line, fill=FG, font=font)
        y += 20
    path = os.path.join(OUT, out_name)
    img.save(path)
    return path


def main() -> None:
    # 1) worker log da pipeline
    log_lines = open(os.path.join(ROOT, "capture.log"), encoding="utf-8").read().splitlines()
    worker = [l for l in log_lines if "audit" in l and len(l) < 300]
    render("worker — fila SQS consumida (moto)", worker[-16:], "capture_pipeline.png")

    # 2) resposta da API
    data = json.load(open(os.path.join(ROOT, "capture_report.json"), encoding="utf-8"))
    pretty = json.dumps(data, ensure_ascii=False, indent=2)
    render("GET /api/v1/documents/{id}/report — FastAPI",
           ["$ curl http://localhost:8000/api/v1/documents/%s/report" % data["document_id"]]
           + pretty.splitlines(), "capture_api.png")

    # 3) testes
    import subprocess

    env = dict(os.environ, PYTHONPATH=os.path.join(ROOT, "src"))
    out = subprocess.run(["python", "-m", "pytest", "tests", "-q"], cwd=ROOT,
                         capture_output=True, text=True, env=env, timeout=180)
    render("make test — suíte do projeto",
           (out.stdout + out.stderr).splitlines()[-6:], "capture_tests.png")

    for name in ("capture_pipeline.png", "capture_api.png", "capture_tests.png"):
        print(os.path.join(OUT, name))


if __name__ == "__main__":
    main()
