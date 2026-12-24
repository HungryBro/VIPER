"""Screenshot every VIPER page against a mocked API: no backend, no database (redesign R1).

Run with the frontend dev server on http://localhost:5173:
  .venv/bin/python scripts/design_shots.py --out outputs/redesign/<task> [--roles learner,teacher] [--sizes 1440light,375dark] [--css extra.css]
Every /api and /static request is answered by the mock below, so nothing reaches :8000 or viper_db.
"""
import argparse, json, os
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
from playwright.sync_api import sync_playwright

ap = argparse.ArgumentParser()
ap.add_argument("--out", required=True)
ap.add_argument("--roles", default="guest,learner,teacher,admin,labempty,lessonlab")
ap.add_argument("--sizes", default="1440light,375dark", help="comma list of <width><light|dark>")
ap.add_argument("--css", help="extra stylesheet injected after load (previews only)")
ap.add_argument("--base", default="http://localhost:5173")
ap.add_argument("--audit", action="store_true", help="print text below WCAG AA contrast (4.5:1, large text 3:1) on every page")
args = ap.parse_args()
BASE = args.base
OUT = args.out
CSS = open(args.css).read() if args.css else None
os.makedirs(OUT, exist_ok=True)

NOW = datetime(2026, 12, 19, 9, 0, tzinfo=timezone.utc)
iso = lambda m=0: (NOW - timedelta(minutes=m)).isoformat()

def u(i, name, role="user", teach=False):
    return {"id": i, "email": f"user{i}@example.com", "display_name": name, "avatar_url": None, "role": role,
            "status": "active", "banned_until": None, "can_teach": teach, "provider": "google",
            "last_login_at": iso(30), "created_at": iso(60000)}

LEARNER, TEACHER, ADMIN = u(21, "สมชาย ใจดี"), u(22, "อ.วิภาวรรณ", teach=True), u(23, "ผู้ดูแลระบบ", "admin")

def course(i, code, title, desc, status="published", lessons=4, enrolled=True, manage=False):
    return {"id": i, "owner_id": 22, "owner_name": "อ.วิภาวรรณ", "code": code, "title": title, "description": desc,
            "status": status, "created_at": iso(50000), "updated_at": iso(3000), "lesson_count": lessons,
            "enrolled_count": 38, "enrolled": enrolled, "can_manage": manage, "publish_blockers": [] if manage else None}

COURSES = [
    course(1, "IP101", "พื้นฐานการประมวลผลภาพ", "เรียนรู้การปรับภาพ การหาขอบ และการแบ่งส่วนภาพด้วย workflow แบบลากต่อโหนด"),
    course(2, "CV201", "การจับคู่จุดเด่นด้วย SIFT และ ORB", "หา keypoint จับคู่ภาพสองภาพ และวัดคุณภาพการจับคู่", enrolled=False),
    course(3, "DL301", "ตรวจจับวัตถุด้วย YOLO", "เตรียม dataset ฝึกโมเดล และอ่านผล Grad-CAM", lessons=6, enrolled=False),
]
def lesson(i, cid, pos, title, sub, lab=True):
    return {"id": i, "course_id": cid, "title": title, "subtitle": sub, "position": pos, "content_md": "",
            "content_html": "<h2>เป้าหมาย</h2><p>แปลงภาพเป็นขาวดำด้วยวิธี Otsu แล้วเปรียบเทียบกับการตั้งค่า threshold เอง</p>"
                            "<h2>ขั้นตอน</h2><ol><li>วางโหนด Image Input</li><li>ต่อกับโหนด Otsu</li><li>กดรันแล้วดูผล</li></ol>",
            "minutes": 30, "level": "beginner", "color": "blue",
            "activity": {"exists": True, "version": 1, "reference_status": "ready"} if lab else None}
LESSONS = [lesson(11, 1, 1, "รู้จักภาพดิจิทัล", "พิกเซล ช่องสี และ histogram", lab=False),
           lesson(12, 1, 2, "แปลงภาพเป็นขาวดำด้วย Otsu", "หา threshold อัตโนมัติ"),
           lesson(13, 1, 3, "หาขอบภาพ", "Sobel และ Canny"),
           lesson(14, 1, 4, "แบ่งส่วนภาพ", "จาก mask สู่การวัดพื้นที่")]
OWNER = {"id": 1, "display_name": "VIPER Official", "avatar_url": None}
def tpl(i, name, desc, official=True):
    return {"id": i, "owner_id": 1 if official else 22, "owner": OWNER if official else {"id": 22, "display_name": "อ.วิภาวรรณ", "avatar_url": None},
            "name": name, "description": desc, "visibility": "public", "cover_url": None, "comments_enabled": True,
            "is_official": official, "official_key": None, "created_at": iso(9000), "updated_at": iso(900)}
TEMPLATES = [tpl(31, "SIFT Feature Matching", "จับคู่จุดเด่นระหว่างสองภาพ"), tpl(32, "ORB Matching", "จับคู่แบบเร็วด้วย ORB"),
             tpl(33, "Otsu Threshold", "แปลงภาพขาวดำอัตโนมัติ"), tpl(34, "YOLO Detect", "ตรวจจับวัตถุด้วยโมเดลที่ฝึกแล้ว"),
             tpl(35, "Pipeline ของห้อง IP101", "ตัวอย่างจากผู้สอน", official=False)]

# synthetic sample images for lesson assets (R8): drawn here, never read from storage/ (real user files)
def sample_png(seed):
    import io
    import numpy as np
    from PIL import Image, ImageDraw
    h, w = 240, 320
    y, x = np.mgrid[0:h, 0:w]
    base = (np.sin(x / (18 + seed * 6)) * np.cos(y / (22 + seed * 4)) * 60 + 120 + (x + y) * 0.15).clip(0, 255).astype("uint8")
    img = Image.fromarray(base, "L").convert("RGB")
    d = ImageDraw.Draw(img)
    d.ellipse((60 + seed * 30, 50, 170 + seed * 30, 160), fill=(235, 235, 230))
    d.rectangle((190 - seed * 20, 120, 280 - seed * 20, 210), fill=(40, 40, 45))
    buf = io.BytesIO(); img.save(buf, "PNG"); return buf.getvalue()

def asset(i, name, kind="image", hidden=False):
    return {"id": i, "kind": kind, "name": name, "size": 48213, "content_type": "image/png" if kind == "image" else "application/pdf",
            "url": None, "file_url": f"/api/lesson-assets/{i}/file", "source": "upload", "hidden_from_learners": hidden, "created_at": iso(4000)}
ASSETS = [asset(51, "coins.png"), asset(52, "leaf.png"), asset(53, "cells.png"), asset(54, "ใบงาน บทที่ 2.pdf", "document")]

def summary(cid, ctitle, lid, ltitle, uid, uname, best, status, m):
    return {"course_id": cid, "course_title": ctitle, "lesson_id": lid, "lesson_title": ltitle, "user_id": uid,
            "user_name": uname, "best_score": best, "max_score": 10, "attempts": 2, "last_submitted_at": iso(m), "status": status}

def make_handler(me):
    def handle(route, request):
        path = urlparse(request.url).path
        send = lambda body, status=200, headers=None: route.fulfill(status=status, content_type="application/json",
                                                                   body=json.dumps(body), headers=headers or {})
        if path == "/api/auth/me":
            return send(me) if me else send({"detail": "not signed in"}, 401)
        if path == "/api/courses":
            return send({"items": COURSES, "next": None})
        if path == "/api/courses/managed":
            return send({"items": [{**c, "can_manage": True, "publish_blockers": []} for c in COURSES[:2]] +
                         [{**course(4, "IP102", "ประมวลผลภาพขั้นกลาง", "ร่างคอร์ส", "draft", 1, manage=True),
                           "publish_blockers": ["ต้องมีอย่างน้อย 1 บทที่มีงาน Lab ครบ"]}], "next": None})
        if path.startswith("/api/courses/") and path.endswith("/lessons"):
            return send(LESSONS)
        if path.startswith("/api/courses/") and path.endswith("/enrollments"):
            return send([])
        if path.startswith("/api/courses/"):
            cid = int(path.split("/")[3])
            c = next((c for c in COURSES if c["id"] == cid), COURSES[0])
            return send({**c, "can_manage": bool(me and (me.get("can_teach") or me["role"] == "admin"))})
        # R17: Lab ของบท 12 ฝั่งผู้เรียน (โจทย์ draft และผลตรวจที่ได้ 8/10)
        if path == "/api/lessons/12/activity":
            return send({"role": "learner", "lesson_id": 12, "version": 1, "hint_count": 2, "allowed_node_types": None,
                         "instructions_md": "", "instructions_html": "<h2>โจทย์</h2><ol><li>วางโหนด Image Input แล้วเลือกภาพ coins</li><li>ต่อกับโหนด Otsu</li><li>กดรันแล้วส่งงาน</li></ol>",
                         "starter_workflow": None, "epoch_limit": None, "max_score": 10, "score_bands": [],
                         "criteria": [{"id": "c1", "kind": "structure", "metric": None, "weight": 40, "node_type": None},
                                      {"id": "c2", "kind": "mask", "metric": "iou", "weight": 60, "node_type": "otsu"}]})
        if path == "/api/lessons/12/draft":
            wf = _OFFICIAL[4]["workflow"]
            return send({"workflow": {"version": 1, "nodes": wf["nodes"], "edges": wf["edges"]}, "hints_opened": 0, "opened_hints": [],
                         "activity_version": 1, "saved": True, "updated_at": "2026-12-19T08:00:00Z", "adjusted": False})
        if path == "/api/lessons/12/submissions/mine":
            return send({"best_submission_id": 7, "submissions": [{
                "id": 7, "activity_version": 1, "status": "done", "queue_ahead_rounds": 0, "structure_pct": 100, "total_pct": 80,
                "score": 8, "max_score": 10, "overridden": False, "failure_reason": None, "created_at": "2026-12-19T08:20:00Z",
                "criteria": [{"id": "c1", "kind": "structure", "weight": 40, "pct": 100, "raw": None, "reason": None, "warning": None},
                             {"id": "c2", "kind": "mask", "weight": 60, "pct": 66.7, "raw": 0.82, "reason": None, "warning": None}]}]})
        if path.startswith("/api/lessons/") and path.count("/") == 3:
            lid = int(path.split("/")[3])
            return send({"locked": False, "lesson": next((l for l in LESSONS if l["id"] == lid), LESSONS[1])})
        if path.startswith("/api/lesson-assets/") and path.endswith("/file"):
            return route.fulfill(status=200, content_type="image/png", body=sample_png(int(path.split("/")[3]) - 51))
        if path.endswith("/assets"):
            return send(ASSETS if "/lessons/12/" in path else [])
        if path == "/api/submissions":
            if "teaching" in request.url:
                group = lambda gid: {"group": {"id": gid, "name": f"นักศึกษาปี {67 + gid}"} if gid else None}
                return send({"rows": [{**summary(1, "พื้นฐานการประมวลผลภาพ", 12, "แปลงภาพเป็นขาวดำด้วย Otsu", 21, "สมชาย ใจดี", 8, "done", 40), **group(1)},
                                      {**summary(1, "พื้นฐานการประมวลผลภาพ", 12, "แปลงภาพเป็นขาวดำด้วย Otsu", 24, "มานี มีนา", None, "failed", 90), **group(2)},
                                      {**summary(1, "พื้นฐานการประมวลผลภาพ", 13, "หาขอบภาพ", 25, "ปิติ พอใจ", None, "queued", 5), **group(None)}]})
            return send({"rows": [summary(1, "พื้นฐานการประมวลผลภาพ", 12, "แปลงภาพเป็นขาวดำด้วย Otsu", 21, "สมชาย ใจดี", 8, "done", 40),
                                  summary(1, "พื้นฐานการประมวลผลภาพ", 13, "หาขอบภาพ", 21, "สมชาย ใจดี", None, "failed", 10)]})
        if path == "/api/templates/official":
            return send(TEMPLATES[:4])
        if path in ("/api/templates", "/api/templates/mine"):
            return send(TEMPLATES[4:])
        if path == "/api/me/summary":
            return send({"template_count": 3, "public_template_count": 1, "run_count": 42, "activity_count": 120,
                         "last_run_at": iso(60), "last_activity_at": iso(20), "last_login_at": iso(30), "member_since": iso(60000)})
        if path == "/api/me/activity":
            return send([{"id": i, "action": "workflow.run", "target_type": "template", "target_id": "33", "details": {"operation": ["otsu", "sift", "canny", "yolo_detect"][i % 4], "success": i % 5 != 0},
                          "request_path": "/x", "status_code": 200, "created_at": iso(i * 30)} for i in range(1, 7)],
                        headers={"X-Total-Count": "6"})
        if path == "/api/admin/users":
            return send([{**LEARNER, "group_id": 1}, {**TEACHER, "group_id": None}, {**ADMIN, "group_id": None}])
        if path == "/api/admin/groups":
            return send([{"id": 1, "name": "นักศึกษาปี 68", "members": 1}, {"id": 2, "name": "นักศึกษาปี 69", "members": 0}])
        if path == "/api/admin/users/bulk":
            moving = "group_id" in (request.post_data or "")
            if moving:  # a group order skips neither the admin's own account nor other admins
                return send({"updated": [LEARNER, TEACHER, ADMIN], "skipped": [],
                             "leaving": {str(LEARNER["id"]): "นักศึกษาปี 68"}})
            return send({"updated": [LEARNER, TEACHER],
                         "skipped": [{"id": ADMIN["id"], "display_name": ADMIN["display_name"], "reason": "บัญชีของคุณเอง"}]})
        if path == "/api/admin/users/bulk-delete":
            return send({"deleted": [{k: who[k] for k in ("id", "display_name", "email")} for who in (LEARNER, TEACHER)],
                         "skipped": [{"id": ADMIN["id"], "display_name": ADMIN["display_name"], "reason": "ลบบัญชีของตัวเองไม่ได้"}],
                         "counts": {"submissions": 14, "templates": 3, "comments": 5, "enrollments": 2, "drafts": 4}})
        if path == "/api/admin/audit-logs/actions":
            return send([{"action": "auth.login", "count": 300}, {"action": "submission.create", "count": 40}])
        if path == "/api/admin/audit-logs":
            return send([{"id": i, "actor_id": 21, "actor": {"id": 21, "display_name": "สมชาย ใจดี", "email": "user21@example.com"},
                          "action": "auth.login", "target_type": "user", "target_id": "21", "details": {}, "request_path": "/api/auth/login",
                          "status_code": 200, "created_at": iso(i * 7)} for i in range(1, 30)], headers={"X-Total-Count": "29"})
        if path == "/api/admin/trash":
            return send([{"kind": "course", "id": 4, "name": "ประมวลผลภาพขั้นกลาง", "context": "IP102 · 1 บท", "deleted_by": "อ.วิภาวรรณ",
                          "reason": "สร้างซ้ำ", "deleted_at": iso(3000), "days_left": 28},
                         {"kind": "lesson", "id": 15, "name": "บทที่ทดลองไว้", "context": "พื้นฐานการประมวลผลภาพ", "deleted_by": "อ.วิภาวรรณ",
                          "reason": None, "deleted_at": iso(9000), "days_left": 24}])
        if path == "/api/upload-limits":
            return send({"max_upload_mb": 20})
        return send({"detail": f"unmocked {path}"}, 404)
    return handle

# WCAG contrast of every visible text element against its composited background (gradients and images are ignored;
# disabled controls and React Flow nodes, whose colors are node categories, are skipped)
AUDIT_JS = r"""(() => {
  const parse = (c) => { const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[\s,\/]+/).filter(Boolean).map(Number); return [p[0], p[1], p[2], p.length > 3 ? p[3] : 1]; };
  const lum = (c) => { const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); }; return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const blend = (t, b) => [0, 1, 2].map((i) => t[i] * t[3] + b[i] * (1 - t[3])).concat(1);
  const bgOf = (el) => { const stack = []; for (let e = el; e; e = e.parentElement) { const c = parse(getComputedStyle(e).backgroundColor); if (c && c[3] > 0) { stack.push(c); if (c[3] >= 1) break; } } let b = [255, 255, 255, 1]; for (let i = stack.length - 1; i >= 0; i--) b = blend(stack[i], b); return b; };
  const out = new Map();
  for (const el of document.querySelectorAll('body *')) {
    if (!el.childNodes || ![...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim())) continue;
    if (el.closest(':disabled, [aria-disabled=true], .react-flow__node, [aria-hidden=true], .sr-only')) continue;
    const cs = getComputedStyle(el); const r = el.getBoundingClientRect();
    if (cs.visibility === 'hidden' || r.width === 0 || r.height === 0) continue;
    const bg = bgOf(el); let fg = parse(cs.color); let op = 1;
    for (let e = el; e; e = e.parentElement) op *= +getComputedStyle(e).opacity;
    if (op === 0) continue;
    fg = blend([fg[0], fg[1], fg[2], fg[3] * op], bg);
    const a = lum(fg), b = lum(bg); const ratio = (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
    const size = parseFloat(cs.fontSize); const large = size >= 24 || (size >= 18.66 && +cs.fontWeight >= 700);
    if (ratio < (large ? 3 : 4.5)) { const key = el.tagName.toLowerCase() + '.' + [...el.classList].slice(0, 2).join('.'); if (!out.has(key)) out.set(key, ratio.toFixed(2) + ' ' + el.textContent.trim().slice(0, 24)); }
  }
  return [...out.entries()].map(([k, v]) => k + ' ' + v);
})()"""

# Lab tabs seeded from two official workflows so /lab shows real nodes (R4b checks node sizing)
_OFFICIAL = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "server", "official_templates.json")))
LAB_TABS = [{"id": f"tab-{i}", "name": name, "viewport": {"x": 40, "y": 40, "zoom": 0.8},
             "nodes": _OFFICIAL[k]["workflow"]["nodes"], "edges": _OFFICIAL[k]["workflow"]["edges"]}
            for i, (k, name) in enumerate([(6, "Homography"), (7, "YOLO")], 1)]


def seed_lab(ctx, me, role):
    if role == "labempty":  # an empty /lab (R9 first-step hint): tabs belong to the user but hold no nodes
        empty = [{"id": "tab-1", "name": "Workflow 1", "viewport": {"x": 0, "y": 0, "zoom": 1}, "nodes": [], "edges": []}]
        ctx.add_init_script("try{localStorage.setItem('n2n_app_tabs'," + json.dumps(json.dumps(empty)) +
                            ");localStorage.setItem('n2n_active_tab_id','tab-1');localStorage.setItem('n2n_tabs_owner'," +
                            json.dumps(str(me["id"])) + ")}catch(e){}")
    elif me:
        ctx.add_init_script("try{localStorage.setItem('n2n_app_tabs'," + json.dumps(json.dumps(LAB_TABS)) +
                            ");localStorage.setItem('n2n_active_tab_id','tab-1');localStorage.setItem('n2n_tabs_owner'," +
                            json.dumps(str(me["id"])) + ")}catch(e){}")


# role, signed-in user (None = guest), routes
PAGES = [
    ("guest", None, ["/", "/login", "/courses", "/courses/1", "/templates"]),
    ("learner", LEARNER, ["/", "/courses", "/courses/1", "/lessons/12", "/submissions", "/profile", "/templates", "/lab"]),
    ("teacher", TEACHER, ["/", "/teach", "/teach/1", "/submissions"]),
    ("admin", ADMIN, ["/", "/users", "/users#bulk", "/logs", "/admin/trash"]),  # #bulk: B1/B2 เลือกทุกคน แล้วเปิดกล่องยืนยัน
    ("labempty", LEARNER, ["/lab"]),
    ("lessonlab", LEARNER, ["/lessons/12#lab"]),  # R17: เปิด Lab จากหน้าบท (กดปุ่ม "เปิด Lab ของบทนี้")
]

with sync_playwright() as p:
    b = p.chromium.launch()
    for role, me, paths in PAGES:
        if role not in args.roles.split(","):
            continue
        for size in args.sizes.split(","):
            scheme = "dark" if size.endswith("dark") else "light"
            w = int(size[: -len(scheme)])
            h = 900 if w >= 1024 else (1024 if w >= 768 else 812)
            ctx = b.new_context(viewport={"width": w, "height": h}, color_scheme=scheme)
            seed_lab(ctx, me, role)
            pg = ctx.new_page()
            pg.route("**/api/**", make_handler(me))
            pg.route("**/static/**", lambda r, q: r.fulfill(status=404, body=""))
            errs, backend = [], []
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.on("request", lambda r: ":8000" in r.url and backend.append(r.url))
            for path in paths:
                pg.goto(BASE + path.split("#")[0])
                pg.wait_for_timeout(1500)
                if path.endswith("#lab"):
                    pg.get_by_role("button", name="เปิด Lab ของบทนี้").click()
                    pg.wait_for_timeout(2500)
                if path.endswith("#bulk"):
                    pg.get_by_role("checkbox", name="เลือกทุกคนที่แสดง").check()
                if CSS:
                    pg.add_style_tag(content=CSS)
                    pg.wait_for_timeout(1200)
                name = f"{role}_{path.strip('/').replace('/', '-').replace('#', '-') or 'home'}_{w}{scheme}.png"
                if args.audit:
                    for line in pg.evaluate(AUDIT_JS):
                        print("LOW", name, line)
                tall = w == 1440 and path != "/lab" and not path.endswith(("#lab", "#bulk"))
                if tall:  # the platform scrolls inside its own container, so grow the viewport to the content
                    need = pg.evaluate("Math.max(...[...document.querySelectorAll('*')].filter(e => e.scrollHeight > e.clientHeight + 4 && getComputedStyle(e).overflowY !== 'visible').map(e => e.scrollHeight - e.clientHeight), 0)")
                    pg.set_viewport_size({"width": w, "height": min(h + need, 4000)})
                    pg.wait_for_timeout(300)
                pg.screenshot(path=os.path.join(OUT, name), full_page=tall)
                if tall:
                    pg.set_viewport_size({"width": w, "height": h})
                if role == "teacher" and path == "/submissions":
                    pg.get_by_label("กรองตามกลุ่ม").select_option(label="นักศึกษาปี 68")
                    pg.wait_for_timeout(500)
                    pg.screenshot(path=os.path.join(OUT, name.replace(".png", "-filter.png")))
                if path.endswith("#bulk"):
                    pg.get_by_role("button", name="เปิดสิทธิ์ผู้สอน").click()
                    pg.wait_for_timeout(500)
                    pg.screenshot(path=os.path.join(OUT, name.replace(".png", "-confirm.png")))
                    pg.keyboard.press("Escape")
                    pg.get_by_role("button", name="ลบบัญชี", exact=True).click()
                    pg.wait_for_timeout(500)
                    pg.screenshot(path=os.path.join(OUT, name.replace(".png", "-delete.png")))
                    pg.keyboard.press("Escape")
                    pg.get_by_label("กรองตามกลุ่ม").select_option(label="นักศึกษาปี 68")
                    pg.wait_for_timeout(500)
                    pg.screenshot(path=os.path.join(OUT, name.replace(".png", "-filter.png")))
                    pg.locator(".users-filters").get_by_role("button", name="ล้างตัวกรอง").click()
                    pg.get_by_role("checkbox", name="เลือกทุกคนที่แสดง").first.check()
                    pg.get_by_role("button", name="ย้ายกลุ่ม").click()
                    pg.wait_for_timeout(500)
                    pg.screenshot(path=os.path.join(OUT, name.replace(".png", "-move.png")))
                    pg.locator("label.group-choice", has_text="นักศึกษาปี 69").click()
                    pg.wait_for_timeout(500)
                    pg.screenshot(path=os.path.join(OUT, name.replace(".png", "-move-chosen.png")))
                    pg.keyboard.press("Escape")
                    pg.get_by_role("button", name="จัดการกลุ่ม").click()
                    pg.wait_for_timeout(500)
                    pg.screenshot(path=os.path.join(OUT, name.replace(".png", "-groups.png")))
                    pg.get_by_role("button", name="ลบกลุ่ม นักศึกษาปี 68").click()
                    pg.wait_for_timeout(300)
                    pg.screenshot(path=os.path.join(OUT, name.replace(".png", "-groups-delete.png")))
                    pg.keyboard.press("Escape")
            if errs:
                print(role, w, "errors:", errs[:3])
            if backend:
                print(role, w, "REACHED :8000", backend[:3])
            ctx.close()
    b.close()
print("done")
