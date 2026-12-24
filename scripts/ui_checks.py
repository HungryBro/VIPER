"""Playwright checks for the post-checkpoint-2 UI fixes (A1-A4f, B5, B7b), against a mocked API (no real DB writes).

Run with the frontend dev server on http://localhost:5173: .venv/bin/python scripts/ui_checks.py
Kept for T23 to rerun."""
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

BASE = "http://localhost:5173"
NOW = datetime(2026, 11, 21, 12, 0, tzinfo=timezone.utc)
ADMIN = {"id": 2, "email": "admin@example.com", "display_name": "Admin", "avatar_url": None, "role": "admin",
         "status": "active", "banned_until": None, "can_teach": False}
results = []
skipped = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))


def skip(name, reason):
    skipped.append(name)
    print(f"SKIP: {reason}  [{name}]")


def iso(minutes=0):
    return (NOW - timedelta(minutes=minutes)).isoformat()


def log_row(i, action="auth.login"):
    return {"id": i, "actor_id": 2, "actor": {"id": 2, "display_name": "Admin", "email": "admin@example.com"},
            "action": action, "target_type": "user", "target_id": "2", "details": {}, "request_path": f"/api/p/{i}",
            "status_code": 200, "created_at": iso(i)}


def me_row(i):
    return {"id": i, "action": "auth.login", "target_type": "user", "target_id": "2", "details": {},
            "request_path": "/x", "status_code": 200, "created_at": iso(i)}


def owner():
    return {"id": 1, "display_name": "VIPER Official", "avatar_url": None}


def template(i, name, official=True, visibility="public"):
    return {"id": i, "owner_id": 1, "owner": owner(), "name": name, "description": "", "visibility": visibility,
            "cover_url": None, "comments_enabled": True, "is_official": official, "official_key": None,
            "created_at": iso(), "updated_at": iso()}


USERS = [
    {**ADMIN, "provider": "google", "last_login_at": iso(), "created_at": iso(9999)},
    {"id": 1, "email": "official-templates@viper.local", "display_name": "VIPER Official", "avatar_url": None,
     "role": "user", "status": "active", "banned_until": None, "can_teach": False, "provider": "system",
     "last_login_at": None, "created_at": iso(9999)},
    {"id": 3, "email": "learner@example.com", "display_name": "Learner", "avatar_url": None, "role": "user",
     "status": "active", "banned_until": None, "can_teach": False, "provider": "google", "last_login_at": iso(),
     "created_at": iso(9999)},
]


class Api:
    def __init__(self):
        self.calls = []
        self.drop_total_header = False
        self.templates = [template(10, "SIFT"), template(11, "ORB")]
        self.private = []
        self.users = list(USERS)
        self.groups = []  # B3: {"id", "name"}; members are counted from self.users
        self.next_group = 0
        self.hold_group = -1  # a move preview for this group is answered later, by the check
        self.held = []
        self.gone_group = -1  # a move to this group answers 409: deleted by someone else
        self.delete_conflicts = 0  # how many bulk deletes answer 409 before one works

    def handle(self, route, request):
        url = urlparse(request.url)
        path, q = url.path, parse_qs(url.query)
        self.calls.append((request.method, path, url.query, request.post_data))

        def send(body, status=200, headers=None):
            route.fulfill(status=status, content_type="application/json", body=json.dumps(body), headers=headers or {})

        if path == "/api/auth/me":
            return send(ADMIN)
        if path == "/api/auth/logout":
            return send({"ok": True})
        if path == "/api/admin/audit-logs/actions":
            return send([{"action": "auth.login", "count": 300}, {"action": "template.create", "count": 10},
                         {"action": "settings.update", "count": 4},
                         {"action": "trash.purge", "count": 2}, {"action": "submission.create", "count": 7}])
        if path == "/api/admin/audit-logs":
            offset = int(q.get("offset", ["0"])[0])
            limit = int(q.get("limit", ["100"])[0])
            action = q.get("action", [None])[0]
            if action == "template.create":
                rows = [log_row(5000 + i, "template.create") for i in range(5)] if offset == 0 else []
                return send(rows, headers={"X-Total-Count": "10"})
            if offset > 0:
                time.sleep(2.0)  # slow "load more"
            rows = [log_row(offset + i + 1) for i in range(limit)]
            headers = {} if self.drop_total_header else {"X-Total-Count": "300"}
            return send(rows, headers=headers)
        if path == "/api/admin/users":
            return send(self.users)
        if path == "/api/admin/groups" or path.startswith("/api/admin/groups/"):
            group_id = None if path == "/api/admin/groups" else int(path.rsplit("/", 1)[1])
            if request.method == "GET":
                return send([{**g, "members": sum(u.get("group_id") == g["id"] for u in self.users)}
                             for g in sorted(self.groups, key=lambda g: g["name"])])
            if request.method == "DELETE":
                self.groups = [g for g in self.groups if g["id"] != group_id]
                self.users = [{**u, "group_id": None} if u.get("group_id") == group_id else u for u in self.users]
                return route.fulfill(status=204)
            name = " ".join(json.loads(request.post_data)["name"].split())
            if any(g["name"] == name and g["id"] != group_id for g in self.groups):
                return send({"detail": "มีกลุ่มชื่อนี้อยู่แล้ว"}, status=409)
            if request.method == "POST":
                self.next_group += 1
                group_id = self.next_group
                self.groups.append({"id": group_id, "name": name})
            else:
                self.groups = [{**g, "name": name} if g["id"] == group_id else g for g in self.groups]
            return send({"id": group_id, "name": name, "members": 0}, status=201 if request.method == "POST" else 200)
        if path == "/api/admin/users/bulk" and request.method == "POST":
            order = json.loads(request.post_data or "{}")
            ids = order.pop("user_ids")
            dry_run = order.pop("dry_run")
            moving = "group_id" in order

            def why(user):
                if user["provider"] == "system":
                    return "บัญชีระบบแก้ไขไม่ได้"
                if moving:
                    same = user.get("group_id") == order["group_id"]
                    return "อยู่กลุ่มนี้อยู่แล้ว" if same else None
                return "บัญชีของคุณเอง" if user["id"] == ADMIN["id"] else None

            picked = [u for u in self.users if u["id"] in ids]
            updated = [{**u, **order} for u in picked if not why(u)]
            names = {g["id"]: g["name"] for g in self.groups}
            answer = {"updated": updated,
                      "skipped": [{"id": u["id"], "display_name": u["display_name"], "reason": why(u)}
                                  for u in picked if why(u)],
                      "leaving": {u["id"]: names[u["group_id"]] for u in picked
                                  if moving and not why(u) and u.get("group_id")}}
            if moving and order["group_id"] == self.gone_group:
                self.groups = [g for g in self.groups if g["id"] != self.gone_group]
                return send({"detail": "กลุ่มนี้ถูกลบไปแล้ว จึงยังไม่ได้ย้ายใคร"}, status=409)
            if moving and dry_run and order["group_id"] == self.hold_group:
                self.held.append((route, answer))
                return None
            if not dry_run:
                changed = {u["id"]: u for u in updated}
                self.users = [changed.get(u["id"], u) for u in self.users]
            return send(answer)
        if path == "/api/admin/users/bulk-delete" and request.method == "POST":
            order = json.loads(request.post_data or "{}")
            if not order.get("dry_run") and self.delete_conflicts:
                self.delete_conflicts -= 1
                return send({"detail": "ข้อมูลเปลี่ยนไปหลังตรวจ จึงยังไม่ได้ลบใคร"}, status=409)

            def why(user):
                if user["provider"] == "system":
                    return "บัญชีระบบลบไม่ได้"
                return "ลบบัญชีของตัวเองไม่ได้" if user["id"] == ADMIN["id"] else None

            picked = [u for u in self.users if u["id"] in order["user_ids"]]
            doomed = [{k: u[k] for k in ("id", "display_name", "email")} for u in picked if not why(u)]
            if not order.get("dry_run"):
                gone = {u["id"] for u in doomed}
                self.users = [u for u in self.users if u["id"] not in gone]
            return send({"deleted": doomed,
                         "skipped": [{"id": u["id"], "display_name": u["display_name"], "reason": why(u)}
                                     for u in picked if why(u)],
                         "counts": {"submissions": 2 * len(doomed), "templates": len(doomed), "comments": 0,
                                    "enrollments": 0, "drafts": 0}})
        if path.startswith("/api/admin/users/") and request.method == "PATCH":
            body = json.loads(request.post_data or "{}")
            user = next(u for u in USERS if u["id"] == int(path.rsplit("/", 1)[1]))
            return send({**user, **body})
        if path == "/api/me/summary":
            return send({"template_count": 0, "public_template_count": 0, "run_count": 0, "activity_count": 120,
                         "last_run_at": None, "last_activity_at": iso(), "last_login_at": iso(),
                         "member_since": iso(9999)})
        if path == "/api/me/activity":
            offset = int(q.get("offset", ["0"])[0])
            # page 2 overlaps page 1 by 10 rows (new logs arrived between the clicks)
            ids = range(1, 51) if offset == 0 else range(41, 91)
            return send([me_row(i) for i in ids], headers={"X-Total-Count": "120"})
        if path == "/api/templates/official":
            return send(self.templates)
        if path == "/api/templates/mine":
            return send(self.private)
        if path == "/api/templates" and request.method == "GET":
            return send([])
        if path == "/api/templates" and request.method == "POST":
            body = json.loads(request.post_data or "{}")
            created = template(99, body.get("name", "x"), official=False, visibility=body.get("visibility", "private"))
            self.private.append(created)
            return send({**created, "workflow": body.get("workflow")}, status=201)
        if path.startswith("/api/templates/") and request.method == "PATCH":
            return send({**self.templates[0], "workflow": {"version": 1, "nodes": [], "edges": []}})
        if path.startswith("/api/templates/") and path.endswith("/comments"):
            return send([])
        return send({"detail": f"unmocked {path}"}, status=404)


LAB_TABS = [{"id": "tab-1", "name": "Workflow 1", "viewport": {"x": 0, "y": 0, "zoom": 1}, "edges": [],
             "nodes": [{"id": "n1", "type": "sift", "position": {"x": 200, "y": 150},
                        "data": {"label": "SIFT", "status": "idle"}}]}]


def new_page(browser, api, **context_options):
    context = browser.new_context(viewport={"width": 1440, "height": 900}, **context_options)
    context.add_init_script(
        "try{localStorage.setItem('n2n_app_tabs'," + json.dumps(json.dumps(LAB_TABS)) +
        ");localStorage.setItem('n2n_active_tab_id','tab-1')"
        # Q201: the tabs belong to the signed-in user, or LabPage starts empty
        ";localStorage.setItem('n2n_tabs_owner'," + json.dumps(str(ADMIN["id"])) + ")}catch(e){}"
    )
    page = context.new_page()
    page.route("**/api/**", api.handle)
    console = []
    page.on("console", lambda message: console.append(message.text))
    return context, page, console


def run():
    with sync_playwright() as p:
        browser = p.chromium.launch()

        # ---- A2 + A4a: Logs ----
        api = Api()
        ctx, page, _ = new_page(browser, api)
        page.goto(f"{BASE}/logs")
        page.wait_for_selector("tr[data-log-id]")
        page.get_by_role("button", name="โหลดเพิ่ม").click()
        page.wait_for_timeout(200)
        options = page.get_by_label("กรองประเภทเหตุการณ์").locator("option").all_inner_texts()
        check("A2 filter lists categories with counts", "Template · 10" in options and "Login · 300" in options,
              f"options={options}")
        check("T13 settings/trash in ระบบ, submission in Course", "ระบบ · 6" in options and "Course · 7" in options,
              f"options={options}")
        page.get_by_label("กรองประเภทเหตุการณ์").select_option("template")
        page.wait_for_timeout(3000)
        button = page.get_by_role("button", name="โหลดเพิ่ม")
        actions = page.eval_on_selector_all("tr[data-log-id]", "rows => rows.map(r => r.innerText)")
        check("A2 load-more button usable after filter change", button.count() == 1 and button.is_enabled(),
              f"count={button.count()}")
        check("A2 only rows of the new filter", len(actions) == 5 and all("template.create" in a for a in actions),
              f"rows={len(actions)}")
        ctx.close()

        api = Api()
        api.drop_total_header = True
        ctx, page, _ = new_page(browser, api)
        page.goto(f"{BASE}/logs")
        page.wait_for_selector("tr[data-log-id]")
        total = page.get_by_test_id("log-total").inner_text()
        more = page.get_by_role("button", name="โหลดเพิ่ม").count()
        first = page.get_by_text("ถึงเหตุการณ์แรกสุดแล้ว").count()
        check("A4a Logs without X-Total-Count: total not 0, load-more shown", total != "0" and more == 1 and first == 0,
              f"total={total}")
        ctx.close()

        # ---- A4c: Profile duplicate rows ----
        api = Api()
        ctx, page, console = new_page(browser, api)
        page.goto(f"{BASE}/profile")
        page.get_by_role("tab", name="ประวัติ").or_(page.get_by_role("button", name="ประวัติ")).first.click()
        page.wait_for_selector(".profile-event-list > div")
        page.get_by_role("button", name="โหลดเพิ่ม").click()
        page.wait_for_timeout(800)
        rows = page.locator(".profile-event-list > div").count()
        dup_warnings = [m for m in console if "same key" in m]
        check("A4c Profile rows = unique ids (90)", rows == 90, f"rows={rows}")
        check("A4c no duplicate key warning", not dup_warnings, str(dup_warnings[:1]))
        ctx.close()

        # ---- B5 + A4b: Users ----
        api = Api()
        ctx, page, _ = new_page(browser, api)
        page.clock.install(time=NOW.timestamp())
        page.goto(f"{BASE}/users")
        page.wait_for_selector("tr[data-user-id='1']")
        system_row = page.locator("tr[data-user-id='1']")
        badge = system_row.get_by_text("บัญชีระบบ").count()
        controls = system_row.locator("select, button").count()
        check("B5 system account row shows badge", badge == 1)
        # B2: rows have no controls any more, the server skips the system account in every bulk order
        check("B5 system row has no control that changes it", controls == 0, f"controls={controls}")
        # ---- B1: เลือกหลายคนแล้วสั่งครั้งเดียว ----
        def bulk_posts():
            return [json.loads(c[3]) for c in api.calls if c[0] == "POST" and c[1] == "/api/admin/users/bulk"]

        bar = page.get_by_role("region", name="คำสั่งกับผู้ใช้ที่เลือก")
        search = page.get_by_label("ค้นหาผู้ใช้")
        select_all = page.get_by_role("checkbox", name="เลือกทุกคนที่แสดง")
        ticked = lambda: page.locator("tbody input[type='checkbox']:checked").count()
        learner_box = page.get_by_role("checkbox", name="เลือก Learner (learner@example.com)")
        admin_box = page.get_by_role("checkbox", name="เลือก Admin (admin@example.com)")
        headers = page.locator("thead th").all_inner_texts()
        check("B1/B2 rows have no controls at all and no empty action column",
              page.locator("tbody select, tbody button").count() == 0 and "การจัดการ" not in headers, str(headers))
        check("B1 no action bar while nobody is selected", bar.count() == 0)
        search.fill("@example.com")
        select_all.check()
        shown_count = bar.locator("strong").inner_text()
        search.fill("")
        check("B1 select all takes only the people the search shows",
              shown_count == "เลือก 2 คน" and ticked() == 2 and select_all.evaluate("box => box.indeterminate"),
              f"bar={shown_count} ticked={ticked()}")
        search.fill("learner@")
        search.fill("")
        check("B1 a person the search hides is no longer selected",
              ticked() == 1 and learner_box.is_checked() and bar.locator("strong").inner_text() == "เลือก 1 คน",
              f"ticked={ticked()}")
        admin_box.focus()
        page.keyboard.press("Space")
        check("B1 Space selects a row", ticked() == 2 and admin_box.is_checked())
        names = ["แบนคนที่เลือก", "เปลี่ยนบทบาทคนที่เลือก"]
        buttons = ["ยกเลิกแบน", "เปิดสิทธิ์ผู้สอน", "ปิดสิทธิ์ผู้สอน", "ย้ายกลุ่ม", "ล้างการเลือก", "ลบบัญชี"]
        check("B1 action bar has every order and clear",
              all(bar.get_by_label(n).count() == 1 for n in names)
              and all(bar.get_by_role("button", name=n, exact=True).count() == 1 for n in buttons))
        bar.get_by_role("button", name="ล้างการเลือก").click()
        check("B1 clear removes the selection and the bar", ticked() == 0 and bar.count() == 0)

        select_all.check()
        bar.get_by_role("button", name="เปิดสิทธิ์ผู้สอน").click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("button", name="ยืนยัน").wait_for()
        text = dialog.inner_text()
        check("B1 confirmation names who changes and who is skipped with the reason",
              all(t in text for t in ("จะเปลี่ยน 1 คน", "learner@example.com", "ข้าม 2 คน",
                                      "VIPER Official · บัญชีระบบแก้ไขไม่ได้", "Admin · บัญชีของคุณเอง")), text.replace("\n", " "))
        check("B1 opening the box only asks with dry_run", [b["dry_run"] for b in bulk_posts()][-1:] == [True]
              and all(b["dry_run"] for b in bulk_posts()), str(bulk_posts()))
        dialog.get_by_role("button", name="ยืนยัน").click()
        dialog.wait_for(state="detached")
        sent = bulk_posts()[-1]
        check("B1 confirm sends one order for everyone selected",
              sorted(sent["user_ids"]) == [1, 2, 3] and sent["can_teach"] is True and sent["dry_run"] is False
              and set(sent) == {"user_ids", "can_teach", "dry_run"}, json.dumps(sent))
        check("B1 rows update, selection clears, toast counts changed and skipped",
              "มี" == page.locator("tr[data-user-id='3'] td").nth(4).inner_text().strip() and ticked() == 0
              and bar.count() == 0 and page.get_by_text("เปลี่ยนแล้ว 1 คน ข้าม 2 คน").count() == 1)

        page.get_by_role("checkbox", name="เลือก VIPER Official (official-templates@viper.local)").check()
        bar.get_by_role("button", name="ยกเลิกแบน").click()
        dialog.get_by_text("ไม่มีใครเปลี่ยนได้").wait_for()
        check("B1 nobody can change: no confirm button",
              dialog.get_by_role("button", name="ยืนยัน").count() == 0
              and dialog.get_by_role("button", name="ปิด", exact=True).count() >= 1)
        page.keyboard.press("Escape")
        bar.get_by_role("button", name="ล้างการเลือก").click()

        learner_box.check()
        bar.get_by_label("แบนคนที่เลือก").select_option("BAN 1M")
        dialog.get_by_role("button", name="ยืนยัน").wait_for()
        page.clock.fast_forward(90_000)
        with page.expect_request(
                lambda r: r.url.endswith("/api/admin/users/bulk") and '"dry_run":false' in (r.post_data or "")) as ban:
            dialog.get_by_role("button", name="ยืนยัน").click()
        body = json.loads(ban.value.post_data)
        clicked_at = page.evaluate("Date.now()")
        until = datetime.fromisoformat(body["banned_until"].replace("Z", "+00:00")).timestamp() * 1000
        check("A4b banned_until = confirm time + 1 min", abs(until - (clicked_at + 60_000)) < 5_000,
              f"diff_ms={until - (clicked_at + 60_000):.0f}")
        dialog.wait_for(state="detached")

        # ---- B2: ลบหลายคน ----
        def delete_posts():
            return [json.loads(c[3]) for c in api.calls if c[0] == "POST" and c[1] == "/api/admin/users/bulk-delete"]

        select_all.check()
        bar.get_by_role("button", name="ลบบัญชี").click()
        typed = dialog.get_by_role("textbox")
        remove = dialog.get_by_role("button", name="ลบถาวร")
        typed.wait_for()
        text = dialog.inner_text().replace("\n", " ")
        check("B2 the box lists who goes, the totals, who is skipped and why, and the warnings",
              all(t in text for t in ("จะลบ 1 บัญชี", "ลบแล้วกู้คืนไม่ได้", "learner@example.com", "งานที่ส่ง 2", "Template 1",
                                      "ข้าม 2 คน", "บัญชีระบบลบไม่ได้", "ลบบัญชีของตัวเองไม่ได้", "ให้แบนแทน"))
              and "ความคิดเห็น" not in text, text)
        empty = remove.is_disabled()
        typed.fill("2")
        wrong = remove.is_disabled()
        typed.fill("1")
        check("B2 delete stays disabled until the right number is typed", empty and wrong and remove.is_enabled())
        looks = len([b for b in delete_posts() if b.get("dry_run")])
        api.delete_conflicts = 1
        remove.click()
        dialog.get_by_text("ข้อมูลเปลี่ยนไปหลังตรวจ").wait_for()
        typed.wait_for()
        refused, looked_again = delete_posts()[-2:]
        check("B2 409: message shown, the whole selection previewed again, typed number cleared",
              len([b for b in delete_posts() if b.get("dry_run")]) > looks and typed.input_value() == ""
              and remove.is_disabled() and looked_again.get("dry_run") is True
              and sorted(looked_again["user_ids"]) == [1, 2, 3] and refused == {"user_ids": [3], "expected": 1},
              str(delete_posts()))
        typed.focus()
        page.keyboard.type("1")
        page.keyboard.press("Tab")
        page.keyboard.press("Tab")
        page.keyboard.press("Enter")  # keyboard only: field, ยกเลิก, ลบถาวร
        dialog.wait_for(state="detached")
        sent = delete_posts()[-1]
        check("B2 confirm sends only the accounts listed for deletion, with their number",
              sent == {"user_ids": [3], "expected": 1}, json.dumps(sent))
        check("B2 deleted rows go, selection clears, toast gives the numbers (skipped from the preview)",
              page.locator("tr[data-user-id='3']").count() == 0 and page.locator("tr[data-user-id='1']").count() == 1
              and ticked() == 0 and bar.count() == 0 and page.get_by_text("ลบแล้ว 1 บัญชี ข้าม 2 บัญชี").count() == 1)
        page.get_by_role("checkbox", name="เลือก VIPER Official (official-templates@viper.local)").check()
        bar.get_by_role("button", name="ลบบัญชี").click()
        dialog.get_by_text("ไม่มีบัญชีที่ลบได้").wait_for()
        check("B2 nobody deletable: no delete button and no field",
              remove.count() == 0 and typed.count() == 0)
        page.keyboard.press("Escape")
        api.users = list(USERS)  # the deletion above really removes rows from the mock
        page.goto(f"{BASE}/")
        page.wait_for_timeout(1500)
        stat = page.locator(".stat", has_text="ผู้ใช้ที่เปิดใช้งาน").inner_text() if page.locator(".stat", has_text="ผู้ใช้ที่เปิดใช้งาน").count() else page.get_by_text("ผู้ใช้ที่เปิดใช้งาน").locator("..").inner_text()
        check("B5 admin dashboard active users excludes system (2)", "2" in stat and "3" not in stat, stat.replace("\n", " "))
        ctx.close()

        # ---- แบนที่เลยเวลาแล้ว: ข้อมูลที่โหลดมายังบอก banned แต่หน้าเว็บไม่นับว่าแบน ----
        api = Api()
        banned = lambda i, name, until: {**USERS[2], "id": i, "display_name": name, "email": f"{name}@example.com",
                                         "status": "banned", "banned_until": until}
        ago = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        soon = (datetime.now(timezone.utc) + timedelta(seconds=8)).isoformat()
        api.users = [USERS[0], banned(5, "passed", ago), banned(6, "soon", soon), banned(7, "forever", None)]
        ctx, page, _ = new_page(browser, api)
        page.goto(f"{BASE}/users")
        status = lambda i: page.locator(f"tr[data-user-id='{i}'] .badge", has_text="ถูกแบน").count() == 1
        page.locator("tr[data-user-id='7']").wait_for()
        check("an ended ban is not shown as banned, a running and an endless one are",
              [status(i) for i in (5, 6, 7)] == [False, True, True], str([status(i) for i in (5, 6, 7)]))
        page.locator("tr[data-user-id='6']").get_by_text("เปิดใช้งาน").wait_for(timeout=15_000)
        check("a page left open drops 'banned' when the ban ends, without loading again",
              [status(i) for i in (6, 7)] == [False, True]
              and len([c for c in api.calls if c[0] == "GET" and c[1] == "/api/admin/users"]) <= 2)
        api.users = [USERS[0], banned(5, "passed", ago), banned(7, "forever", None)]
        page.goto(f"{BASE}/")
        stat = page.get_by_text("ผู้ใช้ที่เปิดใช้งาน").locator("..")
        stat.filter(has_text="2").wait_for()
        check("admin dashboard counts someone whose ban has ended as active", "3" not in stat.inner_text(),
              stat.inner_text().replace("\n", " "))
        ctx.close()

        # ---- B3: กลุ่มของผู้ใช้ ----
        api = Api()
        ctx, page, _ = new_page(browser, api)
        page.goto(f"{BASE}/users")
        page.wait_for_selector("tr[data-user-id='1']")
        bar = page.get_by_role("region", name="คำสั่งกับผู้ใช้ที่เลือก")
        dialog = page.get_by_role("dialog")
        move = bar.get_by_role("button", name="ย้ายกลุ่ม")
        cell = lambda user_id: page.locator(f"tr[data-user-id='{user_id}'] td.users-group").inner_text().strip()
        tick = lambda name: page.get_by_role("checkbox", name=f"เลือก {name}").check()
        confirm = dialog.get_by_role("button", name="ยืนยัน")
        row = lambda name: dialog.locator("label.group-choice", has_text=name)
        choices = lambda: [" ".join(t.split()) for t in dialog.locator("label.group-choice").all_inner_texts()]
        chosen = lambda: [" ".join(t.split()) for t in dialog.locator("label.group-choice:has(input:checked)").all_inner_texts()]
        changes = dialog.get_by_label("คนที่จะเปลี่ยน")
        orders = lambda: [json.loads(c[3]) for c in api.calls if c[0] == "POST" and c[1] == "/api/admin/users/bulk"]
        check("B3 the table has a group column, everyone starts without one",
              page.locator("thead th").all_inner_texts().count("กลุ่ม") == 1
              and [cell(i) for i in (1, 2, 3)] == ["ไม่มีกลุ่ม"] * 3)
        tick("Learner (learner@example.com)")
        move.click()
        check("B3 move box with no group yet: the form to make one, only 'no group', nothing chosen",
              dialog.get_by_role("heading", name="ย้าย 1 คนไปกลุ่ม").count() == 1
              and dialog.get_by_label("ชื่อกลุ่มใหม่").count() == 1 and choices() == ["ไม่มีกลุ่ม"]
              and chosen() == [] and confirm.is_disabled() and orders() == [], str(choices()))
        page.keyboard.press("Escape")

        page.get_by_role("button", name="จัดการกลุ่ม").click()
        dialog.get_by_text("ยังไม่มีกลุ่ม", exact=True).wait_for()
        check("B3 the manage box has its empty state", dialog.get_by_role("radio").count() == 0)
        page.keyboard.press("Escape")

        page.get_by_role("button", name="จัดการกลุ่ม").click()
        field = dialog.get_by_label("ชื่อกลุ่มใหม่")
        create = dialog.get_by_role("button", name="สร้างกลุ่ม")
        groups = dialog.get_by_role("list", name="กลุ่มทั้งหมด")
        rows = lambda: [" ".join(t.split()) for t in groups.locator(".group-name").all_inner_texts()]
        empty_disabled = create.is_disabled()
        for name in ("  นักศึกษาปี   68 ", "ปี 69"):
            field.fill(name)
            field.press("Enter")
            page.wait_for_function("() => document.querySelector('[aria-label=ชื่อกลุ่มใหม่]').value === ''")
        check("B3 create: the list shows each name with its number of people",
              empty_disabled and rows() == ["นักศึกษาปี 68 0 คน", "ปี 69 0 คน"], str(rows()))
        field.fill("นักศึกษาปี 68")
        create.click()
        dialog.get_by_role("alert").wait_for()
        check("B3 a name already used shows the server message and keeps what was typed",
              dialog.get_by_role("alert").inner_text() == "มีกลุ่มชื่อนี้อยู่แล้ว" and len(rows()) == 2
              and field.input_value() == "นักศึกษาปี 68")
        dialog.get_by_role("button", name="เปลี่ยนชื่อกลุ่ม ปี 69").click()
        renaming = dialog.get_by_label("ชื่อใหม่ของกลุ่ม ปี 69")
        renaming.press("Escape")
        check("B3 Escape leaves the rename, not the box", renaming.count() == 0 and dialog.count() == 1)
        dialog.get_by_role("button", name="เปลี่ยนชื่อกลุ่ม ปี 69").click()
        renaming.fill("รุ่น 69")
        renaming.press("Enter")
        renaming.wait_for(state="detached")
        check("B3 rename in place", rows() == ["นักศึกษาปี 68 0 คน", "รุ่น 69 0 คน"], str(rows()))
        page.keyboard.press("Escape")

        move.click()
        check("B3 move box: each group with its number of people, 'no group' last, nothing chosen, confirm off",
              choices() == ["นักศึกษาปี 68 0 คน", "รุ่น 69 0 คน", "ไม่มีกลุ่ม"] and chosen() == []
              and confirm.is_disabled() and orders() == [], str(choices()))
        box = row("นักศึกษาปี 68").bounding_box()
        row("นักศึกษาปี 68").click(position={"x": box["width"] - 8, "y": box["height"] / 2})  # empty end of the row
        changes.wait_for()
        first_box = dialog.inner_text()
        check("B3 clicking anywhere on a row chooses it and shows the preview in the same box",
              chosen() == ["นักศึกษาปี 68 0 คน"] and page.get_by_role("dialog").count() == 1
              and "จะเปลี่ยน 1 คน" in first_box and confirm.is_enabled() and [b["dry_run"] for b in orders()] == [True])
        confirm.click()
        dialog.wait_for(state="detached")
        check("B3 move: the row shows the new group, no 'leaving' note for someone without one",
              cell(3) == "นักศึกษาปี 68" and "ออกจาก" not in first_box and bar.count() == 0, cell(3))
        tick("Learner (learner@example.com)")
        tick("Admin (admin@example.com)")
        move.click()
        row("รุ่น 69").click()
        changes.wait_for()
        lines = changes.locator("li").all_inner_texts()
        check("B3 the box names the group each person leaves, only for those who have one",
              len(lines) == 2 and [("ออกจาก นักศึกษาปี 68" in t, "Learner" in t) for t in lines].count((True, True)) == 1
              and [("ออกจาก" in t) for t in lines].count(True) == 1, str(lines))
        confirm.click()
        dialog.wait_for(state="detached")
        sent = [json.loads(c[3]) for c in api.calls if c[0] == "POST" and c[1] == "/api/admin/users/bulk"][-1]
        check("B3 the order is just the group", sorted(sent) == ["dry_run", "group_id", "user_ids"], str(sent))
        page.get_by_role("button", name="จัดการกลุ่ม").click()
        groups.wait_for()
        check("B3 table and counts agree after moving", [cell(2), cell(3)] == ["รุ่น 69"] * 2
              and rows() == ["นักศึกษาปี 68 0 คน", "รุ่น 69 2 คน"], str(rows()))
        dialog.get_by_role("button", name="ลบกลุ่ม รุ่น 69").click()
        text = dialog.inner_text().replace("\n", " ")
        check("B3 delete asks first: how many lose the group, no account is deleted",
              "2 คนจะไม่มีกลุ่ม" in text and "ไม่มีบัญชีใดถูกลบ" in text
              and not [c for c in api.calls if c[0] == "DELETE"], text)
        dialog.get_by_role("button", name="ลบกลุ่ม", exact=True).click()
        dialog.get_by_text("รุ่น 69").wait_for(state="detached")
        page.keyboard.press("Escape")
        tick("Learner (learner@example.com)")
        move.click()
        check("B3 after deleting a group: everyone stays, they show no group, the move box drops it",
              page.locator("tbody tr").count() == 3 and [cell(2), cell(3)] == ["ไม่มีกลุ่ม"] * 2
              and choices() == ["นักศึกษาปี 68 0 คน", "ไม่มีกลุ่ม"], str(choices()))
        row("ไม่มีกลุ่ม").click()
        dialog.get_by_text("ไม่มีใครเปลี่ยนได้").wait_for()
        check("B3 nobody can be moved: the skipped are listed and confirm stays off",
              dialog.get_by_label("คนที่ถูกข้าม").count() == 1 and confirm.is_disabled())
        page.keyboard.press("Escape")

        # a slow preview of an earlier choice must not replace the one of the later choice
        move.click()
        api.hold_group = 1
        with page.expect_request(lambda r: r.url.endswith("/api/admin/users/bulk")):
            row("นักศึกษาปี 68").click()
        waiting = dialog.get_by_text("กำลังตรวจว่าใครเปลี่ยนได้บ้าง").count() == 1 and confirm.is_disabled()
        row("ไม่มีกลุ่ม").click()
        dialog.get_by_text("ไม่มีใครเปลี่ยนได้").wait_for()
        late, answer = api.held.pop()
        late.fulfill(status=200, content_type="application/json", body=json.dumps(answer))
        page.wait_for_timeout(500)
        check("B3 confirm is off while the preview loads, and a late older preview is dropped",
              waiting and chosen() == ["ไม่มีกลุ่ม"] and changes.count() == 0 and confirm.is_disabled())
        api.hold_group = -1

        field = dialog.get_by_label("ชื่อกลุ่มใหม่")
        field.fill("นักศึกษาปี 70")
        field.press("Enter")
        changes.wait_for()
        check("B3 a group made in the move box joins the list and is chosen",
              chosen() == ["นักศึกษาปี 70 0 คน"] and field.input_value() == "" and confirm.is_enabled(), str(chosen()))
        field.fill("นักศึกษาปี 68")
        field.press("Enter")
        dialog.get_by_role("alert").wait_for()
        check("B3 a name already used in the move box keeps the choice and what was typed",
              dialog.get_by_role("alert").inner_text() == "มีกลุ่มชื่อนี้อยู่แล้ว" and chosen() == ["นักศึกษาปี 70 0 คน"]
              and field.input_value() == "นักศึกษาปี 68")
        check("B3 the move box has no rename or delete",
              dialog.get_by_role("button", name="เปลี่ยนชื่อ").count() == 0
              and dialog.get_by_role("button", name="ลบ").count() == 0)
        dialog.locator("input[type='radio']:checked").focus()
        page.keyboard.press("ArrowDown")
        dialog.get_by_text("ไม่มีใครเปลี่ยนได้").wait_for()
        down = chosen()
        page.keyboard.press("ArrowUp")
        changes.wait_for()
        check("B3 arrow keys move between the choices", down == ["ไม่มีกลุ่ม"] and chosen() == ["นักศึกษาปี 70 0 คน"],
              f"down={down} up={chosen()}")
        inside_box = []
        for _ in range(9):
            page.keyboard.press("Tab")
            inside_box.append(page.evaluate("() => !!document.activeElement.closest('[role=dialog]')"))
        page.keyboard.press("Escape")
        check("B3 focus stays in the box and Escape closes it without moving anyone",
              all(inside_box) and dialog.count() == 0 and cell(3) == "ไม่มีกลุ่ม"
              and len([b for b in orders() if not b["dry_run"]]) == 2, str(inside_box))

        move.click()
        api.gone_group = next(g["id"] for g in api.groups if g["name"] == "นักศึกษาปี 70")
        row("นักศึกษาปี 70").click()
        dialog.get_by_role("alert").wait_for()
        row("นักศึกษาปี 70").wait_for(state="detached")
        check("B3 a group deleted meanwhile: the message, a new list, no choice",
              dialog.get_by_role("alert").inner_text() == "กลุ่มนี้ถูกลบไปแล้ว จึงยังไม่ได้ย้ายใคร"
              and choices() == ["นักศึกษาปี 68 0 คน", "ไม่มีกลุ่ม"] and chosen() == [] and confirm.is_disabled(),
              str(choices()))
        page.keyboard.press("Escape")
        height = bar.bounding_box()["height"]
        check("B3 1440px: the action bar takes one or two lines", height <= 120, f"height={height}")
        ctx.close()

        # B1 at 375 px with a long table: the bar stays on screen and nothing runs off the side
        api = Api()
        api.users += [{**USERS[2], "id": 100 + i, "email": f"student{i}.with.a.long.address@example.ac.th",
                       "display_name": f"นักศึกษาคนที่ {i} ชื่อยาวมากพอให้ต้องตัดบรรทัด", "group_id": 1} for i in range(30)]
        api.groups = [{"id": 1, "name": "นักศึกษาชั้นปีที่หนึ่งสาขาวิศวกรรมคอมพิวเตอร์และปัญญาประดิษฐ์รหัสหกแปด"}]
        api.groups += [{"id": i, "name": f"รุ่น {i}"} for i in range(2, 22)]
        ctx, page, _ = new_page(browser, api, has_touch=True, is_mobile=True)
        page.set_viewport_size({"width": 375, "height": 812})
        page.goto(f"{BASE}/users")
        page.wait_for_selector("tr[data-user-id='1']")
        page.get_by_role("checkbox", name="เลือกทุกคนที่แสดง").check()
        bar = page.get_by_role("region", name="คำสั่งกับผู้ใช้ที่เลือก")
        outside = lambda: page.evaluate("""() => [...document.querySelectorAll('.page *, .modal *')]
            .filter(e => { const r = e.getBoundingClientRect();
                           return r.width > 1 && !e.closest('thead') && (r.right > innerWidth + 1 || r.left < -1); })
            .map(e => e.tagName + '.' + e.className).slice(0, 5)""")
        inside = lambda box: box["y"] >= 0 and box["y"] + box["height"] <= 812
        at_top = bar.bounding_box()
        page.locator("tr[data-user-id='115']").scroll_into_view_if_needed()
        in_middle = bar.bounding_box()
        check("B1 375px: select all works and the bar stays on screen while the list scrolls",
              bar.locator("strong").inner_text() == "เลือก 33 คน" and inside(at_top) and inside(in_middle),
              f"top={at_top} middle={in_middle}")
        check("B1 375px: no sideways overflow with the action bar", not outside(), str(outside()))
        height = bar.bounding_box()["height"]
        check("B3 375px: the bar with the move button covers less than 40% of the screen", height < 0.4 * 812,
              f"height={height}")
        page.get_by_role("button", name="จัดการกลุ่ม").click()
        page.get_by_role("dialog").get_by_role("list", name="กลุ่มทั้งหมด").wait_for()
        check("B3 375px: the group box fits a long name", not outside(), str(outside()))
        page.keyboard.press("Escape")
        bar.get_by_role("button", name="ย้ายกลุ่ม").click()
        confirm = page.get_by_role("dialog").get_by_role("button", name="ยืนยัน")
        groups = page.get_by_role("dialog").get_by_role("list", name="ตัวเลือกกลุ่ม")
        scrolls = groups.evaluate("list => list.scrollHeight > list.clientHeight")
        before = confirm.bounding_box()
        check("B3 375px: a long list of groups scrolls inside the move box, its buttons stay in view",
              scrolls and inside(before) and not outside(), f"scrolls={scrolls} confirm={before} {outside()}")
        page.get_by_role("dialog").locator("label.group-choice").first.click()
        page.get_by_role("dialog").get_by_text("จะเปลี่ยน").or_(page.get_by_role("dialog").get_by_text("ไม่มีใครเปลี่ยนได้")).wait_for()
        after = confirm.bounding_box()
        check("B3 375px: with the preview shown the buttons are still in view and nothing runs off the side",
              inside(after) and not outside(), f"confirm={after} {outside()}")
        page.keyboard.press("Escape")
        bar.get_by_role("button", name="ปิดสิทธิ์ผู้สอน", exact=True).click()
        page.get_by_role("dialog").get_by_role("button", name="ยืนยัน").wait_for()
        confirm = page.get_by_role("dialog").get_by_role("button", name="ยืนยัน")
        confirm.scroll_into_view_if_needed()
        check("B1 375px: the confirmation box fits, long names scroll inside it",
              not outside() and inside(confirm.bounding_box())
              and page.get_by_label("คนที่จะเปลี่ยน").evaluate("list => list.scrollHeight > list.clientHeight"),
              str(outside()))
        page.keyboard.press("Escape")
        delete = bar.get_by_role("button", name="ลบบัญชี")
        unban = bar.get_by_role("button", name="ยกเลิกแบน")
        check("B2 375px: delete sits apart from the reversible orders",
              delete.bounding_box()["y"] + delete.bounding_box()["height"] <= unban.bounding_box()["y"]
              and inside(delete.bounding_box()), f"{delete.bounding_box()} {unban.bounding_box()}")
        delete.click()
        field = page.get_by_role("dialog").get_by_role("textbox")
        field.wait_for()
        field.fill("31")
        remove = page.get_by_role("dialog").get_by_role("button", name="ลบถาวร")
        remove.scroll_into_view_if_needed()
        check("B2 375px: the delete box fits and can be confirmed",
              not outside() and inside(remove.bounding_box()) and remove.is_enabled(), str(outside()))
        ctx.close()

        # ---- B4: กรองตามกลุ่ม บทบาท สถานะ ----
        api = Api()
        person = lambda i, name, **extra: {**USERS[2], "id": i, "display_name": name, "email": f"{name}@example.com",
                                           "group_id": None, **extra}
        api.groups = [{"id": 1, "name": "รุ่น 68"}, {"id": 2, "name": "รุ่น 69"}]
        api.next_group = 2
        api.users = [{**USERS[0], "can_teach": True}, person(3, "nid", group_id=1),
                     person(5, "teach", group_id=1, can_teach=True), person(6, "out", group_id=2, status="banned"),
                     person(7, "free")]
        ctx, page, _ = new_page(browser, api)
        page.goto(f"{BASE}/users")
        page.locator("tr[data-user-id='7']").wait_for()
        rows = lambda: sorted(int(i) for i in page.locator("tbody tr[data-user-id]").evaluate_all(
            "rows => rows.map(row => row.dataset.userId)"))
        badge = lambda: page.locator(".users-heading-actions .badge").inner_text().strip()
        pick = lambda name, label: page.get_by_label(f"กรองตาม{name}").select_option(label=label)
        clear = page.locator(".users-filters").get_by_role("button", name="ล้างตัวกรอง")
        search = page.get_by_label("ค้นหาผู้ใช้")
        bar = page.get_by_role("region", name="คำสั่งกับผู้ใช้ที่เลือก")
        dialog = page.get_by_role("dialog")
        select_all = page.get_by_role("checkbox", name="เลือกทุกคนที่แสดง")
        count = lambda: bar.locator("strong").inner_text() if bar.count() else ""
        check("B4 nothing filtered: the total, no clear button", badge() == "5 ผู้ใช้" and clear.count() == 0, badge())
        got = []
        for label in ("รุ่น 68", "ไม่มีกลุ่ม"):
            pick("กลุ่ม", label)
            got.append(rows())
        check("B4 filter by group and by no group", got == [[3, 5], [2, 7]] and badge() == "แสดง 2 จาก 5 คน",
              f"{got} {badge()}")
        clear.click()
        got = []
        for label in ("ผู้ใช้", "ผู้สอน", "ผู้ดูแล"):
            pick("บทบาท", label)
            got.append(rows())
        check("B4 filter by role: an admin who can teach is only an admin", got == [[3, 6, 7], [5], [2]], str(got))
        clear.click()
        got = []
        for label in ("เปิดใช้งาน", "ถูกแบน"):
            pick("สถานะ", label)
            got.append(rows())
        check("B4 filter by status", got == [[2, 3, 5, 7], [6]], str(got))
        clear.click()
        pick("กลุ่ม", "รุ่น 68")
        pick("บทบาท", "ผู้ใช้")
        search.fill("example.com")
        both = rows()
        search.fill("teach@")
        nobody = rows()
        empty_clear = page.locator(".table-scroll").get_by_role("button", name="ล้างตัวกรอง")
        check("B4 two filters and the search must all match; nobody: empty state with a clear button",
              both == [3] and nobody == [] and badge() == "แสดง 0 จาก 5 คน" and empty_clear.count() == 1
              and page.get_by_text("ไม่พบผู้ใช้").count() == 1, f"{both} {nobody} {badge()}")
        empty_clear.click()
        check("B4 clear resets the filters and the search",
              rows() == [2, 3, 5, 6, 7] and search.input_value() == "" and clear.count() == 0
              and [page.get_by_label(f"กรองตาม{n}").input_value() for n in ("กลุ่ม", "บทบาท", "สถานะ")] == [""] * 3)

        pick("กลุ่ม", "รุ่น 68")
        select_all.check()
        bar.get_by_role("button", name="ปิดสิทธิ์ผู้สอน", exact=True).click()
        dialog.get_by_role("button", name="ยกเลิก").wait_for()
        sent = [json.loads(c[3]) for c in api.calls if c[1] == "/api/admin/users/bulk"][-1]["user_ids"]
        check("B4 select all under a group filter orders the whole group and nobody else", sorted(sent) == [3, 5],
              str(sent))
        page.keyboard.press("Escape")
        pick("บทบาท", "ผู้สอน")
        narrowed = count()
        pick("บทบาท", "ทุกบทบาท")
        check("B4 someone a filter hides drops out of the selection and does not come back ticked",
              narrowed == "เลือก 1 คน" and count() == "เลือก 1 คน"
              and not page.get_by_role("checkbox", name="เลือก nid (nid@example.com)").is_checked(), f"{narrowed} {count()}")
        select_all.check()
        api.users = [{**u, "group_id": 2} if u["id"] == 3 else u for u in api.users]  # moved by someone else
        page.get_by_role("button", name="จัดการกลุ่ม").click()
        dialog.get_by_role("button", name="เปลี่ยนชื่อกลุ่ม รุ่น 68").click()
        dialog.get_by_label("ชื่อใหม่ของกลุ่ม รุ่น 68").fill("ปี 68")
        page.keyboard.press("Enter")
        dialog.get_by_role("button", name="ลบกลุ่ม ปี 68").wait_for()
        page.keyboard.press("Escape")
        group_filter = page.get_by_label("กรองตามกลุ่ม")
        check("B4 a renamed group stays chosen; a reload that hides someone drops them from the selection",
              group_filter.input_value() == "1" and rows() == [5] and count() == "เลือก 1 คน",
              f"{group_filter.input_value()} {rows()} {count()}")
        page.get_by_role("button", name="จัดการกลุ่ม").click()
        dialog.get_by_role("button", name="ลบกลุ่ม ปี 68").click()
        dialog.get_by_role("button", name="ลบกลุ่ม", exact=True).click()
        dialog.get_by_text("ปี 68").first.wait_for(state="detached")
        page.keyboard.press("Escape")
        check("B4 the filtered group deleted: back to all groups",
              group_filter.input_value() == "" and rows() == [2, 3, 5, 6, 7] and clear.count() == 0,
              f"{group_filter.input_value()} {rows()}")

        soon = (datetime.now(timezone.utc) + timedelta(seconds=6)).isoformat()
        api.users = [USERS[0], person(6, "out", status="banned"), person(8, "soon", status="banned", banned_until=soon)]
        page.reload()
        page.locator("tr[data-user-id='8']").wait_for()
        pick("สถานะ", "ถูกแบน")
        select_all.check()
        bar.get_by_role("button", name="เปิดสิทธิ์ผู้สอน").click()
        dialog.get_by_role("button", name="ยกเลิก").wait_for()
        dialog.wait_for(state="detached", timeout=15_000)
        check("B4 a ban that ends hides the person, drops them from the selection and closes the open order",
              rows() == [6] and count() == "เลือก 1 คน"
              and page.get_by_text("รายชื่อที่แสดงเปลี่ยนไป").count() == 1, f"{rows()} {count()}")
        ctx.close()

        api = Api()
        api.groups = [{"id": 1, "name": "นักศึกษาชั้นปีที่หนึ่งสาขาวิศวกรรมคอมพิวเตอร์และปัญญาประดิษฐ์รหัสหกแปด"}]
        api.users = [USERS[0], {**USERS[2], "group_id": 1}]
        ctx, page, _ = new_page(browser, api)
        page.set_viewport_size({"width": 375, "height": 812})
        page.goto(f"{BASE}/users")
        page.locator("tr[data-user-id='3']").wait_for()
        search = page.get_by_label("ค้นหาผู้ใช้")
        controls = [page.locator(".users-search"), *(page.get_by_label(f"กรองตาม{n}") for n in ("กลุ่ม", "บทบาท", "สถานะ"))]
        lines = lambda: (len({round(c.bounding_box()["y"]) for c in controls[1:]}) == 1
                         and controls[1].bounding_box()["y"] + controls[1].bounding_box()["height"]
                         - controls[0].bounding_box()["y"] <= 100)
        fits = lambda: page.evaluate("() => document.documentElement.scrollWidth <= innerWidth")
        before = lines() and fits()
        page.get_by_label("กรองตามกลุ่ม").select_option("1")
        clear = page.locator(".users-filters").get_by_role("button", name="ล้างตัวกรอง")
        check("B4 375px: search and filters take two lines, also with the clear button, nothing runs off the side",
              before and lines() and fits()
              and abs(clear.bounding_box()["y"] - controls[0].bounding_box()["y"]) < 10,
              f"before={before} {[c.bounding_box() for c in controls]}")
        ctx.close()

        # ---- A1 + A4e + A4f + A4d: Lab ----
        api = Api()
        ctx, page, _ = new_page(browser, api)
        page.goto(f"{BASE}/lab")
        page.wait_for_selector(".react-flow__node")
        # let the viewport settle (a refit may run after restore) and the history take its first snapshot
        page.wait_for_timeout(1500)
        node = page.locator(".react-flow__node").first
        node.click()
        page.get_by_role("button", name="เก็บ Template").click()
        page.wait_for_selector("[aria-modal='true']")
        for key in ("Backspace", "Delete", "Control+z", "Meta+z", "Control+v"):
            page.keyboard.press(key)
        page.wait_for_timeout(200)
        during = page.locator(".react-flow__node").count()
        name_input = page.locator("[aria-modal='true'] input").first
        name_input.fill("Typed name")
        name_input.press("Backspace")
        typed = name_input.input_value()
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        if page.locator("[aria-modal='true']").count():
            page.locator("[aria-modal='true']").get_by_role("button", name="ยกเลิก").click()
        page.locator(".react-flow__node").first.click()
        page.keyboard.press("Delete")
        page.wait_for_timeout(200)
        after = page.locator(".react-flow__node").count()
        check("A1 hotkeys ignored while SAVE TEMPLATE open", during == 1, f"nodes={during}")
        check("A1 typing in the dialog still works", typed == "Typed nam", typed)
        check("A1 Delete works again after closing", after == 0, f"nodes={after}")
        page.keyboard.press("Control+z")
        page.keyboard.press("Meta+z")
        page.wait_for_timeout(300)
        page.get_by_role("button", name="วิธีใช้ VIPER Lab").click()
        page.wait_for_selector("[aria-modal='true']")
        page.locator(".react-flow__node").first.click(force=True) if page.locator(".react-flow__node").count() else None
        page.keyboard.press("Delete")
        page.wait_for_timeout(200)
        during_help = page.locator(".react-flow__node").count()
        check("A1 hotkeys ignored while help open", during_help >= 1, f"nodes={during_help}")
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
        ctx.close()

        # A4e + A4f
        api = Api()
        ctx, page, _ = new_page(browser, api)
        page.goto(f"{BASE}/lab")
        page.wait_for_selector(".react-flow__node")
        # A4e/A4f need the library TEMPLATES tab; it is hidden while SHOW_LAB_TEMPLATES_TAB=false in sidebar.tsx
        if page.locator("aside button", has_text="TEMPLATES").count() == 0:
            skip("A4e/A4f", "แท็บ Templates ถูกซ่อน (SHOW_LAB_TEMPLATES_TAB=false)")
        else:
            page.get_by_role("button", name="Templates", exact=False).first.click()
            page.wait_for_timeout(800)
            official_gets = lambda: sum(1 for c in api.calls if c[0] == "GET" and c[1] == "/api/templates/official")
            before_save = official_gets()
            page.get_by_role("button", name="เก็บ Template").click()
            dialog = page.locator("[aria-modal='true']")
            dialog.locator("input").first.fill("From Lab")
            dialog.get_by_role("button", name="บันทึก").last.click()
            page.wait_for_timeout(800)
            check("A4f library list reloads after SAVE TEMPLATE", official_gets() > before_save,
                  f"{before_save}->{official_gets()}")
            if page.locator("[aria-modal='true']").count():
                page.keyboard.press("Escape")
                page.wait_for_timeout(200)
            if page.locator("[aria-modal='true']").count():
                page.locator("[aria-modal='true']").get_by_role("button").first.click()
            before_nav = official_gets()
            page.evaluate("window.history.pushState({}, '', '/templates'); dispatchEvent(new PopStateEvent('popstate'))")
            page.wait_for_timeout(800)
            page.evaluate("window.history.pushState({}, '', '/lab'); dispatchEvent(new PopStateEvent('popstate'))")
            page.wait_for_timeout(1000)
            check("A4f library list reloads when returning to /lab", official_gets() > before_nav,
                  f"{before_nav}->{official_gets()}")

            settings = page.get_by_role("button", name="Template settings").first
            patches = lambda: sum(1 for c in api.calls if c[0] == "PATCH" and c[1].startswith("/api/templates/"))
            page.once("dialog", lambda d: d.dismiss())
            settings.click()
            page.get_by_role("button", name="UPDATE CANVAS").first.click()
            page.wait_for_timeout(500)
            cancelled = patches()
            page.once("dialog", lambda d: d.accept())
            settings.click()
            page.get_by_role("button", name="UPDATE CANVAS").first.click()
            page.wait_for_timeout(800)
            check("A4e Official UPDATE CANVAS: cancel sends 0 PATCH, confirm sends 1", cancelled == 0 and patches() == 1,
                  f"cancel={cancelled} confirm={patches()}")

        # A4d: a pending template is dropped on logout
        page.evaluate("window.history.pushState({}, '', '/templates'); dispatchEvent(new PopStateEvent('popstate'))")
        page.wait_for_timeout(500)
        pending_before = page.evaluate("""async () => {
            const m = await import('/src/platform/labBridge.ts');
            m.labBridge.push({id: 10, name: 'SIFT', workflow: {version: 1, nodes: [], edges: []}});
            return m.labBridge.peek() !== null;
        }""")
        page.get_by_label("เมนูบัญชี").locator("visible=true").first.click()
        page.get_by_text("ออกจากระบบ").locator("visible=true").first.click()
        page.wait_for_timeout(800)
        pending_after = page.evaluate("async () => (await import('/src/platform/labBridge.ts')).labBridge.peek()")
        check("A4d labBridge cleared on logout", pending_before and pending_after is None, str(pending_after))
        ctx.close()

        # ---- B7b: phone landscape ----
        def lab_metrics(width, height, touch):
            api = Api()
            options = {"viewport": {"width": width, "height": height}}
            if touch:
                options.update(has_touch=True, is_mobile=True)
            context = browser.new_context(**options)
            context.add_init_script(
                "try{localStorage.setItem('n2n_app_tabs'," + json.dumps(json.dumps(LAB_TABS)) +
                ");localStorage.setItem('n2n_active_tab_id','tab-1')"
                # Q201: the tabs belong to the signed-in user, or LabPage starts empty
                ";localStorage.setItem('n2n_tabs_owner'," + json.dumps(str(ADMIN["id"])) + ")}catch(e){}"
            )
            pg = context.new_page()
            pg.route("**/api/**", api.handle)
            pg.goto(f"{BASE}/lab")
            pg.wait_for_selector(".viper-app")
            pg.wait_for_timeout(500)
            metrics = pg.evaluate("""() => ({
                editor: document.querySelector('.viper-app').getBoundingClientRect().height,
                header: document.querySelector('.viper-lab-platform-header').getBoundingClientRect().height,
                overflow: document.documentElement.scrollWidth > window.innerWidth,
            })""")
            return context, pg, metrics

        ctx, page, m = lab_metrics(844, 390, True)
        menu = page.get_by_role("button", name="เมนูแพลตฟอร์ม (บัญชี หน้าอื่น ออกจากระบบ)")
        has_menu = menu.count() == 1
        check("B7b 844x390 touch: platform header hidden, editor taller", m["header"] == 0 and m["editor"] > 300,
              json.dumps(m))
        if has_menu:
            menu.click()
            page.wait_for_timeout(200)
            page.get_by_label("เมนูบัญชี").locator("visible=true").first.click()
            logout_visible = page.get_by_text("ออกจากระบบ").locator("visible=true").count() > 0
        else:
            logout_visible = False
        check("B7b menu button reveals account menu with log out", has_menu and logout_visible)
        ctx.close()
        for size in ((1440, 900, False), (375, 812, True)):
            ctx, page, m = lab_metrics(*size)
            check(f"B7b {size[0]}x{size[1]} header still shown, no menu button, no overflow",
                  m["header"] > 0 and not m["overflow"] and page.get_by_role("button", name="เมนูแพลตฟอร์ม (บัญชี หน้าอื่น ออกจากระบบ)").count() == 0,
                  json.dumps(m))
            ctx.close()

        browser.close()
    failed = [name for name, ok, _ in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} passed" + (f", skipped: {', '.join(skipped)}" if skipped else ""))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    run()
