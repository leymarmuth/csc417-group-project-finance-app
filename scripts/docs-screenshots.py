#!/usr/bin/env python3
"""
Feature walkthrough of the real Aurum APK on an Android emulator.

Drives the app through every feature with adb + uiautomator and saves a
screenshot (plus the UI hierarchy) at each step, for the project documentation.

Every scene is independent: a failing step is logged, a debug screenshot is
taken, and the next scene starts from a fresh relaunch (the session persists,
so a relaunch lands on Home).
"""
import json
import os
import re
import subprocess
import sys
import time
import traceback
import xml.etree.ElementTree as ET

PKG = "com.aurum.app"
OUT = sys.argv[1] if len(sys.argv) > 1 else "shots"
os.makedirs(f"{OUT}/ui", exist_ok=True)
os.makedirs(f"{OUT}/debug", exist_ok=True)
MANIFEST = []
LOGF = open(f"{OUT}/log.txt", "a", encoding="utf-8")
SCENE = {"name": "setup"}


class StepFail(Exception):
    pass


def log(*a):
    s = " ".join(str(x) for x in a)
    print(s, flush=True)
    LOGF.write(s + "\n")
    LOGF.flush()


def adb(*args, timeout=60, binary=False):
    try:
        r = subprocess.run(["adb", *args], capture_output=True, timeout=timeout)
        return r.stdout if binary else r.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        log("   adb timeout:", " ".join(args))
        return b"" if binary else ""


def screen_size():
    m = re.search(r"(\d+)x(\d+)", adb("shell", "wm", "size"))
    return (int(m.group(1)), int(m.group(2))) if m else (1080, 2400)


W, H = screen_size()
log(f"screen {W}x{H}")


def alive():
    return adb("shell", "pidof", PKG).strip() != ""


# ----------------------------------------------------------------------------- UI tree
def nodes():
    for _ in range(3):
        raw = adb("exec-out", "uiautomator", "dump", "/dev/tty", timeout=40)
        start, end = raw.find("<?xml"), raw.rfind("</hierarchy>")
        if start >= 0 and end > start:
            try:
                root = ET.fromstring(raw[start : end + len("</hierarchy>")])
                out = []
                for n in root.iter("node"):
                    b = re.findall(r"-?\d+", n.get("bounds", ""))
                    if len(b) != 4:
                        continue
                    x1, y1, x2, y2 = map(int, b)
                    if x2 <= x1 or y2 <= y1 or y2 <= 0 or y1 >= H:
                        continue
                    out.append(
                        {
                            "text": (n.get("text") or "").strip(),
                            "desc": (n.get("content-desc") or "").strip(),
                            "hint": (n.get("hint") or "").strip(),
                            "cls": n.get("class") or "",
                            "click": n.get("clickable") == "true",
                            "b": (x1, y1, x2, y2),
                            "cx": (x1 + x2) // 2,
                            "cy": (y1 + y2) // 2,
                        }
                    )
                return out
            except ET.ParseError:
                pass
        time.sleep(1)
    return []


def matches(n, label, exact):
    want = label.lower()
    vals = [n["text"].lower(), n["desc"].lower(), n["hint"].lower()]
    if exact:
        return want in vals
    return any(want in v for v in vals if v)


def find(label, exact=True, pick="first", ymin=0.0, ymax=1.0, tree=None):
    tree = tree if tree is not None else nodes()
    cands = [
        n
        for n in tree
        if matches(n, label, exact) and ymin * H <= n["cy"] <= ymax * H
    ]
    if not cands and exact:
        cands = [
            n
            for n in tree
            if matches(n, label, False) and ymin * H <= n["cy"] <= ymax * H
        ]
    if not cands:
        return None
    cands.sort(key=lambda n: n["cy"])
    return cands[-1] if pick == "last" else cands[0]


def tap_xy(x, y, wait=1.5):
    adb("shell", "input", "tap", str(int(x)), str(int(y)))
    time.sleep(wait)


def tap(label, exact=True, pick="first", scroll=None, timeout=18, wait=1.8,
        ymin=0.0, ymax=1.0, required=True):
    end = time.time() + timeout
    swipes = 0
    while time.time() < end:
        if not alive():
            raise StepFail(f"app is not running (looking for '{label}')")
        n = find(label, exact, pick, ymin, ymax)
        if n:
            tap_xy(n["cx"], n["cy"], wait)
            log(f"   tap '{label}'")
            return True
        if scroll and swipes < 7:
            swipe_content(0.35 if scroll == "down" else -0.35)
            swipes += 1
        else:
            time.sleep(1.5)
    if required:
        raise StepFail(f"could not find '{label}'")
    log(f"   (optional) '{label}' not found")
    return False


def wait_for(label, exact=True, timeout=25):
    end = time.time() + timeout
    while time.time() < end:
        if find(label, exact):
            return True
        time.sleep(1.5)
    return False


def tab(label):
    end = time.time() + 15
    while time.time() < end:
        tree = nodes()
        cands = [n for n in tree if n["desc"] == label and n["cy"] > 0.82 * H]
        if not cands:
            cands = [n for n in tree if n["text"] == label and n["cy"] > 0.85 * H]
        if cands:
            tap_xy(cands[0]["cx"], cands[0]["cy"], 2.5)
            log(f"   tab '{label}'")
            return
        time.sleep(1.5)
    raise StepFail(f"tab '{label}' not found")


def swipe_content(frac, x=None, duration=450):
    """Positive frac scrolls the content down (finger moves up)."""
    x = x or W // 2
    y1 = int(H * (0.72 if frac > 0 else 0.30))
    y2 = int(y1 - frac * H)
    adb("shell", "input", "swipe", str(x), str(y1), str(x), str(y2), str(duration))
    time.sleep(1.4)


def scroll_top():
    for _ in range(4):
        adb("shell", "input", "swipe", str(W // 2), str(int(H * 0.25)), str(W // 2),
            str(int(H * 0.85)), "180")
        time.sleep(0.4)
    time.sleep(1)


def type_text(s):
    safe = s.replace(" ", "%s").replace("&", "\\&").replace("'", "")
    adb("shell", "input", "text", safe)
    time.sleep(0.8)


def fill(placeholder, value, exact=True, pick="first", scroll=None):
    tap(placeholder, exact=exact, pick=pick, scroll=scroll, wait=1.0)
    type_text(value)


def hide_keyboard():
    """The emulator runs with a hardware keyboard, so no soft keyboard covers the UI.
    (Sending ESC/BACK would also dismiss the app's bottom sheets, which are Modals.)"""
    time.sleep(0.3)


def back():
    adb("shell", "input", "keyevent", "4")
    time.sleep(1.5)


def screencap(path):
    png = adb("exec-out", "screencap", "-p", binary=True, timeout=30)
    with open(path, "wb") as f:
        f.write(png)


def shot(name, caption, settle=1.2):
    time.sleep(settle)
    screencap(f"{OUT}/{name}.png")
    raw = adb("exec-out", "uiautomator", "dump", "/dev/tty", timeout=40)
    with open(f"{OUT}/ui/{name}.xml", "w", encoding="utf-8") as f:
        f.write(raw)
    MANIFEST.append({"file": f"{name}.png", "caption": caption, "scene": SCENE["name"]})
    json.dump(MANIFEST, open(f"{OUT}/manifest.json", "w"), indent=2)
    log(f"   📸 {name}  —  {caption}")


def launch():
    adb("shell", "monkey", "-p", PKG, "-c", "android.intent.category.LAUNCHER", "1")


def relaunch_home():
    for attempt in range(3):
        adb("shell", "am", "force-stop", PKG)
        time.sleep(2)
        launch()
        end = time.time() + 35
        while time.time() < end:
            tree = nodes()
            if any(n["desc"] == "Home" and n["cy"] > 0.82 * H for n in tree):
                time.sleep(3)
                return
            if not alive():
                time.sleep(2)
                if not alive():
                    log("   app not running after launch — retrying")
                    break
            time.sleep(2)
    raise StepFail("Home did not appear after relaunch")


def scene(name):
    def deco(fn):
        def run():
            SCENE["name"] = name
            log(f"\n=== SCENE {name}")
            try:
                fn()
                log(f"=== OK {name}")
                return True
            except Exception as e:  # noqa: BLE001
                log(f"!!! FAIL {name}: {e}")
                log(traceback.format_exc())
                screencap(f"{OUT}/debug/fail-{name}.png")
                raw = adb("exec-out", "uiautomator", "dump", "/dev/tty", timeout=40)
                open(f"{OUT}/debug/fail-{name}.xml", "w").write(raw)
                return False
        run.__name__ = name
        return run
    return deco


# ============================================================================== SCENES
@scene("onboarding")
def s_onboarding():
    launch()
    time.sleep(1.2)
    shot("a01-launch", "Launch screen — the Aurum launcher while settings, ledger and session load", settle=0)
    if not wait_for("Continue", timeout=40):
        raise StepFail("onboarding did not appear")
    shot("a02-onboarding-1", "Onboarding 1/3 — Clarity: every account in one calm view")
    tap("Continue")
    shot("a03-onboarding-2", "Onboarding 2/3 — Intention: budgets that behave like guides")
    tap("Continue")
    shot("a04-onboarding-3", "Onboarding 3/3 — Momentum: savings goals you can feel")


@scene("signup")
def s_signup():
    tap("Create your account")
    shot("b01-signup", "Sign up — create an account (full name, email, password)")
    tap("Create account", pick="last", scroll="down")
    shot("b02-signup-validation", "Form validation — inline errors before anything is saved")
    scroll_top()
    fill("Brian Kiptoo", "Wanjiku Achieng")
    fill("you@student.mu.ac.ke", "wanjiku@student.mu.ac.ke")
    fill("At least 8 characters", "Campus2026")
    hide_keyboard()
    shot("b03-signup-filled", "Sign up form filled in, with the password-strength indicator")
    tap("I agree", exact=False, scroll="down", required=False)
    shot("b04-signup-terms", "Terms accepted — ready to create the account")
    tap("Create account", pick="last", scroll="down", wait=1.0)
    shot("b05-signup-creating", "Account being created", settle=0.2)
    if not wait_for("Home", timeout=30):
        raise StepFail("did not reach Home after sign up")
    time.sleep(3)
    shot("b06-home-new-user", "New user lands on Home, greeted by name")


@scene("signout_profile")
def s_signout():
    tab("Profile")
    shot("b07-profile-new-user", "Profile of the newly created user")
    tap("Sign out", pick="last", scroll="down")
    if not wait_for("Sign in to Aurum.", timeout=20) and not wait_for("Continue", timeout=5):
        raise StepFail("not signed out")


@scene("signin")
def s_signin():
    if find("I already have an account"):
        tap("I already have an account")
    if not find("Sign in to Aurum."):
        tap("Sign in", exact=True, required=False)
    shot("c01-signin", "Sign in screen")
    tap("Sign in", pick="last", ymin=0.35)
    shot("c02-signin-validation", "Sign in validation — empty fields are rejected with clear messages")
    tap("Forgot password?")
    shot("c03-forgot-password", "Password recovery screen")
    fill("you@student.mu.ac.ke", "brian@aurum.app")
    hide_keyboard()
    tap("Send reset link")
    time.sleep(2)
    shot("c04-forgot-password-sent", "Recovery link confirmation")
    tap("Back to sign in", required=False) or back()
    tap("Google", required=False)
    shot("c05-social-toast", "Apple / Google buttons explain that this build uses email + password", settle=0.5)
    tap("Use the demo account", scroll="down")
    shot("c06-signin-demo-filled", "One tap fills in the demo account credentials", settle=0.3)
    scroll_top()
    tap("Show password", required=False)
    shot("c07-signin-show-password", "Show / hide password toggle")
    tap("Sign in", pick="last", ymin=0.35)
    if not wait_for("Home", timeout=30):
        raise StepFail("did not reach Home after sign in")


@scene("home")
def s_home():
    time.sleep(4)
    shot("d01-home", "Home — greeting, total balance, income vs spending, and the account strip")
    swipe_content(0.38)
    shot("d02-home-spending", "Home — monthly spending with an area chart and month switcher")
    swipe_content(0.38)
    shot("d03-home-budgets", "Home — budget progress rings and recent activity")
    swipe_content(0.38)
    shot("d04-home-goals", "Home — recent activity and active savings goals")
    scroll_top()
    tap("Hide balances")
    shot("d05-home-hidden", "Privacy mode — one tap masks every amount in the app")
    tap("Show balances")
    adb("shell", "input", "swipe", str(int(W * 0.85)), str(int(H * 0.45)), str(int(W * 0.15)),
        str(int(H * 0.45)), "500")
    time.sleep(1.5)
    shot("d06-home-accounts-strip", "Account strip — M-Pesa, bank, Sacco, card, cash and money-market balances")


@scene("activity")
def s_activity():
    relaunch_home()
    tab("Activity")
    shot("e01-activity", "Activity — the full ledger grouped by day, with In / Out / Net totals")
    fill("Search merchant, note or category", "matatu")
    hide_keyboard()
    shot("e02-activity-search", "Live search across merchant, note and category ('matatu')")
    tap("Clear search", required=False)
    tap("Filters")
    shot("e03-filter-sheet", "Filter sheet — direction, period, categories and accounts")
    tap("Income")
    shot("e04-filter-income", "Filter: income only selected")
    tap("Apply filters", scroll="down")
    shot("e05-activity-filtered", "Filtered ledger — income only, with the active-filter badge")
    tap("Filters")
    tap("Reset", scroll="down")
    time.sleep(1)
    if find("Apply filters"):
        tap("Apply filters", scroll="down")


@scene("add_transaction")
def s_add_tx():
    relaunch_home()
    tab("Activity")
    tap("New", pick="last")
    shot("f01-new-transaction", "New transaction — expense / income switch and amount keypad entry")
    fill("0.00", "350")
    hide_keyboard()
    tap("Matatu & Boda", required=False)
    fill("Where did it happen?", "Matatu to Kesses")
    fill("Optional context", "Morning lecture", scroll="down")
    hide_keyboard()
    scroll_top()
    shot("f02-new-transaction-filled", "Transaction filled in — KSh 350, category Matatu & Boda")
    swipe_content(0.4)
    shot("f03-new-transaction-details", "Details — merchant, note, account and date")
    tap("Record transaction", scroll="down", wait=0.6)
    shot("f04-transaction-recorded", "Saved — toast confirmation and the ledger updates instantly", settle=0.3)
    time.sleep(3)
    tap("Matatu to Kesses", scroll="down")
    shot("f05-edit-transaction", "Edit transaction — every field can be changed")
    tap("Delete", pick="first")
    shot("f06-delete-confirm", "Delete confirmation — the amount returns to the account balance")
    tap("Delete", pick="last")
    shot("f07-deleted-undo", "Deleted — with an Undo action in the toast", settle=0.3)
    tap("Undo", required=False, timeout=5)
    time.sleep(2)
    shot("f08-undo-restored", "Undo restores the transaction and the balance")


@scene("swipe_delete")
def s_swipe():
    relaunch_home()
    tab("Activity")
    row = None
    for _ in range(4):
        row = find("Matatu to Kesses")
        if row:
            break
        swipe_content(0.3)
    if not row:
        raise StepFail("row not found")
    y = row["cy"]
    p = subprocess.Popen(["adb", "shell", "input", "swipe", str(int(W * 0.85)), str(y),
                          str(int(W * 0.50)), str(y), "2600"])
    time.sleep(1.9)
    screencap(f"{OUT}/f09-swipe-to-delete.png")
    MANIFEST.append({"file": "f09-swipe-to-delete.png",
                     "caption": "Swipe a row left to reveal Delete", "scene": SCENE["name"]})
    log("   📸 f09-swipe-to-delete")
    p.wait()
    shot("f10-swipe-deleted", "A long swipe deletes it — Undo is one tap away", settle=0.3)
    tap("Undo", required=False, timeout=5)


@scene("income")
def s_income():
    relaunch_home()
    tap("New", pick="last")
    tap("Income")
    fill("0.00", "2500")
    hide_keyboard()
    shot("f11-new-income", "Recording income — categories switch to income sources (HELB, upkeep, freelance)")
    back()
    time.sleep(1)


@scene("insights")
def s_insights():
    relaunch_home()
    tab("Insights")
    time.sleep(2)
    shot("g01-insights", "Insights — category breakdown donut, daily average and month-end projection")
    tap("Trend")
    time.sleep(2)
    shot("g02-insights-trend", "Insights — six-month income vs spend trend (paired bars)")
    swipe_content(0.4)
    shot("g03-insights-by-category", "By category — share of spending per category")
    swipe_content(0.4)
    shot("g04-insights-budgets", "Budgets — progress per category for the month")
    swipe_content(0.4)
    shot("g05-insights-worth-knowing", "Worth knowing — automatic insights (top category, largest expense, savings)")
    scroll_top()
    tap("Previous month")
    time.sleep(2)
    shot("g06-insights-previous-month", "Month switcher — the same analysis for the previous month")


@scene("budgets")
def s_budgets():
    relaunch_home()
    tab("Insights")
    tap("Add budget", scroll="down")
    shot("g07-new-budget", "New budget sheet — monthly limit and category")
    fill("0", "1500")
    hide_keyboard()
    shot("g08-new-budget-filled", "Budget limit entered")
    tap("Close", required=False) or back()
    time.sleep(1)
    tap("Edit ", exact=False, scroll="down")
    shot("g09-edit-budget", "Edit budget — change the limit or remove the budget")
    tap("Close", required=False) or back()


@scene("goals")
def s_goals():
    relaunch_home()
    tab("Goals")
    time.sleep(2)
    shot("h01-goals", "Goals — total saved, progress rings and deadlines")
    tap("Add funds")
    shot("h02-add-funds", "Add funds sheet — quick amounts or a custom amount")
    fill("0.00", "500")
    hide_keyboard()
    shot("h03-add-funds-filled", "Contribution of KSh 500 entered")
    tap("Add to goal", wait=0.5)
    shot("h04-funds-added", "Contribution saved — the goal progress moves", settle=0.3)
    time.sleep(2)
    swipe_content(0.45)
    shot("h05-goals-achieved", "Achieved goals are kept in their own section")


@scene("goal_editor")
def s_goal_editor():
    relaunch_home()
    tab("Goals")
    tap("New goal")
    shot("h06-new-goal", "New goal — name, target, amount saved and deadline")
    fill("e.g. Japan, spring", "New phone")
    fill("0", "25000", pick="first")
    hide_keyboard()
    tap("6 months", required=False)
    shot("h07-new-goal-filled", "Goal filled in — KSh 25,000 in 6 months")
    swipe_content(0.45)
    shot("h08-goal-icon-colour", "Pick an icon and a colour for the goal")
    tap("Create goal", scroll="down", wait=0.5)
    shot("h09-goal-created", "Goal created", settle=0.3)
    time.sleep(2)
    tap("Laptop for final year", scroll="down")
    shot("h10-edit-goal", "Edit goal — update, archive or delete")


@scene("accounts")
def s_accounts():
    relaunch_home()
    tab("Profile")
    tap("Accounts")
    shot("i01-accounts", "Accounts — net balance across M-Pesa, bank, Sacco, card, cash and money market")
    tap("Add account")
    shot("i02-new-account", "New account — name, institution, type, balance and colour")
    fill("Everyday", "Airtel Money")
    fill("Equity Bank Kenya", "Airtel Kenya")
    hide_keyboard()
    tap("Cash", required=False)
    fill("0.00", "1500", scroll="down")
    hide_keyboard()
    shot("i03-new-account-filled", "Account details entered")
    tap("Add account", pick="last", scroll="down", wait=0.5)
    shot("i04-account-added", "Account added — it appears in the list and the totals", settle=0.3)
    time.sleep(2)
    tap("Equity Bank")
    shot("i05-edit-account", "Edit account")
    tap("Delete account", scroll="down")
    shot("i06-delete-account-confirm", "Delete account — guarded by a confirmation")
    tap("Delete account", pick="last", wait=0.5)
    shot("i07-delete-account-blocked", "Integrity rule — an account that has transactions cannot be deleted", settle=0.2)


@scene("categories")
def s_categories():
    relaunch_home()
    tab("Profile")
    tap("Categories")
    shot("j01-categories", "Categories — expense and income categories with icons and colours")
    tap("New category")
    shot("j02-new-category", "New category sheet — name, icon, colour and kind")
    fill("Category name", "Gym and Fitness")
    hide_keyboard()
    shot("j03-new-category-filled", "New category filled in")
    tap("Create category", scroll="down", wait=0.5)
    shot("j04-category-created", "Category created", settle=0.3)
    time.sleep(2)
    tap("Income", pick="first")
    shot("j05-categories-income", "Income categories — HELB & upkeep, freelance gigs, Sacco interest")


@scene("profile")
def s_profile():
    relaunch_home()
    tab("Profile")
    time.sleep(1)
    shot("k01-profile", "Profile — net worth, entry count, and links to accounts, categories and goals")
    swipe_content(0.45)
    shot("k02-profile-preferences", "Profile — preferences, security, about this project and sign out")
    tap("About this project")
    shot("k03-about-project", "About this project — CSC 417 course details inside the app")
    swipe_content(0.4)
    shot("k04-about-project-2", "About this project — features delivered and technology used")


@scene("settings")
def s_settings():
    relaunch_home()
    tab("Profile")
    tap("Settings", scroll="down")
    shot("l01-settings", "Settings — theme, currency, hide balances, haptics and weekly digest")
    tap("Currency")
    shot("l02-currency", "Currency — KSh by default, seven other currencies selectable")
    tap("Close", required=False) or back()
    time.sleep(1)
    swipe_content(0.4)
    shot("l03-settings-security-data", "Settings — security, data and course project sections")
    tap("Reset demo data", scroll="down")
    shot("l04-reset-confirm", "Reset demo data — confirmation before the sample ledger is restored")
    tap("Cancel", pick="last")
    swipe_content(0.4)
    shot("l05-settings-bottom", "Settings — course unit, tech stack and sign out")
    if tap("Sign out", pick="last", scroll="down", required=False):
        shot("l06-signout-confirm", "Sign out confirmation — data stays on the device")
        tap("Cancel", pick="last", required=False)
    scroll_top()
    tap("Change password", scroll="down")
    shot("l07-change-password", "Security — change password with strength rules")
    fill("Current password", "Aurum2026!", exact=False)
    hide_keyboard()
    shot("l08-change-password-typing", "Change password form in use")


@scene("light_theme")
def s_light():
    relaunch_home()
    tab("Profile")
    tap("Settings", scroll="down")
    tap("Light")
    time.sleep(2)
    shot("m01-settings-light", "Light theme — switched instantly from Settings")
    relaunch_home()
    shot("m02-home-light", "Home in the light theme")
    tab("Activity")
    shot("m03-activity-light", "Activity in the light theme")
    tab("Insights")
    time.sleep(2)
    shot("m04-insights-light", "Insights in the light theme")
    tab("Goals")
    shot("m05-goals-light", "Goals in the light theme")
    tab("Profile")
    shot("m06-profile-light", "Profile in the light theme")
    tap("Settings", scroll="down")
    tap("Dark")
    time.sleep(1)


SCENES = [s_onboarding, s_signup, s_signout, s_signin, s_home, s_activity, s_add_tx,
          s_swipe, s_income, s_insights, s_budgets, s_goals, s_goal_editor, s_accounts,
          s_categories, s_profile, s_settings, s_light]

results = {}
for sc in SCENES:
    ok = sc()
    results[sc.__name__] = ok
    if not ok and sc.__name__ in ("signup", "signout_profile"):
        # Make sure we still end up signed in for the rest of the walkthrough.
        adb("shell", "am", "force-stop", PKG)
        launch()
        time.sleep(8)

log("\n=== SUMMARY")
for k, v in results.items():
    log(f"{'OK  ' if v else 'FAIL'} {k}")
log(f"{len(MANIFEST)} screenshots")
json.dump({"results": results, "shots": MANIFEST}, open(f"{OUT}/summary.json", "w"), indent=2)
