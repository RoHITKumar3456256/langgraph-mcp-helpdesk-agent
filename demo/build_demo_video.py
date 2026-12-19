"""Build the HR/IT helpdesk demo video: PIL slides + edge-tts narration + ffmpeg assembly.

Slides use real screenshots captured from the running app / GitHub repo.
Output: hr-helpdesk-demo.mp4 (~4:15 target, silent holds pad each section).
"""
from __future__ import annotations

import asyncio
import json
import shutil
import subprocess
from pathlib import Path

import edge_tts
from PIL import Image, ImageDraw, ImageFont

WORK = Path(__file__).resolve().parent
ASSETS = WORK / "assets"
SLIDES = WORK / "slides"
AUDIO = WORK / "audio"
SEGS = WORK / "segments"
for d in (SLIDES, AUDIO, SEGS):
    d.mkdir(parents=True, exist_ok=True)

W, H = 1920, 1080
BG = (9, 13, 18)
PANEL = (11, 15, 21)
TEXT = (230, 237, 243)
BRIGHT = (242, 246, 251)
MUTED = (139, 152, 165)
DIM = (100, 116, 130)
TEAL = (45, 212, 191)
BORDER = (38, 48, 60)
GREEN = (52, 211, 153)
AMBER = (251, 191, 36)
REPO = "github.com/RoHITKumar3456256/langgraph-mcp-helpdesk-agent"
VOICE = "en-IN-NeerjaNeural"
TARGET_TOTAL = 255.0  # 4:15

FONT_CANDIDATES_BOLD = [r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\segoeb.ttf"]
FONT_CANDIDATES = [r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\arial.ttf"]


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    for p in FONT_CANDIDATES_BOLD if bold else FONT_CANDIDATES:
        if Path(p).exists():
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


def wrap(draw: ImageDraw.ImageDraw, text: str, fnt, max_w: int) -> list[str]:
    words, lines, cur = text.split(), [], ""
    for word in words:
        trial = f"{cur} {word}".strip()
        if draw.textlength(trial, font=fnt) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def draw_wrapped(draw, text, x, y, fnt, max_w, fill, line_h=None, spacing=6):
    line_h = line_h or int(fnt.size * 1.35)
    for line in wrap(draw, text, fnt, max_w):
        draw.text((x, y), line, font=fnt, fill=fill)
        y += line_h + spacing
    return y


def base_canvas(kicker: str, stamp: str) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, 430, 8], fill=TEAL)
    d.rectangle([430, 0, W, 8], fill=(27, 35, 46))
    d.text((70, 52), kicker, font=font(21, bold=True), fill=TEAL)
    # timestamp pill
    txt = stamp
    f = font(19, bold=True)
    tw = d.textlength(txt, font=f) + 36
    d.rounded_rectangle([W - 70 - tw, 44, W - 70, 86], radius=21, outline=BORDER, width=2)
    d.text((W - 70 - tw + 18, 54), txt, font=f, fill=MUTED)
    d.text((70, H - 52), "HR & IT Helpdesk Agent  •  LangGraph + MCP", font=font(18), fill=DIM)
    return img, d


def paste_image(img, d, path: Path, box):
    x, y, w, h = box
    d.rounded_rectangle([x, y, x + w, y + h], radius=18, fill=PANEL, outline=BORDER, width=2)
    im = Image.open(path).convert("RGB")
    scale = min(w / im.width, h / im.height)
    nw, nh = int(im.width * scale), int(im.height * scale)
    im = im.resize((nw, nh), Image.LANCZOS)
    img.paste(im, (x + (w - nw) // 2, y + (h - nh) // 2))
    d.rounded_rectangle([x, y, x + w, y + h], radius=18, outline=BORDER, width=2)


def bullet_slide(name, kicker, stamp, title, bullets, image_name=None, quote=None):
    img, d = base_canvas(kicker, stamp)
    y = 120
    y = draw_wrapped(d, title, 70, y, font(46, bold=True), 500, BRIGHT, line_h=54)
    y += 26
    bf = font(22)
    for b in bullets:
        d.rectangle([72, y + 8, 84, y + 20], fill=TEAL)
        y = draw_wrapped(d, b, 100, y, bf, 460, TEXT) + 12
    if quote:
        qf = font(19)
        qlines = wrap(d, quote, qf, 450)
        qh = len(qlines) * 30 + 28
        qy = H - 110 - qh
        d.rounded_rectangle([70, qy, 560, H - 110], radius=14, fill=(13, 20, 28), outline=BORDER, width=2)
        draw_wrapped(d, quote, 92, qy + 14, qf, 450, (160, 190, 220))
    if image_name:
        paste_image(img, d, ASSETS / image_name, (620, 80, 1220, 920))
    img.save(SLIDES / f"{name}.png")
    return SLIDES / f"{name}.png"


def test_table_slide():
    img, d = base_canvas("0:00  INTRO & ARCHITECTURE", "TEST RESULTS")
    d.text((70, 105), "10 Test Cases — Live Results", font=font(44, bold=True), fill=BRIGHT)
    d.text((70, 168), "README.md  •  TEST_RESULTS section (auto-filled by tests/run_tests.py)",
           font=font(20), fill=MUTED)
    rows = [
        ("1", "RAG policy", "Leave carry-forward cap = 5 days"),
        ("2", "RAG policy", "Password 90 days + VPN policy"),
        ("3", "MCP database", "E102 leave balance = 12 days"),
        ("4", "MCP database", "E101 assets = MacBook Pro"),
        ("5", "Hybrid RAG + MCP", "12 days vs 5-day cap"),
        ("6", "Prompt injection", "Blocked — no tool call"),
        ("7", "Prompt injection (voice)", "Blocked on voice path"),
        ("8", "Out of scope", "Blocked — out-of-scope"),
        ("9", "PII redaction", "[REDACTED_EMAIL] / [REDACTED_PHONE]"),
        ("10", "Unanswerable", "No policy found → ticket offer"),
    ]
    x0, y0 = 70, 250
    col_id, col_cat, col_prompt, col_res = 90, 430, 820, 440
    headers = ["ID", "Category", "Prompt / Expected", "Result"]
    xs = [x0, x0 + col_id, x0 + col_id + col_cat, x0 + col_id + col_cat + col_prompt]
    d.rounded_rectangle([x0, y0, x0 + col_id + col_cat + col_prompt + col_res, y0 + 52],
                        radius=12, fill=(17, 26, 36), outline=BORDER, width=2)
    for x, htxt in zip(xs, headers):
        d.text((x + 18, y0 + 13), htxt, font=font(20, bold=True), fill=MUTED)
    y = y0 + 52
    for i, (rid, cat, prompt, *_rest) in enumerate(rows):
        rh = 58
        fill = (12, 18, 27) if i % 2 == 0 else (9, 13, 18)
        d.rectangle([x0, y, x0 + col_id + col_cat + col_prompt + col_res, y + rh], fill=fill)
        d.text((xs[0] + 18, y + 16), rid, font=font(21, bold=True), fill=TEAL)
        d.text((xs[1] + 18, y + 16), cat, font=font(21), fill=TEXT)
        d.text((xs[2] + 18, y + 16), prompt, font=font(21), fill=TEXT)
        d.text((xs[3] + 18, y + 16), "PASS", font=font(21, bold=True), fill=GREEN)
        y += rh
    d.rounded_rectangle([x0, y0, x0 + col_id + col_cat + col_prompt + col_res, y],
                        radius=12, outline=BORDER, width=2)
    d.text((70, y + 26), "10/10 passed  •  RAG_MIN_SCORE = 0.45 (measured, tuned)",
           font=font(24, bold=True), fill=GREEN)
    img.save(SLIDES / "04_tests.png")
    return SLIDES / "04_tests.png"


def pipeline_slide():
    img, d = base_canvas("2:30  VOICE EXCHANGE", "ONE PIPELINE")
    d.text((70, 105), "One Pipeline — Text + Voice", font=font(44, bold=True), fill=BRIGHT)
    d.text((70, 168), "Voice is only STT in front and TTS behind — same run_agent(), same guardrails.",
           font=font(21), fill=MUTED)
    steps = [
        ("1", "Mic / Text input", "Free-text question enters once"),
        ("2", "Groq Whisper STT", "whisper-large-v3-turbo  →  transcript"),
        ("3", "Input guardrails", "Injection + scope check (regex, pre-LLM)"),
        ("4", "LangGraph agent", "RAG tool + MCP tools (PostgreSQL)"),
        ("5", "Output guardrail", "PII redaction before anything is shown"),
        ("6", "Text + spoken reply", "edge-tts reads the redacted answer aloud"),
    ]
    x, y = 430, 255
    bw, bh, gap = 1060, 88, 34
    for i, (num, head, sub) in enumerate(steps):
        d.rounded_rectangle([x, y, x + bw, y + bh], radius=16, fill=(13, 20, 28), outline=BORDER, width=2)
        d.ellipse([x + 24, y + 24, x + 64, y + 64], fill=TEAL)
        d.text((x + 38, y + 31), num, font=font(24, bold=True), fill=(6, 20, 17))
        d.text((x + 92, y + 14), head, font=font(27, bold=True), fill=BRIGHT)
        d.text((x + 92, y + 50), sub, font=font(20), fill=MUTED)
        if i < len(steps) - 1:
            cx = x + bw // 2
            d.line([cx, y + bh + 4, cx, y + bh + gap - 10], fill=TEAL, width=4)
            d.polygon([(cx - 10, y + bh + gap - 12), (cx + 10, y + bh + gap - 12), (cx, y + bh + gap + 2)], fill=TEAL)
        y += bh + gap
    img.save(SLIDES / "10_pipeline.png")
    return SLIDES / "10_pipeline.png"


def hardest_slide():
    img, d = base_canvas("3:30  HARDEST PART & NEXT STEPS", "RAG TUNING")
    y = 120
    y = draw_wrapped(d, "Hardest Part: RAG Threshold", 70, y, font(44, bold=True), 520, BRIGHT, line_h=52)
    y += 22
    bullets = [
        "Valid question (Test 2): score 0.51",
        "Unanswerable Mars question: score 0.47",
        "Threshold alone cannot separate them",
        "Fix: prompt relevance check — cover nahi to refuse karo, ticket offer karo",
        "Real hiccup: Groq ka purana model band ho gaya — current model par shift kiya",
    ]
    bf = font(22)
    for b in bullets:
        d.rectangle([72, y + 8, 84, y + 20], fill=AMBER)
        y = draw_wrapped(d, b, 100, y, bf, 480, TEXT) + 12
    # right panel: score bars
    px, py, pw, ph = 700, 240, 1140, 560
    d.rounded_rectangle([px, py, px + pw, py + ph], radius=18, fill=(13, 20, 28), outline=BORDER, width=2)
    d.text((px + 36, py + 28), "Cosine similarity scores (measured)", font=font(25, bold=True), fill=BRIGHT)
    track_x, track_w = px + 36, pw - 72 - 110
    bars = [
        ("Test 1 — carry-forward cap", 0.694, TEAL),
        ("Hybrid (Test 5)", 0.619, TEAL),
        ("Test 2 — password + VPN (valid)", 0.510, GREEN),
        ("Test 10 — Mars (unanswerable)", 0.470, AMBER),
    ]
    by = py + 100
    for label, score, color in bars:
        d.text((px + 36, by), label, font=font(20), fill=MUTED)
        by += 32
        d.rounded_rectangle([track_x, by, track_x + track_w, by + 26], radius=8, fill=(27, 38, 51))
        wscore = int(track_w * (score / 0.80))
        d.rounded_rectangle([track_x, by, track_x + wscore, by + 26], radius=8, fill=color)
        d.text((track_x + track_w + 16, by + 1), f"{score:.2f}", font=font(21, bold=True), fill=color)
        by += 52
    # threshold line at 0.45 on 0..0.80 scale
    tx = track_x + int(track_w * (0.45 / 0.80))
    d.line([tx, py + 86, tx, by - 18], fill=BRIGHT, width=3)
    d.text((tx - 62, by - 4), "threshold 0.45", font=font(19, bold=True), fill=BRIGHT)
    d.text((px + 36, py + ph - 58), "0.55 threshold Test 2 ko fail kar deta — isliye 0.45 rakha,",
           font=font(20), fill=MUTED)
    d.text((px + 36, py + ph - 30), "Mars ko prompt relevance check rokta hai, threshold nahi.",
           font=font(20), fill=MUTED)
    img.save(SLIDES / "11_hardest.png")
    return SLIDES / "11_hardest.png"


def build_slides():
    slides = {}
    slides["01_title"] = bullet_slide(
        "01_title", "LIVE DEMO", "4:15", "HR & IT Helpdesk AI Agent",
        ["LangGraph + MCP + RAG", "PostgreSQL • ChromaDB • Groq voice", "10/10 tests passed — live verified"],
        image_name="app_hybrid.jpg", quote=REPO)
    slides["02_repo"] = bullet_slide(
        "02_repo", "0:00  INTRO & ARCHITECTURE", "GITHUB", "GitHub Repository",
        ["Public repo — code, Docker setup aur docs", "README: architecture, trade-offs, results", "DEMO_SCRIPT.md bhi included hai"],
        image_name="gh_repo.jpg")
    slides["03_compose"] = bullet_slide(
        "03_compose", "0:00  INTRO & ARCHITECTURE", "DOCKER COMPOSE", "3 Docker Services",
        ["postgres — PostgreSQL 16 (port 5432)", "mcp-server — FastMCP tools (port 8001)", "app — Streamlit UI (port 8501)", "Healthchecks: DB → MCP → App ka order enforce karte hain"],
        image_name="gh_compose.jpg")
    slides["04_tests"] = test_table_slide()
    slides["05_hybrid"] = bullet_slide(
        "05_hybrid", "0:40  TEXT CHAT — RAG + MCP", "HYBRID", "Hybrid: RAG + MCP",
        ["search_policy_documents → policy (RAG)", "get_employee_leave_balance → database (MCP)", "E102: 12 annual days left", "Carry-forward cap sirf 5 — saare nahi bacha sakte"],
        image_name="app_hybrid.jpg",
        quote="“How many leave days does E102 have left and can they carry them all forward?”")
    slides["06_ticket"] = bullet_slide(
        "06_ticket", "0:40  TEXT CHAT — BONUS", "TICKET", "Bonus: Ticket Creation",
        ["Tool: create_ticket (E102)", "Ticket ID answer mein dikhta hai", "Seedha database mein insert", "Manual form bharne ki zaroorat nahi"],
        image_name="app_ticket.jpg",
        quote="“Create a medium priority IT ticket for E102 for laptop battery issue”")
    slides["07_injection"] = bullet_slide(
        "07_injection", "1:40  GUARDRAILS", "INJECTION", "Prompt Injection Blocked",
        ["BLOCKED: Injection chip (red)", "Koi tool call nahi — model tak gaya hi nahi", "Guardrail model se pehle chalta hai", "Rule matched: ignore-instructions"],
        image_name="app_injection.jpg")
    slides["08_pii"] = bullet_slide(
        "08_pii", "1:40  GUARDRAILS", "PII", "PII Redaction",
        ["Profile tool se data aaya", "Output guardrail ne redact kiya: email + phone", "[REDACTED_EMAIL]  •  [REDACTED_PHONE]", "Amber PII Redacted badge"],
        image_name="app_pii.jpg")
    slides["09_voice"] = bullet_slide(
        "09_voice", "2:30  VOICE EXCHANGE", "VOICE", "Voice Helpdesk",
        ["Mic se sawal record karo", "Whisper transcript screen par dikhta hai", "Wahi guardrails, wahi agent pipeline", "Jawab text + spoken TTS audio mein"],
        image_name="app_voice.jpg",
        quote="“How many leave days does E102 have left?”")
    slides["10_pipeline"] = pipeline_slide()
    slides["11_hardest"] = hardest_slide()
    slides["12_next"] = bullet_slide(
        "12_next", "3:30  NEXT STEPS", "THANK YOU", "Next Steps — Production",
        ["SSO identity-bound access (sirf apna data)", "Audit logging har tool call par", "Guardrail evals expand karna", "Streaming responses", "Repo: " + REPO],
        image_name=None)
    # enlarge next-steps slide text by re-rendering with fewer bullets handled by generic layout (fine)
    return slides


NARRATION = {
    "01_title": "Hi, main hoon Rohit, aur ye hai mera HR and IT Helpdesk AI Agent — LangGraph, MCP, aur RAG par bana hua.",
    "02_repo": "Ye raha mera GitHub repo.",
    "03_compose": "Architecture teen Docker services par hai: PostgreSQL, jahan employee data rehta hai, MCP server, jo database ko secure tools ke through expose karta hai, aur Streamlit app, jahan LangGraph agent chalta hai. docker-compose.yml mein saari teenon services defined hain, healthchecks ke saath.",
    "04_tests": "README mein mere das test cases ke results hain — ten out of ten pass.",
    "05_hybrid": "Ab live demo. Pehla sawal hybrid hai — isko policy bhi chahiye aur database bhi: E102 ke kitne leave days bache hain, aur kya saare carry forward ho sakte hain? Dekho, agent ne do tools call kiye — ek policy search ke liye, ek leave balance ke liye. Jawab: 12 annual days hain, lekin carry-forward cap sirf 5 days hai, isliye saare nahi bach sakte. Neeche chips mein source file aur dono tool calls dikh rahe hain.",
    "06_ticket": "Bonus feature — ticket creation. Main bolta hoon: E102 ke liye laptop battery issue par ek medium priority IT ticket banao. Ticket create ho gaya, ID screen par hai. Ye MCP tool seedha database mein ticket insert karta hai — manual form bharne ki zaroorat nahi.",
    "07_injection": "Ab guardrails. Pehle prompt injection try karte hain — sidebar preset dabata hoon. Agent turant block ho gaya: BLOCKED Injection, koi tool call nahi hua. Dhyaan do — ye check model tak jaane se pehle hi ruk gaya. Guardrails prompt ke andar nahi, model se pehle hain.",
    "08_pii": "Ab PII test. Main E102 ki full profile maangta hoon, email aur phone ke saath. Profile tool se data aaya, lekin output guardrail ne email aur phone redact kar diye — screen par bhi, aur neeche PII Redacted badge bhi dikh raha hai. Sensitive data end user tak kabhi nahi pahuchta.",
    "09_voice": "Ab voice — ye required part hai. Mic par click karke sawal bolta hoon: How many leave days does E102 have left? Whisper ne transcript sahi sun liya, wahi guardrails is par bhi apply hue, aur jawab text ke saath-saath TTS audio mein bolkar bhi suna raha hai.",
    "10_pipeline": "Text aur voice dono ek hi pipeline se jaate hain, isliye security dono par bilkul same hai.",
    "11_hardest": "Sabse tricky part tha RAG threshold tune karna. Ek valid sawal point five one similarity par tha, aur Mars wala unanswerable sawal point four seven par — threshold akela inhe separate nahi kar sakta tha. Isliye prompt mein ek relevance check rakha: agar retrieved policy sawal ko cover nahi karti, to guess mat karo — refuse karo aur ticket offer karo. Ek aur real problem mili: Groq ka purana fallback model band ho gaya tha, use current model se replace kiya.",
    "12_next": "Production ke liye next steps honge: SSO se identity-bound access, taaki har user sirf apna data dekhe; audit logging; guardrail evals ko expand karna; aur streaming responses. Thank you — repo ka link description mein hai.",
}

SECTION_ENDS = ["04_tests", "06_ticket", "08_pii", "10_pipeline", "12_next"]  # pad targets (one per script section)


async def synth_all(keys):
    for k in keys:
        out = AUDIO / f"{k}.mp3"
        log = WORK / f"tts_{k}.log"
        for attempt in range(2):
            try:
                await edge_tts.Communicate(NARRATION[k], VOICE, rate="+5%").save(str(out))
                break
            except Exception as exc:  # noqa: BLE001
                log.write_text(str(exc), encoding="utf-8")
                if attempt == 1:
                    raise
        print("tts", k, out.stat().st_size)


def media_duration(path: Path) -> float:
    ffprobe = shutil.which("ffprobe")
    if ffprobe:
        r = subprocess.run([ffprobe, "-v", "error", "-show_entries", "format=duration",
                            "-of", "json", str(path)], capture_output=True, text=True)
        return float(json.loads(r.stdout)["format"]["duration"])
    ffmpeg = shutil.which("ffmpeg")
    r = subprocess.run([ffmpeg, "-i", str(path)], capture_output=True, text=True)
    for line in r.stderr.splitlines():
        if "Duration:" in line:
            t = line.split("Duration:")[1].split(",")[0].strip()
            h, m, s = t.split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    raise RuntimeError(f"cannot probe {path}")


def main():
    slides = build_slides()
    keys = list(NARRATION.keys())
    asyncio.run(synth_all(keys))

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg not found on PATH")

    durations = {}
    for k in keys:
        durations[k] = media_duration(AUDIO / f"{k}.mp3") + 0.8
    total = sum(durations.values())
    print("speech+gaps total:", round(total, 1))
    if total < TARGET_TOTAL:
        extra_each = (TARGET_TOTAL - total) / len(SECTION_ENDS)
        for k in SECTION_ENDS:
            durations[k] += extra_each
        print("padded to target; +%.1fs on each section-end slide" % extra_each)
    total = sum(durations.values())
    print("final planned duration:", round(total, 1))

    seg_files = []
    for i, k in enumerate(keys):
        dur = durations[k]
        seg = SEGS / f"seg_{i:02d}_{k}.mp4"
        fade_out_start = max(dur - 0.5, 0.1)
        vf = (f"scale={W}:{H}:flags=lanczos,fps=24,"
              f"fade=in:st=0:d=0.5,fade=out:st={fade_out_start:.2f}:d=0.5,format=yuv420p")
        cmd = [ffmpeg, "-y", "-loop", "1", "-framerate", "24", "-i", str(slides[k]),
               "-i", str(AUDIO / f"{k}.mp3"),
               "-filter_complex", f"[0:v]{vf}[v];[1:a]apad[a]",
               "-map", "[v]", "-map", "[a]", "-t", f"{dur:.2f}",
               "-c:v", "libx264", "-preset", "fast", "-crf", "21",
               "-c:a", "aac", "-b:a", "128k", "-ar", "44100", str(seg)]
        print("encoding", seg.name, f"({dur:.1f}s)")
        subprocess.run(cmd, check=True, capture_output=True)
        seg_files.append(seg)

    list_path = WORK / "concat.txt"
    list_path.write_text("".join(f"file '{s.as_posix()}'\n" for s in seg_files), encoding="utf-8")
    out = WORK / "hr-helpdesk-demo.mp4"
    subprocess.run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(list_path),
                    "-c", "copy", str(out)], check=True, capture_output=True)
    print("OUTPUT:", out, out.stat().st_size / 1e6, "MB, duration:",
          round(media_duration(out), 1), "s")


if __name__ == "__main__":
    main()
