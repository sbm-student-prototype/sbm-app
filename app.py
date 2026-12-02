"""Smart Baby Monitor - student prototype, stage 1 (not a medical device).

Stage 1 is the app shell: local account, child profiles, camera connection,
uploads and navigation. The monitoring AI (person/movement detection, cry
detection, event log, Ask search) is NOT in this stage.
"""
import base64
import hashlib
import html as _h
import hmac
import json
import os
import re
import secrets
import shutil
import stat
import time
from datetime import datetime, timedelta
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).parent
DATA = Path(os.environ.get("SBM_DATA", ROOT / "data"))
ICONS = ROOT / "assets" / "icons"
NAVY, PINK = "#3C5A78", "#B5557C"
VIDEO_TYPES = ["mp4", "mov", "m4v", "webm"]

BTN_CSS = ('<style>[data-testid="stBaseButton-primary"],[data-testid="stBaseButton-secondary"]'
           '{min-height:2.3rem;padding:.3rem .9rem}[data-testid="stBaseButton-primary"] p,'
           '[data-testid="stBaseButton-secondary"] p{font-size:13.5px}'
           # day arrows: same height as the Today pill beside them, and clearly faded when disabled
           # the two day arrows and the Today pill are one set: same height, border, radius, type
           '[class*="st-key-dn_prev"] button,[class*="st-key-dn_next"] button,[class*="st-key-daynav"] .daypill'
           '{height:40px!important;min-height:40px!important;border:1px solid #DCE1E8!important;border-radius:10px!important;'
           'background:#fff!important;box-shadow:none!important;font-size:13px!important;font-weight:650!important;'
           'color:#3C4655!important;padding:0 12px!important}'
           '[class*="st-key-dn_prev"] button,[class*="st-key-dn_next"] button{min-width:38px!important;font-size:15px!important;line-height:1}'
           '[class*="st-key-daynav"]{align-items:center!important}'
           # buttons everywhere sit together on the right, each only as wide as its own text
           '[data-testid="stButton"],[data-testid="stFormSubmitButton"]{display:flex!important;justify-content:flex-end!important}'
           '[data-testid="stButton"]>button,[data-testid="stFormSubmitButton"]>button{width:auto!important;min-width:0!important}'
           '[data-testid="stButton"]>button p,[data-testid="stFormSubmitButton"]>button p{white-space:nowrap!important}'
           # wizard Back/Cancel: pinned to the content's left edge, same spot on every step
           '.st-key-pf_back [data-testid="stButton"],.st-key-cam_back [data-testid="stButton"],.st-key-ac_back [data-testid="stButton"],.st-key-ac_cancel [data-testid="stButton"]{justify-content:flex-start!important}'
           # popovers mount outside stApp, so the app's direction:ltr misses them; on an
           # RTL phone that right-aligns and staggers every row inside
           '[data-testid="stPopoverBody"]{direction:ltr!important;text-align:left!important}'
           '[data-testid="stPopoverBody"] [data-testid="stButton"]{display:block!important}'
           '[data-testid="stPopoverBody"] [data-testid="stButton"]>button{width:100%!important;justify-content:flex-start!important;text-align:left!important}'
           # Streamlit centers the label inside the button's inner div; on an RTL
           # document that reads as right-aligned, so pin the inner div left too
           '[data-testid="stPopoverBody"] [data-testid="stButton"]>button>div{justify-content:flex-start!important;width:100%!important}'
           '[data-testid="stPopoverBody"] [data-testid="stButton"]>button p{text-align:left!important;margin:0!important}'
           # the shared header spans the full content width and its icons never wrap;
           # Streamlit clamps the bar with max-width:100%, which cancelled the
           # negative-margin full bleed and left dead space on the right
           '[class*="st-key-tbwrap"]{width:auto!important;max-width:none!important}'
           '[class*="st-key-tb_icons"]{flex-wrap:nowrap!important}'
           # choice cards (boy/girl, camera source) are full-width cards, not text-sized buttons
           '[class*="st-key-pick_"] [data-testid="stButton"]>button,[class*="st-key-src_"] [data-testid="stButton"]>button{width:100%!important}'
           # the Add-child dialog source list: same full-width stacked cards (keys are ac_src_*)
           '[class*="st-key-ac_src_"] [data-testid="stButton"]{display:block!important}'
           '[class*="st-key-ac_src_"] [data-testid="stButton"]>button{width:100%!important;justify-content:flex-start!important;text-align:left!important}'
           # Uploads rows: the transparent button covers its whole row, so tapping a row picks the clip
           # (!important on position: Streamlit's emotion styles win equal-specificity ties)
           '[class*="st-key-upsel_"],[class*="st-key-recsel_"]{position:relative!important;margin:0 -18px!important}'
           # size the element container too: it is the containing block for the button wrapper
           '[class*="st-key-upselbtn_"],[class*="st-key-recselbtn_"]{position:absolute!important;top:0!important;left:0!important;right:0!important;bottom:0!important;width:100%!important;height:100%!important;z-index:2;margin:0!important}'
           # row delete: red trash icon on a padded light-red chip, right of the
           # badges, vertically centered, above the tap overlay; the row HTML
           # reserves its space
           '[class*="st-key-updel_"]{position:absolute!important;right:18px!important;left:auto!important;top:50%!important;transform:translateY(-50%)!important;z-index:3!important;width:auto!important;height:auto!important;margin:0!important}'
           '[class*="st-key-updel_"] [data-testid="stButton"]>button{width:34px!important;height:34px!important;min-height:34px!important;padding:0!important;border:none!important;background:#FDECEA!important;color:#C0392B!important;border-radius:10px!important;font-size:17px!important}'
           '[class*="st-key-updel_"] [data-testid="stButton"]>button:hover{background:#F8D7D3!important;color:#A93226!important}'
           '[class*="st-key-upsel_"] [data-testid="stButton"],[class*="st-key-recsel_"] [data-testid="stButton"]'
           '{position:absolute!important;top:0!important;left:0!important;right:0!important;bottom:0!important;'
           'width:100%!important;height:100%!important;z-index:2;display:block!important}'
           '[class*="st-key-upsel_"] [data-testid="stButton"]>button,[class*="st-key-recsel_"] [data-testid="stButton"]>button'
           '{width:100%!important;height:100%!important;min-height:0!important;opacity:0!important;cursor:pointer!important;padding:0!important}'
           '[data-testid="stFormSubmitButton"]{width:100%!important}'
           # the sidebar keeps its full-width, left-aligned nav rows
           '[data-testid=stSidebar] [data-testid="stButton"]{display:block!important}'
           '[data-testid=stSidebar] [data-testid="stButton"]>button{width:100%!important;justify-content:flex-start!important}'
           '[class*="st-key-dn_prev"] button:disabled,[class*="st-key-dn_next"] button:disabled'
           '{opacity:1!important;background:#EDF0F4!important;border-color:#DFE4EB!important;color:#98A2B3!important}'
           '[class*="st-key-dn_prev"] button:disabled p,[class*="st-key-dn_next"] button:disabled p'
           '{color:#98A2B3!important}'
           # suggestion chips: each sized to its own full text, side by side, wrapping from the left
           '[class*="st-key-ask_sug"]{width:100%!important;display:flex!important;flex-direction:row!important;'
           'flex-wrap:wrap!important;gap:8px!important;justify-content:flex-start!important;align-items:center!important}'
           '[class*="st-key-ask_sug"]>[data-testid="stElementContainer"]'
           '{width:auto!important;flex:0 0 auto!important;min-width:0!important;max-width:100%!important}'
           '[class*="st-key-ask_sug"] button{white-space:nowrap!important;width:auto!important}'
           '[class*="st-key-ask_sug"] button p{white-space:nowrap!important}'
           # clip names stay on one line like every other row, instead of wrapping mid-name
           '.uprow .nm,.tlrow .nm{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}'
           # the Uploaded tab in the Attach dialog carries the app's primary colour
           '[role="tablist"] [role="tab"]:last-child p{color:#3C5A78!important;font-weight:700!important}'
           # dialog clip rows read like every other list row: name left, not centred
           '[data-testid="stDialog"] [data-testid="stBaseButton-secondary"]'
           '{justify-content:flex-start!important;padding-left:14px!important;padding-right:14px!important}'
           '[data-testid="stDialog"] [data-testid="stBaseButton-secondary"]>div'
           '{justify-content:flex-start!important;width:100%!important}'
           '[data-testid="stDialog"] [data-testid="stBaseButton-secondary"]>div>span'
           '{justify-content:flex-start!important;width:100%!important;text-align:left!important}'
           '[data-testid="stDialog"] [data-testid="stBaseButton-secondary"] p'
           '{text-align:left!important;width:100%!important}'
           '</style>')
st.set_page_config(page_title="Smart Baby Monitor", page_icon=str(ROOT / "assets" / "logo.png"), layout="wide")

# one shared stylesheet for every page: buttons, day arrows, suggestion chips, clip rows
st.markdown(BTN_CSS, unsafe_allow_html=True)


# ---------------------------------------------------------------- storage
def _users_path() -> Path:
    DATA.mkdir(parents=True, exist_ok=True)
    return DATA / "users.json"


def load_users() -> dict:
    p = _users_path()
    return json.loads(p.read_text("utf-8")) if p.exists() else {}


def save_users(users: dict) -> None:
    _users_path().write_text(json.dumps(users, indent=2), "utf-8")


def hash_pw(password: str, salt: bytes) -> str:
    # scrypt from the standard library: salted, slow, no extra install.
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32).hex()


def create_user(name: str, email: str, password: str, relation: str = "") -> str | None:
    users = load_users()
    email = email.strip().lower()
    if email in users:
        return "This email already has an account."
    salt = secrets.token_bytes(16)
    users[email] = {"name": name.strip(), "salt": salt.hex(), "hash": hash_pw(password, salt),
                    "children": [], "relation": relation, "members": [], "prefs": {},
                    "created": datetime.now().isoformat(timespec="seconds")}
    save_users(users)
    return None


def check_login(email: str, password: str) -> bool:
    u = load_users().get(email.strip().lower())
    if not u:
        hash_pw(password, b"x" * 16)  # keep timing similar
        return False
    return hmac.compare_digest(hash_pw(password, bytes.fromhex(u["salt"])), u["hash"])


def user() -> dict:
    return load_users()[st.session_state.email]


def save_user(u: dict) -> None:
    users = load_users()
    users[st.session_state.email] = u
    save_users(users)


def child_dir(child_id: str) -> Path:
    d = DATA / "uploads" / child_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def list_uploads(child_id: str) -> list[dict]:
    d = child_dir(child_id)
    meta_p = d / "meta.json"
    meta = json.loads(meta_p.read_text("utf-8")) if meta_p.exists() else {}
    out = []
    for p in sorted(d.glob("*"), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.name == "meta.json" or p.suffix.lower().lstrip(".") not in VIDEO_TYPES:
            continue
        m = meta.get(p.name, {})
        out.append({"path": p, "name": p.name, "size": p.stat().st_size, "sha": m.get("sha"),
                    "uploaded": m.get("uploaded", datetime.fromtimestamp(p.stat().st_mtime).isoformat(timespec="seconds"))})
    return out


def save_upload(child_id: str, name: str, data: bytes) -> str:
    d = child_dir(child_id)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    dest = d / safe
    n = 1
    while dest.exists():
        dest = d / f"{dest.stem}_{n}{dest.suffix}"
        n += 1
    dest.write_bytes(data)
    os.chmod(dest, stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)  # originals are read-only
    meta_p = d / "meta.json"
    meta = json.loads(meta_p.read_text("utf-8")) if meta_p.exists() else {}
    meta[dest.name] = {"sha": sha256(dest), "uploaded": datetime.now().isoformat(timespec="seconds")}
    meta_p.write_text(json.dumps(meta, indent=2), "utf-8")
    return dest.name


def delete_upload(child_id: str, name: str) -> None:
    """Remove a clip, its metadata, analysis and poster. Only files under the
    child's own folder can be touched."""
    d = child_dir(child_id)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)
    target = (d / safe).resolve()
    if target.parent == d.resolve() and target.exists():
        target.chmod(0o644)
        target.unlink()
    meta_p = d / "meta.json"
    if meta_p.exists():
        meta = json.loads(meta_p.read_text("utf-8"))
        meta.pop(safe, None)
        meta_p.write_text(json.dumps(meta, indent=2), "utf-8")
    ana_p = d / "analysis.json"
    if ana_p.exists():
        ana = json.loads(ana_p.read_text("utf-8"))
        ana.pop(safe, None)
        ana_p.write_text(json.dumps(ana, indent=2), "utf-8")
    snaps = d / "snaps"
    if snaps.exists():
        for f in snaps.glob("*"):
            if safe.split(".")[0] in f.name:
                f.unlink()


def load_analysis(child_id: str) -> dict:
    p = child_dir(child_id) / "analysis.json"
    return json.loads(p.read_text("utf-8")) if p.exists() else {}


def save_analysis(child_id: str, name: str, result: dict) -> None:
    d = child_dir(child_id)
    a = load_analysis(child_id)
    a[name] = result
    (d / "analysis.json").write_text(json.dumps(a, indent=2), "utf-8")


def analyze_new_upload(child_id: str, name: str) -> dict | None:
    try:
        import analyze as _az
    except Exception:
        return None
    d = child_dir(child_id)
    res = _az.analyze_clip(d / name, d / "snaps")
    save_analysis(child_id, name, res)
    return res


def play_path(child_id: str, name: str, original) -> str:
    """Annotated copy when analysis produced one (boxes + event banners), else the original."""
    an = (load_analysis(child_id) or {}).get(name) or {}
    ann = an.get("annotated")
    if ann:
        p = child_dir(child_id) / "renders" / ann
        if p.exists():
            return str(p)
    return str(original)


def poster_b64(child_id: str, u: dict) -> str | None:
    """First real frame of a clip as a small JPEG data URI, cached next to the clip."""
    import base64
    d = child_dir(child_id)
    pd = d / "posters"
    pp = pd / (re.sub(r"[^A-Za-z0-9._-]", "_", u["name"]) + ".jpg")
    if not pp.exists():
        try:
            import cv2
            pd.mkdir(exist_ok=True)
            cap = cv2.VideoCapture(str(u["path"]))
            fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
            n = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
            cap.set(cv2.CAP_PROP_POS_FRAMES, int(min(n * 0.1, fps)))  # 1s in: first frames are often black
            ok, fr = cap.read()
            if not ok:
                cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                ok, fr = cap.read()
            cap.release()
            if not ok:
                return None
            h, w = fr.shape[:2]
            fr = cv2.resize(fr, (160, max(1, int(h * 160 / w))))
            cv2.imwrite(str(pp), fr, [cv2.IMWRITE_JPEG_QUALITY, 72])
        except Exception:
            return None
    return "data:image/jpeg;base64," + base64.b64encode(pp.read_bytes()).decode()


def fmt_t(sec) -> str:
    sec = float(sec or 0)
    m, s = int(sec // 60), int(round(sec % 60))
    if s == 60:
        m, s = m + 1, 0
    return f"{m:02d}:{s:02d}"


def parse_t(text: str) -> float | None:
    m = re.match(r"^\s*(?:(\d+):)?([0-5]?\d(?:\.\d+)?)\s*$", text or "")
    if not m:
        return None
    return (int(m.group(1)) * 60 if m.group(1) else 0) + float(m.group(2))


# one place that names every event type the analysers can produce
EVENT_LABEL = {
    "cry": "Cry",
    "movement": "Movement",
    "stood_up": "Stood up",
    "near_edge": "Near the edge",
    "left_crib": "Left the crib",
    "danger": "Danger: stood up near the edge",
    "fell": "Fell",
}
EVENT_PHRASE = {
    "cry": "crying",
    "movement": "movement",
    "stood_up": "the child standing up",
    "near_edge": "the child near the edge",
    "left_crib": "the child leaving the crib",
    "danger": "the child standing up near the edge",
    "fell": "the child falling",
}


def ev_label(t: str) -> str:
    return EVENT_LABEL.get(t, str(t).replace("_", " ").capitalize())


def ev_kind(t: str) -> str:
    return "cry" if t in ("cry", "fell", "danger") else "warn"


def ev_phrase(t: str) -> str:
    return EVENT_PHRASE.get(t, ev_label(t).lower())


@st.dialog("Correct event")
def edit_event_dialog(child_id: str, ev: dict) -> None:
    st.caption(f"{ev['file']} · the clip itself is never changed, only the events read from it.")
    opts = list(EVENT_LABEL.values())
    typ = st.selectbox("Event type", opts, index=opts.index(ev_label(ev["type"])) if ev_label(ev["type"]) in opts else 0, key="ee_typ")
    s_in = st.text_input("Starts at (mm:ss)", value=fmt_t(ev["start"]), key="ee_s")
    e_in = st.text_input("Ends at (mm:ss)", value=fmt_t(ev["end"]), key="ee_e")
    c1, c2 = st.columns(2)
    if c1.button("Save correction", type="primary", use_container_width=True, key="ee_save"):
        sv, evv = parse_t(s_in), parse_t(e_in)
        if sv is None or evv is None or evv <= sv:
            st.error("Check the times: end must be after start, both as mm:ss.")
            return
        ans = load_analysis(child_id)
        for e0 in ans.get(ev["file"], {}).get("events", []):
            if e0["start"] == ev["start"] and e0["end"] == ev["end"] and e0["type"] == ev["type"]:
                key_of = {v: k for k, v in EVENT_LABEL.items()}
                e0.update({"type": key_of.get(typ, "cry"), "start": sv, "end": evv, "corrected": True})
                break
        save_analysis(child_id, ev["file"], ans[ev["file"]])
        st.session_state.rec_edit = None
        st.session_state.rec_edit_nonce = st.session_state.get("rec_edit_nonce", 0) + 1
        st.rerun()
    if c2.button("Delete event", use_container_width=True, key="ee_del"):
        ans = load_analysis(child_id)
        evs = ans.get(ev["file"], {}).get("events", [])
        ans[ev["file"]]["events"] = [e0 for e0 in evs if not (e0["start"] == ev["start"] and e0["end"] == ev["end"] and e0["type"] == ev["type"])]
        save_analysis(child_id, ev["file"], ans[ev["file"]])
        st.session_state.rec_edit = None
        st.session_state.rec_edit_nonce = st.session_state.get("rec_edit_nonce", 0) + 1
        st.rerun()


def clip_events(child_id: str, only: str | None = None) -> list:
    ans = load_analysis(child_id)
    out = []
    for name, an in ans.items():
        if only and name != only:
            continue
        for e in an.get("events", []):
            out.append({**e, "file": name})
    return sorted(out, key=lambda e: (e["file"], e["start"]))


def answer_question(q: str, child_id: str, attach: str | None) -> dict:
    ql = q.lower()
    real_files = {u["name"] for u in list_uploads(child_id)}
    if attach and attach not in real_files:
        return {"text": f"\"{attach}\" is demo material, not an uploaded clip, so there is no analysis on it. Upload it in Uploads and it can be read.", "chips": []}
    evs = clip_events(child_id, attach)
    if attach and not evs:
        an = load_analysis(child_id).get(attach)
        if an is None:
            return {"text": f"{attach} has not been analysed yet.", "chips": []}
        return {"text": f"{attach} was analysed ({fmt_t(an.get('duration') or 0)}) and no events were found in it.", "chips": []}
    if not evs:
        return {"text": "There are no analysed clips yet. Upload a clip in Uploads (or attach one here) and its events can be searched.", "chips": []}
    cry = [e for e in evs if e["type"] == "cry"]
    mov = [e for e in evs if e["type"] == "movement"]
    child = [e for e in evs if e["type"] in ("stood_up", "near_edge", "left_crib", "danger", "fell")]

    def chips(sel):
        return [{"label": f"{fmt_t(e['start'])} to {fmt_t(e['end'])}", "file": e["file"], "start": e["start"]} for e in sel]

    mt = re.search(r"(\d{1,2}):(\d{2})", ql)
    if mt and ("at" in ql or "happen" in ql or "around" in ql):
        t = int(mt.group(1)) * 60 + int(mt.group(2))
        hits = [e for e in evs if e["start"] - 1 <= t <= e["end"] + 1]
        if hits:
            kinds = " and ".join(sorted({ev_phrase(e["type"]) for e in hits}))
            return {"text": f"At {fmt_t(t)} there was {kinds}.", "chips": chips(hits)}
        near = min(evs, key=lambda e: min(abs(e["start"] - t), abs(e["end"] - t)))
        return {"text": f"Nothing was detected at {fmt_t(t)}. The nearest event is {ev_phrase(near['type'])} at {fmt_t(near['start'])} in {near['file']}.", "chips": chips([near])}
    if "cry" in ql or "cried" in ql or "crying" in ql:
        if not cry:
            return {"text": "No crying was detected" + (f" in {attach}." if attach else " in any analysed clip."), "chips": []}
        noun = "once" if len(cry) == 1 else f"{len(cry)} times"
        files = {e["file"] for e in cry}
        where = f" in {attach}" if attach else (f" in {next(iter(files))}" if len(files) == 1 else "")
        return {"text": f"Crying detected {noun}{where}. Tap a time to play that part.", "chips": chips(cry)}
    said = {"cry": "Crying was detected", "movement": "Movement was detected",
            "stood_up": "Standing up was detected", "near_edge": "The child was near the edge",
            "left_crib": "The child left the crib",
            "danger": "Danger: the child stood up near the edge", "fell": "The child fell"}

    def only(kind: str, none_text: str) -> dict:
        sel = [e for e in evs if e["type"] == kind]
        if not sel:
            return {"text": none_text + (f" in {attach}." if attach else "."), "chips": []}
        noun = "once" if len(sel) == 1 else f"{len(sel)} times"
        files = {e["file"] for e in sel}
        where = f" in {attach}" if attach else (f" in {next(iter(files))}" if len(files) == 1 else "")
        return {"text": f"{said[kind]} {noun}{where}. Tap a time to play that part.", "chips": chips(sel)}

    if "stood" in ql or "stand" in ql:
        return only("stood_up", "No standing up was detected")
    if "edge" in ql:
        return only("near_edge", "The child was not near the edge")
    if "left" in ql or "crib" in ql:
        return only("left_crib", "The child was not seen leaving the crib")
    if "mov" in ql:
        return only("movement", "No movement events were detected")
    bits = f"{len(cry)} cry, {len(mov)} movement" + (f", {len(child)} child position" if child else "")
    return {"text": f"{len(evs)} events found ({bits})" + (f" in {attach}." if attach else " across the analysed clips.") + " Tap a time to play that part.", "chips": chips(evs[:6])}


# ---------------------------------------------------------------- ui helpers
from urllib.parse import quote


def icon(name: str, size: int = 18, color: str = "currentColor", sw: float = 1.9) -> str:
    svg = re.sub(r"<!--.*?-->", "", (ICONS / f"{name}.svg").read_text("utf-8"), flags=re.S)
    svg = re.sub(r'\s(width|height)="24"', "", svg)
    svg = svg.replace('stroke="currentColor"', f'stroke="{color}"').replace('stroke-width="2"', f'stroke-width="{sw}"')
    svg = re.sub(r"\s+", " ", svg).replace("> <", "><").strip()
    return svg.replace("<svg", f'<svg width="{size}" height="{size}" style="flex:0 0 auto;display:block"', 1)


def uri(name: str, color: str = "#7A8496", sw: float = 1.9) -> str:
    """Lucide icon as a CSS url() data URI (used for nav, inputs and option cards)."""
    svg = re.sub(r"<!--.*?-->", "", (ICONS / f"{name}.svg").read_text("utf-8"), flags=re.S)
    svg = re.sub(r'\s(width|height)="24"', "", svg)
    svg = svg.replace('stroke="currentColor"', f'stroke="{color}"').replace('stroke-width="2"', f'stroke-width="{sw}"')
    svg = re.sub(r"\s+", " ", svg).replace("> <", "><").strip()
    return f'url("data:image/svg+xml,{quote(svg)}")'


def logo_b64() -> str:
    return base64.b64encode((ROOT / "assets" / "logo.png").read_bytes()).decode()


def palette(gender: str | None) -> dict:
    if gender == "girl":
        return {"acc": PINK, "dark": "#85385A", "tint": "#FBEAF1", "line": "#F0CCDA", "soft": "#FDF3F7"}
    return {"acc": NAVY, "dark": "#2E465E", "tint": "#E8EDF3", "line": "#C9D5E2", "soft": "#F1F4F8"}


def current_child() -> dict | None:
    if not st.session_state.get("email"):
        return None
    ch = user()["children"]
    if not ch:
        return None
    return ch[min(st.session_state.get("child_idx", 0), len(ch) - 1)]


NAV = [("live", "Live", "video"), ("recorded", "Recorded", "film"), ("uploads", "Uploads", "upload"), ("ask", "Ask", "search")]

EXTRA_BASE_CSS = """
/* keep sidebar paint in sync with layout (headless browsers can freeze the slide transition) */
[data-testid=stSidebar]{transition:none!important;margin-left:0!important}
[data-testid=stSidebar] *{transition:none!important}
/* spacing between the last input and the form button */
[data-testid=stForm] [data-testid=stFormSubmitButton]{margin-top:10px}
/* functional top bar: invisible click targets over the icon row */
[class*="st-key-tbwrap"]{position:relative}
.st-key-tb_actions{position:absolute;top:0;right:0;height:64px;width:auto!important;z-index:900;display:flex;align-items:center}
.st-key-tb_actions [data-testid=stHorizontalBlock]{gap:10px;flex-wrap:nowrap;align-items:center}
.st-key-tb_actions [data-testid=stColumn]{padding:0!important;min-width:0!important}
.st-key-tb_actions [data-testid=stColumn]:nth-child(1){width:68px!important;flex:0 0 68px!important}
.st-key-tb_actions [data-testid=stColumn]:nth-child(2){width:28px!important;flex:0 0 28px!important}
.st-key-tb_actions [data-testid=stColumn]:nth-child(n+3):nth-child(-n+5){width:34px!important;flex:0 0 34px!important}
.st-key-tb_actions [data-testid=stColumn]:nth-child(6){width:32px!important;flex:0 0 32px!important}
.st-key-tb_actions button{width:100%!important;height:34px!important;min-height:34px!important;padding:0!important;background:transparent!important;border:none!important;box-shadow:none!important;cursor:pointer;position:relative}
.st-key-tb_actions button:hover{background:rgba(18,22,31,.05)!important;border-radius:50%}
.st-key-tb_actions button p{display:none}
.st-key-tb_actions button svg{display:none!important}
.st-key-tb_actions button [data-testid=stIconMaterial]{display:none!important}
/* recorded day pill between the step arrows */
.daypill{display:flex;align-items:center;justify-content:center;height:37px;border:1px solid #E2E8F0;border-radius:999px;background:#fff;font-size:13px;font-weight:650;color:#3C4655}
.memrow{display:flex;align-items:center;gap:8px;padding:8px 0;font-size:13.5px;color:#3C4655}
@media (max-width: 768px){
.st-key-su_row1 [data-testid=stHorizontalBlock]{flex-direction:column!important;flex-wrap:nowrap!important}
.st-key-su_row1 [data-testid=stHorizontalBlock]>div{width:100%!important;flex:1 1 100%!important;min-width:100%!important}
[data-testid=stMainBlockContainer],.block-container{padding:0 14px 30px!important}
.topbar{margin:0 -14px 12px!important;padding:0 12px 0 52px!important;height:64px!important;min-height:64px;flex-wrap:nowrap;overflow:hidden}
.hsearch{display:none!important}
.st-key-tb_actions{right:-2px}
header[data-testid=stHeader]{display:block!important;background:transparent!important;height:0!important}
[data-testid=stToolbar]{display:block!important;position:static!important;right:auto!important}
[data-testid=stExpandSidebarButton]{display:flex!important;align-items:center;justify-content:center;position:fixed;top:13px;left:10px;z-index:1000002;background:#fff;border:1px solid #E2E8F0;border-radius:10px;width:34px;height:34px;box-shadow:0 2px 8px rgba(18,22,31,.08)}
[class*="st-key-card_upnote"],[class*="st-key-card_recnote"]{left:14px!important;right:14px!important}
}
@media (max-width: 560px){
.tb-memhide{display:none!important}
.st-key-tb_actions [data-testid=stColumn]:nth-child(-n+2){display:none!important}
/* a day row keeps its date and thumbnails on one line, then puts the description and chips underneath
   instead of squeezing the description into a one-letter column */
/* stacked cards keep an even, comfortable gap on a phone instead of touching */
[data-testid=stHorizontalBlock]{row-gap:14px!important}
[data-testid=stColumn]:has(.kpi){margin-bottom:14px!important}
.agesp{display:none!important}
.topbar .crumb{white-space:nowrap;font-size:12px;overflow:hidden;text-overflow:ellipsis}
[class*="st-key-card_"]{margin-bottom:14px!important}
.dayrow{flex-wrap:wrap;row-gap:10px}
.dayrow .info{flex:1 1 100%!important;min-width:100%!important}
/* same treatment for a clip row: thumbnail first, name and details on their own full-width line */
.uprow{flex-wrap:wrap;row-gap:8px}
.uprow>div:nth-of-type(2){flex:1 1 100%!important;min-width:100%!important}
.uprow .nm{white-space:normal!important;overflow:visible!important;text-overflow:clip!important}
.tlrow{flex-wrap:wrap;row-gap:6px}
}
"""

DARK_CSS = """
html,body,.stApp{background:#14171C;color:#E4E8EF}
[data-testid=stSidebar],[data-testid=stSidebarContent]{background:#1B2029;border-color:#2B3340}
.st-key-tbwrap{background:#1B2029;border-color:#2B3340}
.st-key-tbwrap .crumb{color:#B3BECC!important}
.st-key-tbwrap .crumb b{color:#E4E8EF!important}
[class*="st-key-card"],.card{background:#1B2029;border-color:#2B3340}
.kid{background:#232A36;border-color:#334052}
.hsearch{background:#232A36;border-color:#334052;color:#9AA6B5}
.sb-status{background:#232A36;border-color:#334052;color:#C7CFDA}
.sb-foot{border-color:#2B3340}
.iconpill,.avatar{background:#232A36;border-color:#3A4454;color:#C7CFDA}
[data-testid=stPopoverBody]{background:#232A36!important;border-color:#3A4454!important}
.members .av{border-color:#1B2029}
.addp{background:#232A36;border-color:#3A4454;color:#9AA6B5}
[data-baseweb=input],[data-baseweb=textarea],[data-baseweb=base-input],[data-testid=stTextInputRootElement],[data-testid=stNumberInputContainer],[data-testid=stTextAreaRootElement],[data-testid=stTextArea] textarea,[data-testid=stChatInput],[data-testid=stSelectbox] [data-baseweb=select]>div,[data-testid=stSelectbox] div[role=group]{background:#232A36!important;border-color:#3A4454!important;color:#E4E8EF}
[data-testid=stSelectbox] input[role=combobox]{color:#E4E8EF}
[data-testid=stTextInput] input:-webkit-autofill{-webkit-text-fill-color:#E4E8EF;caret-color:#E4E8EF;transition:background-color 999999s ease-in-out 0s}
[data-testid=stChatInput] textarea{color:#E4E8EF}
[data-testid=stBaseButton-secondary]{background:#232A36;border-color:#3A4454;color:#C7CFDA}
[data-testid=stPopoverBody]{background:#1B2029;border-color:#2B3340}
.h1,.setup-h,.sb-logo .nm,.kid .t1,.kpi .val,.dayrow .dd,.uprow .nm,.tlrow .nm,.sect,.topbar .crumb b,.daypill{color:#E4E8EF!important}
[class*="st-key-nav_"] button,[class*="st-key-nav_"] button p{color:#C7CFDA!important}
.daypill{background:#232A36;border-color:#3A4454}
.hsub,.setup-s,.sb-logo .nv,.kid .t2,.kpi .note,.topbar .crumb,.dayrow .info .meta,.uprow .mt,.tlrow .meta,.empty .sm{color:#B3BECC!important}
[data-testid=stTextInput] input,[data-testid=stNumberInput] input,[data-testid=stTextArea] textarea{color:#E4E8EF!important}
[data-testid=stTextInput] input::placeholder,[data-testid=stTextArea] textarea::placeholder{color:#98A3B3!important}
[data-testid=stNumberInput] button{color:#C7CFDA!important}
.sb-status span{color:#E4E8EF!important}
.st-key-ask_play_bar button{background:transparent!important;border:1px solid #3A4454!important;color:#C7CFDA!important}
.dayrow,.uprow{border-color:#2B3340}
.tl:before{background:#2B3340}
.camph,.prevbox{background:#232A36;border-color:#3A4454;color:#9AA6B5}
[data-testid=stExpandSidebarButton]{background:#1B2029!important;border-color:#3A4454!important}
"""


def inject_css(p: dict, page: str | None = None, shell: bool = True, pick: str | None = None, src: str | None = None) -> None:
    acc, dark, tint, line, soft = p["acc"], p["dark"], p["tint"], p["line"], p["soft"]
    nav_css = ""
    import urllib.parse as _u
    def _bg(pal):
        svg = icon("baby", 16, pal["acc"], 1.8)
        return f'{pal["tint"]} url("data:image/svg+xml,{_u.quote(svg)}") center/16px no-repeat'
    tint_b, tint_g = _bg(palette("boy")), _bg(palette("girl"))
    for key, _, ic in NAV + [("settings", "Settings", "settings")]:
        on = key == page
        _dk = bool(st.session_state.get("pref_dark"))
        _on_bg = "#2A3240" if _dk else tint
        _on_fg = "#E4E8EF" if _dk else dark
        _off_fg = "#C7CFDA" if _dk else "#3C4655"
        nav_css += (f'.st-key-nav_{key} button{{background:{_on_bg if on else "transparent"};color:{_on_fg if on else _off_fg};font-weight:{600 if on else 400}}}'
                    f'.st-key-nav_{key} button::before{{background:{acc if on else "#7A8496"};-webkit-mask:{uri(ic, "#000")} center/contain no-repeat;mask:{uri(ic, "#000")} center/contain no-repeat}}')
    pick_css = ""
    for key in ("boy", "girl"):
        pp = palette(key)
        on = pick == key
        pick_css += (f'.st-key-pick_{key} button{{border:{"2px" if on else "1.5px"} solid {pp["acc"] if on else "#DDE1E8"};background:{pp["tint"] if on else "#fff"}}}'
                     f'.st-key-pick_{key} button::before{{background:{pp["acc"]} {uri("baby", "#fff")} center/20px no-repeat}}'
                     f'.st-key-pick_{key} button::after{{{"background:" + pp["acc"] + " " + uri("check", "#fff", 3) + " center/13px no-repeat;border:none" if on else "border:1.5px solid #C3CBD6;background:#fff"}}}')
    src_css = ""
    for key, ic in (("webcam", "laptop"), ("phone", "smartphone"), ("file", "file-video")):
        on = src == key
        src_css += (f'.st-key-src_{key} button{{border:{"2px" if on else "1.5px"} solid {acc if on else "#DDE1E8"};background:{soft if on else "#fff"}}}'
                    f'.st-key-src_{key} button::before{{background:{tint if on else "#F2F4F7"} {uri(ic, dark if on else "#5C6675")} center/20px no-repeat}}'
                    f'.st-key-src_{key} button::after{{{"background:" + acc + " " + uri("check", "#fff", 3) + " center/13px no-repeat;border:none" if on else "border:1.5px solid #C3CBD6;background:#fff"}}}')
    sidebar = "" if shell else "[data-testid=stSidebar],[data-testid=stExpandSidebarButton]{display:none}"
    extra_css = EXTRA_BASE_CSS + (DARK_CSS if st.session_state.get("pref_dark") else "")
    st.markdown(f"""<style>
:root{{--acc:{acc};--tint:{tint}}}
html,body,.stApp{{background:#F6F7F9;font-family:Inter,"Helvetica Neue","Liberation Sans",Arial,sans-serif;color:#12161F}}
header[data-testid=stHeader],#MainMenu,footer,[data-testid=stToolbar],[data-testid=stAppToolbar],[data-testid=stToolbarActions],[data-testid=stStatusWidget],[data-testid=stAppDeployButton],[data-testid=stDecoration],[data-testid=stSidebarHeader],[data-testid=stSidebarCollapseButton]{{display:none!important}}
@media (max-width:640px){{
  .st-key-tbwrap.st-key-tbwrap{{padding:0 12px!important;height:56px!important;min-height:56px!important;margin:0 -14px 10px!important}}
  .st-key-tb_members,.st-key-tb_add{{display:none!important}}
  .st-key-tbwrap .crumb{{font-size:12px!important}}
  .dayrow{{flex-wrap:wrap!important;height:auto!important;padding-top:10px!important;padding-bottom:10px!important}}
  [class*="st-key-daynav"]{{flex-wrap:wrap!important}}
  video{{object-fit:contain!important}}
}}
{sidebar}
[data-testid=stElementContainer]:has(iframe[height="0"]){{display:none!important}}
[data-testid=stElementContainer]:has(style){{display:none!important}}
[data-testid=stMainBlockContainer],.block-container{{padding:0 26px 40px!important;max-width:none!important}}
[data-testid=stSidebar]{{background:#fff;border-right:1px solid #E5E8EE}}
/* at tablet width and below the sidebar collapses; it must then take no space,
   otherwise Streamlit still reserves its 236px and pushes all content right */
@media (max-width: 768px){{
[data-testid=stSidebar][aria-expanded="false"]{{width:0!important;min-width:0!important;border-right:none!important}}
[data-testid=stAppViewContainer]{{margin-left:0!important}}
/* with the sidebar space reclaimed the bar's -26px bleed overshoots by 12px on
   each side; -14px lands it exactly on the main column's edges */
.st-key-tbwrap.st-key-tbwrap{{margin:0 -14px 10px!important;padding-left:58px!important}}
}}
/* on a desktop the sidebar is always there: it can never end up collapsed or empty on any page */
@media (min-width: 769px){{
[data-testid=stSidebar],[data-testid=stSidebar][aria-expanded="false"],nav[data-testid=stSidebar]{{display:block!important;visibility:visible!important;opacity:1!important;transform:none!important;position:relative!important;left:0!important;width:236px!important;min-width:236px!important;max-width:236px!important;margin-left:0!important}}
[data-testid=stSidebarContent]{{display:block!important;visibility:visible!important;opacity:1!important;transform:none!important}}
[data-testid=stSidebarUserContent]{{display:block!important;visibility:visible!important;opacity:1!important}}
}}
[data-testid=stSidebarContent],[data-testid=stSidebarContent]>div{{padding:0!important}}
[data-testid=stSidebarUserContent]{{padding:18px 14px 12px!important;width:100%!important;margin:0!important}}
.st-key-kidwrap,[class*="st-key-nav_"],.sb-foot,.sb-logo{{margin-left:4px!important;margin-right:4px!important;width:auto!important}}
.sb-logo .nm,.sb-logo .nv,.kid .t1,.kid .t2,.sb-status span{{white-space:nowrap}}
.sb-logo{{padding:21px 8px 26px!important}}
[class*="st-key-nav_"]{{margin:0}}
[class*="st-key-nav_"] button{{height:37px!important;padding:0 10px!important}}
[data-testid=stSidebar] [data-testid=stVerticalBlock]{{gap:4px}}
.sb-logo{{display:flex;align-items:center;gap:10px;padding:2px 8px 16px}}
.sb-logo img{{width:30px;height:30px;border-radius:9px}}
.sb-logo .nm{{font-size:14px;font-weight:650;letter-spacing:-.1px}}
.sb-logo .nv{{font-size:11px;color:#5C6675;margin-top:2px}}
/* nav buttons */
[class*="st-key-nav_"] button{{width:100%;justify-content:flex-start;gap:0;border:none;border-radius:10px;padding:10px 10px;min-height:0;font-size:14px;box-shadow:none}}
[class*="st-key-nav_"] button p{{font-size:14px;font-weight:inherit;text-align:left}}
[class*="st-key-nav_"] button>div{{justify-content:flex-start!important;width:100%}}
[class*="st-key-nav_"] button::before{{content:"";width:17px;height:17px;margin-right:10px;flex:0 0 auto}}
[class*="st-key-nav_"] button:hover{{background:#F2F4F7;color:#12161F}}
{nav_css}
.sb-status{{display:flex;align-items:center;gap:9px;background:#F6F7F9;border:1px solid #E5E8EE;border-radius:10px;padding:10px 12px;font-size:13px;font-weight:600;color:#3C4655;margin:0 0 8px}}
.sb-status i{{width:8px;height:8px;border-radius:50%;display:block;flex:0 0 auto}}
.sb-foot{{border-top:1px solid #EDEFF3;padding-top:10px;margin-top:6px}}
/* child selector card */
.st-key-kidwrap{{position:relative;margin:0 0 18px}}
.kid{{display:flex;align-items:center;gap:10px;border:1px solid {line};border-radius:12px;padding:9px 10px;background:{tint}}}
.kid .dotc{{width:32px;height:32px;border-radius:50%;display:flex;align-items:center;justify-content:center;flex:0 0 auto}}
.kid .t1{{font-size:14px;font-weight:650;line-height:1.15}} .kid .t2{{font-size:11.5px;color:#5C6675;margin-top:2px}} .kid .chev{{margin-left:auto}}
.st-key-kidwrap [data-testid=stPopover]{{position:absolute;inset:0;width:100%}}
.st-key-kidwrap [data-testid=stPopover] button{{width:100%;height:100%;opacity:0;cursor:pointer}}
[data-testid=stPopoverBody] [data-testid=stVerticalBlock]{{gap:2px}}
[data-testid=stPopoverBody]{{padding:8px!important;min-width:207px!important;box-shadow:0 8px 24px rgba(18,22,31,.14)}}
[data-testid=stPopoverBody]:has([class*="st-key-kid"]){{padding:6px 4px!important}}
[data-testid=stApp]{{direction:ltr!important}}
[class*="st-key-kid"][class*="_b_"] button,[class*="st-key-kid"][class*="_g_"] button,.st-key-kidadd_x button{{display:flex;justify-content:flex-start!important;text-align:left;gap:10px;padding:8px!important;height:auto;min-height:0;border-radius:10px}}
[class*="st-key-kid"] button>div{{justify-content:flex-start!important;text-align:left}}
[class*="st-key-kid"] button p{{text-align:left;font-size:11.5px;color:#5C6675;line-height:1.3;margin:0}}
[class*="st-key-kid"] button p strong{{font-size:13.5px;color:#12161F}}
[class*="st-key-kid"] button::before{{content:"";width:30px;height:30px;border-radius:50%;flex:0 0 auto}}
[class*="_b_"] button::before{{background:{tint_b}}} [class*="_g_"] button::before{{background:{tint_g}}}
[class*="st-key-kidsel_"] button{{background:{tint}!important}}
[class*="st-key-kidsel_"] button,[class*="st-key-kidopt_"] button{{border:none!important;box-shadow:none!important}}
[class*="st-key-kidsel_"] button::after{{content:"✓";margin-left:auto;font-size:16px;color:{acc}}}
.st-key-kidadd_x button p{{color:{acc}!important;font-weight:650;font-size:13.5px}}
.st-key-kidadd_x button::before{{content:"+";display:flex;align-items:center;justify-content:center;border:1.5px dashed {acc};background:transparent!important;font-size:18px;color:{acc};width:30px;height:30px}}

[data-testid=stPopoverBody] button{{width:100%;justify-content:flex-start;border:none;background:transparent;font-weight:600;border-radius:10px}}
[data-testid=stPopoverBody] [data-testid=stBaseButton-primary]{{background:{acc}!important;border:1px solid {acc}!important;color:#fff!important;justify-content:center!important;font-size:14px!important;font-weight:650!important;border-radius:var(--ds-r-btn)!important}}
[data-testid=stPopoverBody] [data-testid=stBaseButton-primary] p{{color:#fff!important;font-size:14px!important;font-weight:650!important}}
[data-testid=stPopoverBody] [data-testid=stBaseButton-primary]:hover{{background:color-mix(in srgb,{acc} 92%,#000)!important;border-color:color-mix(in srgb,{acc} 92%,#000)!important}}
/* top bar: the real shared header container (one st.container on every page) */
.st-key-tbwrap{{height:64px!important;min-height:64px!important;flex-wrap:nowrap!important;overflow:hidden;background:#fff;border-bottom:1px solid #E5E8EE;padding:0 26px!important;margin:0 -26px 12px!important}}
.st-key-tbwrap>.stElementContainer{{margin:0!important}}
.st-key-tb_icons{{width:auto!important;flex:0 0 auto!important}}
.st-key-tb_icons>.stElementContainer{{margin:0!important}}
.st-key-tbwrap .crumb{{font-size:13px;color:#5C6675;white-space:nowrap}} .st-key-tbwrap .crumb b{{color:#12161F;font-weight:600}}
.topbar .crumb{{font-size:13px;color:#5C6675}} .topbar .crumb b{{color:#12161F;font-weight:600}}
.topright{{display:flex;align-items:center;gap:10px}}
.hsearch{{display:flex;align-items:center;gap:8px;background:#F4F6F8;border:1px solid #E5E8EE;border-radius:999px;padding:8px 13px;width:170px;font-size:12.5px;color:#8A93A3}}
.members{{display:flex;align-items:center;width:68px;flex:0 0 auto}}
.members .av{{width:28px;height:28px;border-radius:50%;background:{tint};color:{dark};border:2px solid #fff;font-size:11px;font-weight:700;display:flex;align-items:center;justify-content:center;margin-left:-8px;flex:0 0 auto}}
.members .av:first-child{{margin-left:0}}
.addp{{width:28px;height:28px;border-radius:50%;border:1px dashed #C3CBD6;background:#fff;color:#5C6675;display:flex;align-items:center;justify-content:center;flex:0 0 auto}}
.iconpill{{width:34px;height:34px;border-radius:50%;background:#fff;border:1px solid #DDE1E8;display:flex;align-items:center;justify-content:center;position:relative;flex:0 0 auto}}
.iconpill .dot{{position:absolute;top:7px;right:8px;width:6px;height:6px;border-radius:50%;background:#D64545;border:1.5px solid #fff}}
.avatar{{width:32px;height:32px;border-radius:50%;background:{tint};color:{dark};font-size:12.5px;font-weight:700;display:flex;align-items:center;justify-content:center;border:1px solid {line};flex:0 0 auto}}
/* cards */
[class*="st-key-card"]{{background:#fff;border:1px solid #E5E8EE;border-radius:var(--ds-r-card);padding:var(--ds-card-py) var(--ds-card-px)}}
[class*="st-key-card"]>[data-testid=stElementContainer]:last-child [data-testid=stMarkdownContainer]:last-child{{margin-bottom:0!important}}
.card{{background:#fff;border:1px solid #E5E8EE;border-radius:var(--ds-r-card)}}
.pad{{padding:16px 18px}}
.h1{{font-size:22px;line-height:1.3;font-weight:680;letter-spacing:-.3px;margin:0}} .hsub{{font-size:13px;color:#5C6675;margin:4px 0 16px}}
.kpi{{padding:16px 18px}} .kpi .lab{{font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:#7A8496;font-weight:600}}
.kpi .val{{font-size:28px;font-weight:680;letter-spacing:-.6px;margin-top:8px;display:flex;align-items:baseline;gap:8px}}
.kpi .val small{{font-size:13px;font-weight:500;color:#5C6675;letter-spacing:0}} .kpi .note{{font-size:12px;color:#7A8496;margin-top:6px}}
.sect{{font-size:13px;font-weight:650;color:#3C4655}} .sect .m{{font-weight:500;color:#8A93A3;font-size:12px;margin-left:6px}}
.empty{{display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;padding:34px 24px}}
.empty .big{{font-size:16px;font-weight:650}} .empty .sm{{font-size:13px;color:#5C6675;margin-top:6px;max-width:330px;line-height:1.5}}
.camph{{height:392px;display:flex;align-items:center;justify-content:center;background:#F1EEE9;border:1.5px dashed #D5D0C8;border-radius:12px;text-align:center}}
.chip{{display:inline-flex;align-items:center;gap:6px;font-size:11.5px;font-weight:600;padding:4px 9px;border-radius:999px}}
.chip.cry{{background:#FDECEC;color:#A82F2F}} .chip.warn{{background:#FDF3E4;color:#96631A}} .chip.calm{{background:#EAF6F0;color:#2C7A52}}
.chip.corr{{background:#EAF1FB;color:#2E5C9A}} .chip.neutral{{background:#EEF0F4;color:#5C6675}}
.lockchip{{display:inline-flex;align-items:center;gap:5px;font-size:11px;font-weight:600;color:#5C6675;background:#F2F4F7;border-radius:999px;padding:4px 9px}}
.uprow{{display:flex;align-items:center;gap:12px;padding:11px 16px;border-top:1px solid #EDEFF3}}
.uprow .thumb{{width:64px;height:42px;border-radius:8px;overflow:hidden;flex:0 0 auto}}
.uprow .nm{{font-size:13.5px;font-weight:600}} .uprow .mt{{font-size:11.5px;color:#8A93A3;margin-top:3px}}
.dayrow{{display:flex;align-items:center;gap:16px;padding:14px 16px;border-top:1px solid #EDEFF3}}
.dayrow .dt{{width:74px;flex:0 0 auto}} .dayrow .dow{{font-size:11px;font-weight:650;letter-spacing:.07em;text-transform:uppercase;color:#8A93A3}}
.dayrow .dd{{font-size:15px;font-weight:650;margin-top:2px}}
.dayrow .strip{{display:flex;gap:5px;flex:0 0 auto}} .dayrow .strip .thumb{{width:44px;height:31px;border-radius:7px;overflow:hidden}}
.dayrow .info{{flex:1;min-width:0}} .dayrow .info .nm{{font-size:13.5px;font-weight:600}} .dayrow .info .meta{{font-size:11.5px;color:#8A93A3;margin-top:3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.tl{{position:relative;padding-left:26px}} .tl:before{{content:"";position:absolute;left:6px;top:6px;bottom:6px;width:2px;background:#E5E8EE}}
.tlrow{{position:relative;display:flex;align-items:flex-start;gap:12px;padding:12px 0}}
.tlrow .k{{position:absolute;left:-24px;top:18px;width:10px;height:10px;border-radius:50%;background:{acc};box-shadow:0 0 0 3px {tint}}}
.tlrow.warn .k{{background:#E8A33D;box-shadow:0 0 0 3px #FBF0DE}} .tlrow.cry .k{{background:#D64545;box-shadow:0 0 0 3px #FBEAEA}}
.tlrow .time{{width:52px;font-size:13px;font-weight:650;color:#3C4655;padding-top:2px}}
.tlrow .nm{{font-size:14px;font-weight:600}} .tlrow .meta{{font-size:12px;color:#7A8496;margin-top:3px}}
.demo-badge{{display:inline-block;font-size:11px;font-weight:700;letter-spacing:.04em;text-transform:uppercase;color:#96631A;background:#FDF3E4;border-radius:999px;padding:3px 9px;margin-left:8px;vertical-align:middle}}
/* Streamlit widgets to the mockup look */
[data-testid=stBaseButton-primary],[data-testid=stBaseButton-primaryFormSubmit]{{background:{acc};border-color:{acc};color:#fff;border-radius:var(--ds-r-btn);font-weight:650;min-height:var(--ds-btn-h);padding:0 var(--ds-btn-px);font-size:14px}}
[data-testid=stBaseButton-primary]:hover,[data-testid=stBaseButton-primaryFormSubmit]:hover{{background:{acc};filter:brightness(.92);border-color:{acc};color:#fff}}
[data-testid=stBaseButton-secondary],[data-testid=stBaseButton-secondaryFormSubmit]{{border-radius:var(--ds-r-btn);font-weight:600;border:1px solid #DDE1E8;background:#fff;color:#3C4655;min-height:var(--ds-btn-h);padding:0 var(--ds-btn-px);font-size:14px}}
[data-baseweb=input],[data-baseweb=textarea],[data-baseweb=base-input]{{border-radius:11px!important;background:#FDFDFD!important}}
[data-baseweb=input],[data-baseweb=textarea]{{border:1px solid #E2E8F0!important}}
[data-testid=stTextInput] [data-baseweb=base-input],[data-testid=stNumberInput] [data-baseweb=base-input],[data-testid=stTextArea] [data-baseweb=textarea]{{border:1px solid #E2E8F0!important;border-radius:10px!important;background:#FDFDFD!important}}
[data-testid=stTextInputRootElement],[data-testid=stNumberInputContainer],[data-testid=stTextAreaRootElement],[data-testid=stTextArea] textarea{{border:1px solid #E2E8F0!important;border-radius:10px!important;background:#FDFDFD!important}}
[data-testid=stTextInput] label p,[data-testid=stNumberInput] label p,[data-testid=stTextArea] label p,[data-testid=stSelectbox] label p{{font-size:12.5px;font-weight:650;color:#3C4655}}
[data-testid=stTextInput] input:-webkit-autofill,[data-testid=stTextInput] input:-webkit-autofill:hover,[data-testid=stTextInput] input:-webkit-autofill:focus{{caret-color:#12161F;-webkit-text-fill-color:#12161F;transition:background-color 999999s ease-in-out 0s}}
[data-baseweb=base-input]:focus-within{{border-color:#E2E8F0!important;box-shadow:0 0 0 1px #E2E8F0!important}}
[data-testid=stSelectbox] [data-baseweb=select]>div,[data-testid=stSelectbox] div[role=group]{{border:1px solid #E2E8F0!important;border-radius:10px!important;background:#FDFDFD!important;min-height:46px;font-size:14px;color:#12161F!important}}
[data-testid=stSelectbox] [data-baseweb=select]>div:focus-within,[data-testid=stSelectbox] [data-baseweb=select]>div:hover,[data-testid=stSelectbox] div[role=group]:focus-within,[data-testid=stSelectbox] div[role=group]:hover{{border-color:#E2E8F0!important;box-shadow:none!important}}
[data-testid=stSelectbox] input[role=combobox]{{background:transparent!important;color:#12161F!important}}
.st-key-setup_auth [data-testid=stBaseButton-primary]{{margin-top:10px}}
[data-testid=stFileUploaderDropzone]{{border:1.5px dashed #C9D0DA;border-radius:12px;background:#FBFCFD}}
/* option cards (boy/girl, camera sources) are buttons styled as cards */
[class*="st-key-src_"] button:focus,[class*="st-key-src_"] button:focus-visible,[class*="st-key-src_"] button:active{{box-shadow:none!important;outline:none!important}}
[data-testid=stPopover] button:focus,[data-testid=stPopover] button:focus-visible{{box-shadow:none!important;outline:none!important}}
[data-testid=stPopoverBody]{{background:#fff!important;border:1px solid #E5E8EE!important;border-radius:12px!important}}
[class*="st-key-pick_"] button,[class*="st-key-src_"] button{{width:100%;justify-content:flex-start;gap:12px;text-align:left;border-radius:14px;padding:14px;min-height:0;box-shadow:none;color:#12161F}}
[class*="st-key-pick_"] button::before,[class*="st-key-src_"] button::before{{content:"";flex:0 0 auto;border-radius:50%}}
[class*="st-key-pick_"] button::before{{width:38px;height:38px}}
[class*="st-key-src_"] button::before{{width:38px;height:38px;border-radius:11px}}
[class*="st-key-pick_"] button::after,[class*="st-key-src_"] button::after{{content:"";margin-left:auto;width:20px;height:20px;border-radius:50%;flex:0 0 auto}}
[class*="st-key-pick_"] button>div,[class*="st-key-src_"] button>div{{justify-content:flex-start!important;text-align:left;width:100%}}
[class*="st-key-pick_"] button p,[class*="st-key-src_"] button p{{font-size:12px;color:#5C6675;line-height:1.35;text-align:left}}
[class*="st-key-pick_"] button p strong,[class*="st-key-src_"] button p strong{{font-size:14.5px;color:#12161F;font-weight:650}}
{pick_css}{src_css}
[class*="st-key-unit"] [role=radiogroup]{{background:#EEF0F4;border-radius:10px;padding:3px;display:inline-flex;gap:0}}
[class*="st-key-unit"] label{{padding:5px 13px;border-radius:8px;margin:0}} [class*="st-key-unit"] label>div:first-child,[class*="st-key-unit"] [data-testid=stRadioOption]>div>div:first-child{{display:none}}
[class*="st-key-unit"] label:has(input:checked){{background:#fff;box-shadow:0 1px 2px rgba(18,22,31,.08)}}
[class*="st-key-unit"] label p{{font-size:12.5px;font-weight:600;color:#5C6675}} [class*="st-key-unit"] label:has(input:checked) p{{color:#12161F}}
/* ask input */
[data-testid=InputInstructions],[data-testid=stTextInput] [data-testid=InputInstructions]{{display:none!important}}
[data-testid=stChatInput],[data-testid=stChatInput]>div{{border-radius:28px!important}}
[data-testid=stChatInput]{{border:1px solid #E2E8F0!important;background:#FDFDFD!important;box-shadow:0 2px 8px rgba(18,22,31,.05)}}
[data-testid=stChatInput] textarea{{font-size:14.5px}}
[data-testid=stChatInput] button{{background:{acc}!important;color:#fff!important;border-radius:9px!important}}
[data-testid=stBottom],[data-testid=stBottomBlockContainer]{{background:transparent!important}}
/* setup card */
[class*="st-key-setup"]{{background:#fff;border:1px solid #E8EBF0;border-radius:20px;box-shadow:0 10px 30px rgba(18,22,31,.07);padding:24px 32px 28px}}
.setup-brand{{display:flex;align-items:center;justify-content:center;gap:10px;margin:48px 0 16px}}
.setup-brand img{{width:34px;height:34px;border-radius:9px}} .setup-brand b{{font-size:16px;font-weight:650}}
.steps{{display:flex;gap:6px;margin:0 0 6px}} .steps i{{flex:1;height:4px;border-radius:9px;display:block}}
.stepl{{font-size:12.5px;font-weight:650;color:#6B7585;margin-bottom:18px}}
.setup-h{{font-size:21px;line-height:1.25;font-weight:700;letter-spacing:-.3px;margin:0}} .setup-s{{font-size:13px;color:#5C6675;margin:4px 0 16px}}
.snote{{display:flex;gap:8px;align-items:center;font-size:12.5px;color:#5C6675;margin:2px 0 14px}}
.st-key-cam_back,.st-key-cam_go{{margin-top:16px}}
[data-testid=stAppViewBlockContainer],[data-testid=stMain] .block-container{{animation:sbmFade .22s ease-out}}
@keyframes sbmFade{{from{{opacity:0}}to{{opacity:1}}}}
[data-testid=stModal]>div,[data-testid=stPopoverBody]{{animation:sbmPop .18s ease-out}}
@keyframes sbmPop{{from{{opacity:0;transform:scale(.97)}}to{{opacity:1;transform:scale(1)}}}}
.stApp button{{transition:background-color .15s ease,border-color .15s ease,color .15s ease}}
.prevbox{{height:140px;border:1.5px dashed #D5D0C8;border-radius:12px;background:#F1EEE9;display:flex;align-items:center;justify-content:center;text-align:center;color:#8A8274;font-size:13px}}
[class*="st-key-card_upnote"],[class*="st-key-card_recnote"]{{position:fixed!important;left:auto!important;right:16px!important;bottom:18px;z-index:999;width:fit-content!important;max-width:min(620px,calc(100vw - 40px))!important;border-radius:16px!important;border:1px solid #E5E8EE!important;background:#fff!important;padding:12px 16px 14px 20px!important;box-shadow:0 8px 24px rgba(18,22,31,.12);animation:tin .35s ease-out,tout .4s ease-in 25s forwards}}
[class*="st-key-card_upnote"] [data-testid=stHorizontalBlock],[class*="st-key-card_recnote"] [data-testid=stHorizontalBlock]{{align-items:flex-start!important;gap:8px!important}}
[class*="st-key-x_upnote"],[class*="st-key-x_recnote"]{{position:absolute!important;top:4px!important;right:4px!important;z-index:6!important;width:auto!important}}
/* the Live stat cards and the cards below them keep the same 16px rhythm as everywhere else */
.st-key-card_cam,.st-key-card_mon{{margin-top:16px!important}}
.kpirow{{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:var(--ds-gap)}}
@media (max-width:900px){{.kpirow{{grid-template-columns:repeat(2,minmax(0,1fr))}}}}
/* day view header: the back button sits on the left content edge and the four controls share one centerline */
[class*="st-key-rec_back"],[class*="st-key-rec_back"] [data-testid="stButton"]{{justify-content:flex-start!important;width:100%!important}}
[class*="st-key-daynav"]{{align-items:center!important}}
[class*="st-key-daynav"]>[data-testid="stElementContainer"]{{display:flex!important;align-items:flex-start!important;height:40px!important;margin:0!important}}
[class*="st-key-daynav"]>[data-testid="stElementContainer"]>[data-testid="stMarkdown"]{{margin:0!important;padding:0!important;height:40px!important}}
[class*="st-key-daynav"] .daypill{{height:40px!important;box-sizing:border-box!important;margin:0!important}}
[class*="st-key-daynav"]{{flex-wrap:nowrap!important;align-items:flex-start!important}}
[class*="st-key-rec_back"] button,[class*="st-key-up_head_btns"] button,[class*="st-key-rec_head_btns"] button,[class*="st-key-daynav"] button,[class*="st-key-live_btns"] button{{height:40px!important;min-height:40px!important}}
/* buttons inside a centered empty-state card sit centered under the text, not at the right edge */
[class*="st-key-live_btns"]{{justify-content:center!important;margin-top:14px!important}}
[class*="st-key-live_btns"]>[data-testid="stElementContainer"]{{justify-content:center!important}}
/* a lone save button sits at the right edge like every other button */
[class*="st-key-set_child_save"]{{display:flex!important;justify-content:flex-end!important;width:100%!important}}
[class*="st-key-x_upnote"] button,[class*="st-key-x_recnote"] button{{width:22px!important;height:22px!important;min-height:22px!important;padding:0!important;font-size:12px!important;color:#8A93A3!important;background:transparent!important;border:none!important}}
@keyframes tin{{from{{transform:translateY(100%)}}to{{transform:none}}}}
@keyframes tout{{to{{transform:translateY(100%);opacity:0;visibility:hidden}}}}
.ferr{{display:flex;gap:6px;align-items:center;color:#D64545;font-size:12.5px;margin:-8px 0 10px}}
.disc{{font-size:11.5px;color:#6B7585;text-align:center;margin-top:14px}}
[data-testid=stMainBlockContainer]{{min-height:100vh;display:flex!important;flex-direction:column}}
[data-testid=stMainBlockContainer]>[data-testid=stVerticalBlock]{{flex:1 1 auto}}
[data-testid=stMainBlockContainer] button[kind=primary]:not([class*="st-key-ask_play_"] button),[data-testid=stMainBlockContainer] button[kind=secondary]:not([class*="st-key-chip_"] button):not([class*="st-key-ask_play_"] button):not([class*="st-key-secnav_"] button):not([class*="st-key-pick_"] button){{min-height:40px!important;display:inline-flex;align-items:center;justify-content:center}}
[data-testid=stMainBlockContainer] button[kind=primary]:not([class*="st-key-ask_play_"] button)>div,[data-testid=stMainBlockContainer] button[kind=secondary]:not([class*="st-key-chip_"] button):not([class*="st-key-ask_play_"] button):not([class*="st-key-secnav_"] button):not([class*="st-key-pick_"] button)>div{{justify-content:center;text-align:center}}
.st-key-ask_tools,.st-key-live_btns,.st-key-up_head_btns,.st-key-rec_head_btns,.st-key-daynav{{gap:var(--ds-gap)!important;align-items:center!important}}
[class*="st-key-pick_"] button{{height:72px!important;box-sizing:border-box!important}}
[data-testid=stCameraInput] button{{border-radius:var(--ds-r-btn)!important;border:1px solid #DDE1E8!important;background:#fff!important;color:#3C4655!important;height:var(--ds-btn-h)!important;min-height:var(--ds-btn-h)!important;font-family:inherit!important;font-size:14px!important;font-weight:600!important;justify-content:center}}
[data-testid=stNumberInputContainer]{{overflow:hidden}}
[data-testid=stNumberInputStepDown],[data-testid=stNumberInputStepUp]{{height:100%!important;min-height:0!important}}
[class*="st-key-open_"],[class*="st-key-ropen_"]{{display:flex;justify-content:flex-end}}
[class*="st-key-open_"] button,[class*="st-key-ropen_"] button{{padding:0 0 0 12px!important;font-size:14px!important}}
[class*="st-key-card_upnote"],[class*="st-key-card_recnote"]{{border-radius:var(--ds-r-card)!important;padding:var(--ds-card-py) var(--ds-card-px)!important;bottom:56px!important}}
.disc.authfoot{{position:fixed;bottom:14px;left:0;right:0;margin:0}}
@media (max-width:560px){{.disc{{font-size:10.5px!important;padding:0 6px}}[class*="st-key-ask_sug"]{{flex-direction:column!important;align-items:stretch!important}}[class*="st-key-ask_sug"]>[data-testid="stElementContainer"]{{width:100%!important}}[class*="st-key-ask_sug"] button{{width:100%!important}}}}

.st-key-ask_tools button{{border-radius:var(--ds-r-btn)!important;height:40px!important;min-height:40px!important;box-sizing:border-box!important;padding:0 16px!important;font-size:14px!important;line-height:1!important;margin:0!important}}
.st-key-ask_tools [data-testid=stPopover]{{margin:0!important}}
[data-testid=stPopoverBody]:has(.st-key-ask_new){{min-width:300px!important;padding:8px 16px!important}}
[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stCaptionContainer]{{padding:0!important}}
[class*="st-key-ask_hist_"] button{{background:#E3EAF2!important;color:#2B4560!important;padding-left:12px!important;padding-right:12px!important}}
[class*="st-key-ask_hist_"] button:hover{{background:#D5DFEA!important}}
.st-key-ask_new,.st-key-ask_new [data-testid=stElementContainer]{{width:100%!important}}
.st-key-ask_new button{{width:100%!important;background:#3C5A78!important;color:#fff!important;justify-content:center!important;height:40px;border-radius:10px!important}}
.st-key-ask_new button p{{color:#fff!important}}
[class*="st-key-ask_hist_"],[class*="st-key-ask_hist_"] button{{width:100%!important;justify-content:flex-start!important;text-align:left!important}}[class*="st-key-ask_hist_"] button>div,[class*="st-key-ask_hist_"] button [data-testid=stMarkdownContainer]{{justify-content:flex-start!important;width:100%;text-align:left!important}}[class*="st-key-ask_hist_"] button p{{text-align:left!important;width:100%}}
[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stVerticalBlock]{{gap:8px}}
[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stHorizontalBlock]{{flex-wrap:nowrap!important;gap:4px!important;align-items:center}}
[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stColumn]{{min-width:0!important;width:auto!important}}
[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stHorizontalBlock]:has([class*="st-key-ask_hist_"]) [data-testid=stColumn]:first-child{{flex:1 1 0!important;width:100%!important}}
[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stHorizontalBlock]:has([class*="st-key-ask_hist_"]) [data-testid=stColumn]:not(:first-child){{flex:0 0 36px!important}}
[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stColumn]:not(:first-child) button{{width:36px!important;min-width:36px!important;padding:0!important;justify-content:center!important;border-radius:10px!important}}
[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stHorizontalBlock]:has([class*="st-key-ask_hist_"]) [data-testid=stColumn]:not(:first-child){{opacity:0;transition:opacity .12s}}
[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stHorizontalBlock]:has([class*="st-key-ask_hist_"]):hover [data-testid=stColumn]:not(:first-child),[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stHorizontalBlock]:has([class*="st-key-ask_hist_"]):focus-within [data-testid=stColumn]:not(:first-child),[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stHorizontalBlock]:has([class*="st-key-ask_delok_"]) [data-testid=stColumn]:not(:first-child){{opacity:1}}
@media (hover:none){{[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stHorizontalBlock]:has([class*="st-key-ask_hist_"]) [data-testid=stColumn]:not(:first-child){{opacity:1}}}}
[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stHorizontalBlock]:has([class*="st-key-ask_delok_"]) [data-testid=stColumn]:last-child{{flex:0 0 auto!important}}
[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stHorizontalBlock]:has([class*="st-key-ask_delok_"]) [data-testid=stColumn]:last-child button{{width:auto!important;padding:0 12px!important;background:#C0392B!important;border-color:#C0392B!important;color:#fff!important}}
[data-testid=stPopoverBody]:has(.st-key-ask_new) [data-testid=stHorizontalBlock]:has([class*="st-key-ask_delok_"]) [data-testid=stColumn]:last-child button p{{color:#fff!important}}
/* design system tokens: one primary button, one secondary button, one card, one gap */
:root{{--ds-btn-h:40px;--ds-btn-px:16px;--ds-r-btn:10px;--ds-r-card:14px;--ds-card-py:16px;--ds-card-px:18px;--ds-gap:12px}}
[data-testid=stBaseButton-primary]:hover,[data-testid=stBaseButton-primaryFormSubmit]:hover{{filter:none!important;background:color-mix(in srgb,{acc} 92%,#000)!important;border-color:color-mix(in srgb,{acc} 92%,#000)!important}}
[data-testid=stBaseButton-primary]:disabled{{background:color-mix(in srgb,{acc} 40%,#fff)!important;border-color:color-mix(in srgb,{acc} 40%,#fff)!important;color:#fff!important;opacity:1!important}}
[data-testid=stBaseButton-secondary]:hover{{background:#F4F6F9!important;border-color:#C9D2DE!important;color:#3C4655!important}}
[data-testid=stBaseButton-secondary]:disabled{{background:#F4F6F9!important;border-color:#E5E8EE!important;color:#9AA4B4!important;opacity:1!important}}
[data-testid=stBaseButton-tertiary]{{color:{acc}!important;background:transparent!important}}
[data-testid=stBaseButton-tertiary] p{{color:inherit!important}}
.st-key-hd_folder button,.st-key-live_upload button,.st-key-ac_cancel button,[class*="st-key-ask_ren_no_"] button{{background:{"#E3EAF2" if acc == NAVY else "#F6E1EA"}!important;border-color:{"#E3EAF2" if acc == NAVY else "#F6E1EA"}!important;color:{"#2B4560" if acc == NAVY else dark}!important;font-weight:650!important}}
.st-key-hd_folder button p,.st-key-live_upload button p,.st-key-ac_cancel button p,[class*="st-key-ask_ren_no_"] button p{{color:inherit!important}}
.st-key-hd_folder button:hover,.st-key-live_upload button:hover,.st-key-ac_cancel button:hover,[class*="st-key-ask_ren_no_"] button:hover{{background:{"#D5DFEA" if acc == NAVY else "#EFCBDB"}!important;border-color:{"#D5DFEA" if acc == NAVY else "#EFCBDB"}!important}}
[data-testid=stBaseButton-tertiary]:hover{{background:transparent!important;color:{"#2B4560" if acc == NAVY else dark}!important;text-decoration:underline}}
[data-testid=stBaseButton-tertiary]:hover p{{text-decoration:underline}}
[data-testid=stBaseButton-tertiary]:disabled,[data-testid=stBaseButton-tertiary]:disabled p{{color:#B6BDC9!important;opacity:1!important;text-decoration:none}}
[data-testid^=stBaseButton]:focus-visible{{outline:2px solid color-mix(in srgb,{acc} 45%,#fff)!important;outline-offset:2px!important;box-shadow:none!important}}
[data-testid=stHorizontalBlock]{{gap:var(--ds-gap)!important}}
[data-testid=stLayoutWrapper]:has(> .st-key-foot){{margin-top:auto!important}}
.st-key-foot .disc{{white-space:normal!important;width:100%;overflow:visible}}
.st-key-foot{{margin-top:auto!important;padding:24px 0 4px;text-align:center;width:100%}}
{extra_css}
</style>""", unsafe_allow_html=True)


def fld_err(key: str, value) -> None:
    errs = st.session_state.setdefault("errs", {})
    if key in errs and (str(value).strip() if value is not None else ""):
        if errs[key] != "bad_login":
            errs.pop(key, None)
    if key in errs:
        st.markdown(f'<style>.st-key-{key} [data-baseweb],.st-key-{key} [data-baseweb]:focus-within,.st-key-{key} div[role=group],.st-key-{key} div[role=group]:focus-within{{border-color:#D64545!important}}.st-key-{key} [data-baseweb=input],.st-key-{key} [data-baseweb=textarea]{{box-shadow:0 0 0 1px #D64545!important}}.st-key-{key} input,.st-key-{key} textarea{{border-color:#D64545!important;box-shadow:none!important}}</style>'
                    f'<div class="ferr">{icon("circle-alert", 13, "#D64545", 2)}{errs[key] if errs[key] != "bad_login" else "Wrong email or password."}</div>', unsafe_allow_html=True)


def show_errs(e: dict) -> None:
    """Show auth messages in the same run.

    fld_err paints its line on the following run, which does not reach the
    screen on the auth card, so the message is written straight away and the
    field borders are painted with it.
    """
    msgs: list[str] = []
    for v in e.values():
        txt = "Wrong email or password." if v == "bad_login" else str(v)
        if txt not in msgs:
            msgs.append(txt)
    css = "".join(
        f'.st-key-{k} [data-baseweb],.st-key-{k} [data-baseweb]:focus-within,.st-key-{k} div[role=group]'
        '{border-color:#D64545!important}'
        for k in e)
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    st.error(" ".join(msgs))


def set_errs(d: dict) -> None:
    st.session_state["errs"] = d
    st.rerun()


def mascot_b64() -> str:
    p = Path(__file__).parent / "assets" / "mascot.png"
    return base64.b64encode(p.read_bytes()).decode() if p.exists() else logo_b64()


def cat_listen_b64() -> str:
    p = Path(__file__).parent / "assets" / "cat_listen.png"
    return base64.b64encode(p.read_bytes()).decode() if p.exists() else mascot_b64()


def note_card(key: str, text: str) -> None:
    # a Good to know note shows once per account, app-wide: the first time it
    # renders it is written to the account's seen list, so it never comes back
    # on later pages, visits or navigation
    u = user()
    prefs = u.setdefault("prefs", {})
    seen = prefs.setdefault("seen_notes", [])
    if key in seen or st.session_state.get("dis_" + key):
        return
    seen.append(key)
    save_user(u)
    with st.container(key="card_" + key):
        # no columns here: the close button is placed at the top right of the box by CSS,
        # so the note keeps fitting its text instead of reserving a column for the X
        st.markdown(f'<div style="display:flex;gap:14px;align-items:center;padding-right:26px"><img src="data:image/png;base64,{mascot_b64()}" style="height:46px;width:auto;flex:0 0 auto"><div><div style="font-size:11px;font-weight:700;letter-spacing:.06em;color:#8A93A3;margin-bottom:2px">GOOD TO KNOW</div><div style="font-size:13.5px;color:#3C4655;line-height:1.55">{text}</div></div></div>', unsafe_allow_html=True)
        if st.button("✕", key="x_" + key, type="tertiary", help="Dismiss"):
            st.session_state["dis_" + key] = True
            st.rerun()



def go(page: str) -> None:
    st.session_state.page = page
    st.rerun()


def topbar(crumb: str) -> None:
    """The one shared header on every page: crumb left, real action buttons right.

    Each action is a real st.button/st.popover trigger (its own hit target, no
    invisible overlay), the icon a masked ::before that follows the mode colour.
    """
    import html as _h
    u = user()
    prefs = u.setdefault("prefs", {})
    members = u.setdefault("members", [])
    dark = bool(prefs.get("dark"))
    muted = bool(prefs.get("muted"))
    fg = "#C7CFDA" if dark else "#3C4655"
    hov = "rgba(228,232,239,.14)" if dark else "rgba(18,22,31,.05)"
    acts = [("tb_members", "users", "Members"), ("tb_add", "plus", "Add a member"),
            ("tb_bell", "bell", "Notifications"), ("tb_moon", "sun" if dark else "moon", "Light mode" if dark else "Dark mode"),
            ("tb_mute", "volume-x" if muted else "volume-2", "Unmute sounds" if muted else "Mute sounds")]
    css = ""
    for k, ic, tip in acts:
        css += (f'.st-key-{k} button{{background:transparent!important;border:none!important;box-shadow:none!important;'
                f'width:34px!important;height:34px!important;min-height:34px!important;border-radius:50%!important;'
                f'padding:0!important;display:inline-flex!important;align-items:center!important;justify-content:center!important;position:relative}}'
                f'.st-key-{k} button:hover{{background:{hov}!important}}'
                f'.st-key-{k} button p{{display:none}}'
                f'.st-key-{k} button::before{{content:"";width:17px;height:17px;background:{fg};'
                f'-webkit-mask:{uri(ic, "#000")} center/contain no-repeat;mask:{uri(ic, "#000")} center/contain no-repeat}}'
                f'.st-key-{k} button:hover::after{{content:"{tip}";position:absolute;top:calc(100% + 6px);left:50%;transform:translateX(-50%);'
                f'background:#1F2937;color:#fff;font-size:11px;font-weight:600;padding:4px 9px;border-radius:7px;white-space:nowrap;z-index:1000;pointer-events:none}}')
    # the bell keeps its red dot, as in the approved design
    css += ('.st-key-tb_bell button::after{content:"";position:absolute;top:7px;right:7px;width:7px;height:7px;border-radius:50%;background:#D64545;border:1.5px solid #fff}')
    # the account avatar is a real button whose label is the user's initial
    av_bg, av_fg = ("#2A3240", "#E4E8EF") if dark else ("#E3EBF3", "#3C5A78")
    css += (f'.st-key-tb_avatar button{{width:32px!important;height:32px!important;min-height:32px!important;border-radius:50%!important;'
            f'background:{av_bg}!important;border:1px solid {"#3A4454" if dark else "#D5DEE8"}!important;box-shadow:none!important;padding:0!important}}'
            f'.st-key-tb_avatar button p{{font-size:12.5px!important;font-weight:700!important;color:{av_fg}!important}}'
            '.st-key-tb_avatar button:hover::after{content:"Account";position:absolute;top:calc(100% + 6px);left:50%;transform:translateX(-50%);'
            'background:#1F2937;color:#fff;font-size:11px;font-weight:600;padding:4px 9px;border-radius:7px;white-space:nowrap;z-index:1000;pointer-events:none}')
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    with st.container(key="tbwrap", horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", gap="small"):
        st.markdown(f'<div class="crumb">Smart Baby Monitor <span style="color:#C3C9D4">/</span> <b>{crumb}</b></div>', unsafe_allow_html=True)
        with st.container(key="tb_icons", horizontal=True, horizontal_alignment="right", gap="small"):
            with st.popover(" ", key="tb_members"):
                st.caption("People with access")
                rel = u.get("relation")
                st.markdown(f"**{_h.escape(u['name'])}** (you)" + (f" · {rel}" if rel else ""))
                for m in members:
                    st.markdown(f"**{_h.escape(m['name'])}** · {m.get('relation', '')}")
                if not members:
                    st.caption("Only you so far. Add people with + or in Settings.")
            with st.popover(" ", key="tb_add"):
                st.caption("Add a member")
                nm_i = st.text_input("Name", placeholder="e.g. Grandma", key="tb_inv_name")
                rl_i = st.selectbox("Who are they to the child?", ["Mom", "Dad", "Other"], index=None, placeholder="Choose one", key="tb_inv_rel")
                if st.button("Add member", key="tb_inv_go", type="primary", use_container_width=True):
                    if nm_i.strip() and rl_i:
                        members.append({"name": nm_i.strip(), "relation": rl_i})
                        save_user(u)
                        st.toast("Member added.")
                        st.rerun()
                    else:
                        st.toast("Fill in name and relation.")
                st.caption("Invite emails are not sent in stage 1.")
            with st.popover(" ", key="tb_bell"):
                st.caption("Notifications")
                if demo_on():
                    st.markdown("**Crying detected** · 2:30 PM (demo)")
                    st.markdown("**Movement alert** · 4:05 PM (demo)")
                    st.caption("Demo items. Real alerts arrive in stage 2.")
                else:
                    st.caption("No notifications yet. Cry and movement alerts arrive in stage 2.")
            if st.button(" ", key="tb_moon"):
                prefs["dark"] = not dark
                save_user(u)
                st.rerun()
            if st.button(" ", key="tb_mute"):
                prefs["muted"] = not muted
                save_user(u)
                st.rerun()
            with st.popover((u["name"][:1] or "B").upper(), key="tb_avatar"):
                st.markdown(f"**{_h.escape(u['name'])}**")
                st.caption(st.session_state.email + (f" · {u.get('relation')}" if u.get("relation") else ""))
                if st.button("Settings", key="tb_acc_set", use_container_width=True):
                    go("settings")
                if st.button("Sign out", key="tb_acc_out", use_container_width=True):
                    st.session_state.clear()
                    st.rerun()


def page_head(title: str, sub: str = "", actions: list | None = None) -> None:
    sub = ""  # no explanatory line under page titles
    if not actions:
        st.markdown(f'<div class="h1">{title}</div><div class="hsub">{sub}</div>', unsafe_allow_html=True)
        return
    cols = st.columns([8] + [1.25] * len(actions))
    cols[0].markdown(f'<div class="h1">{title}</div><div class="hsub">{sub}</div>', unsafe_allow_html=True)
    for col, (label, key, primary, msg) in zip(cols[1:], actions):
        if col.button(label, key=key, type="primary" if primary else "secondary", use_container_width=True):
            st.toast(msg)


def demo_on() -> bool:
    if "demo_p" not in st.session_state and os.environ.get("SBM_DEMO_DEFAULT"):
        st.session_state["demo_p"] = True
    return bool(st.session_state.get("demo_p"))


def thumb_svg(kind: str = "calm") -> str:
    fill = {"cry": "#F6DADA", "warn": "#F7E7CE", "calm": "#E7EFE9"}[kind]
    body = {"cry": "#D9A9A9", "warn": "#D9BE95", "calm": "#B9CBBB"}[kind]
    return (f'<svg viewBox="0 0 58 40" width="100%" height="100%"><rect width="58" height="40" fill="{fill}"/>'
            f'<rect x="8" y="9" width="42" height="24" rx="3" fill="none" stroke="#B9A98F" stroke-width="1.4"/>'
            f'<ellipse cx="29" cy="24" rx="11" ry="7" fill="{body}"/><circle cx="29" cy="19" r="4.6" fill="{body}"/></svg>')


# ---------------------------------------------------------------- setup screens
def setup_brand() -> None:
    st.markdown(f'<div class="setup-brand"><img src="data:image/png;base64,{logo_b64()}"><b>Smart Baby Monitor</b></div>', unsafe_allow_html=True)


def steps_html(n: int, acc: str) -> str:
    bars = "".join(f'<i style="background:{acc if i < n else "#E1E5EB"}"></i>' for i in range(3))
    return f'<div class="steps">{bars}</div><div class="stepl">Step {n} of 3</div>'


def field_icons(items: dict) -> None:
    css = "".join(f'.st-key-{k} [data-testid=stTextInputRootElement]{{position:relative}}'
                  f'.st-key-{k} [data-testid=stTextInputRootElement]::before{{content:"";position:absolute;left:14px;top:50%;transform:translateY(-50%);width:18px;height:18px;background:{uri(ic, "#8A93A3", 1.7)} center/contain no-repeat;z-index:5;pointer-events:none}}'
                  f'.st-key-{k} input{{padding-left:42px!important}}' for k, ic in items.items())
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    st.markdown(BTN_CSS, unsafe_allow_html=True)


def snote(ic: str, text: str) -> None:
    st.markdown(f'<div class="snote">{icon(ic, 15, "#6B7585", 1.8)}{text}</div>', unsafe_allow_html=True)


AUTOFILL_SYNC = """<script>
try{(function(){
  const doc = parent.document;
  function commit(el){
    try{
      if(doc.activeElement === el) return;
      el.dataset.sbmSynced = el.value;
      el.focus();
      const d = Object.getOwnPropertyDescriptor(parent.HTMLInputElement.prototype, 'value').set;
      d.call(el, el.value);
      el.dispatchEvent(new Event('input', {bubbles:true}));
      el.blur();
    }catch(e){}
  }
  function scan(){
    doc.querySelectorAll('[data-testid=stTextInput] input').forEach(el=>{
      if(el.value && el.matches(':-webkit-autofill') && el.dataset.sbmSynced !== el.value) commit(el);
    });
  }
  const t = setInterval(scan, 700);
  setTimeout(()=>clearInterval(t), 45000);
})();}catch(e){}
</script>"""


def screen_auth() -> None:
    p = palette(None)
    inject_css(p, shell=False)
    field_icons({"su_name": "user-round", "su_email": "mail", "su_pw": "lock", "si_email": "mail", "si_pw": "lock"})
    _, mid, _ = st.columns([1, 1.45, 1])
    mode = st.session_state.get("auth_mode", "create")
    with mid:
        setup_brand()
        with st.container(key="setup_auth"):
            if mode == "create":
                st.markdown(steps_html(1, p["acc"]) + '<div class="setup-h">Create account</div><div class="setup-s">Your own login for this app.</div>', unsafe_allow_html=True)
                with st.container(key="su_row1"):
                    c_name, c_rel = st.columns(2)
                    with c_name:
                        name = st.text_input("Your name", placeholder="Full name", key="su_name")
                        fld_err("su_name", name)
                    with c_rel:
                        rel = st.selectbox("Who are you to the child?", ["Mom", "Dad", "Other"], index=None, placeholder="Choose one", key="su_rel", help="You can invite members later.")
                        fld_err("su_rel", rel)
                rel_other = ""
                if rel == "Other":
                    rel_other = st.text_input("Your relation", placeholder="e.g. Grandma", key="su_rel_other")
                    fld_err("su_rel_other", rel_other)
                email = st.text_input("Email", placeholder="name@example.com", key="su_email")
                fld_err("su_email", email)
                pw = st.text_input("Password", type="password", key="su_pw", placeholder="At least 8 characters", help="At least 8 characters.")
                fld_err("su_pw", pw)
                go_ = st.button("Create account", type="primary", use_container_width=True, key="su_go")
                if go_:
                    e = {}
                    if not name.strip():
                        e["su_name"] = "Please fill in your name."
                    if not email.strip():
                        e["su_email"] = "Please fill in your email."
                    elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email.strip()):
                        e["su_email"] = "This email does not look right."
                    if not pw:
                        e["su_pw"] = "Please fill in a password."
                    elif len(pw) < 8:
                        e["su_pw"] = "The password needs at least 8 characters."
                    if not rel:
                        e["su_rel"] = "Please choose one."
                    elif rel == "Other" and not rel_other.strip():
                        e["su_rel_other"] = "Please fill in your relation."
                    if e:
                        show_errs(e)
                    else:
                        err = create_user(name, email, pw, (rel_other.strip() if rel == "Other" and rel_other.strip() else rel))
                        if err:
                            show_errs({"su_email": err})
                        else:
                            st.session_state.pop("errs", None)
                            st.session_state.email = email.strip().lower()
                            st.session_state.stage = "profile"
                            st.rerun()
                if st.button("Already have an account? Sign in", key="to_signin", type="tertiary"):
                    st.session_state.auth_mode = "signin"
                    st.session_state.pop("errs", None)
                    st.rerun()
            else:
                st.markdown('<div class="setup-h">Sign in</div><div class="setup-s">Welcome back.</div>', unsafe_allow_html=True)
                email = st.text_input("Email", placeholder="name@example.com", key="si_email")
                fld_err("si_email", email)
                pw = st.text_input("Password", type="password", key="si_pw", placeholder="Your password")
                fld_err("si_pw", pw)
                go_ = st.button("Sign in", type="primary", use_container_width=True, key="si_go")
                if go_:
                    e = {}
                    if not email.strip():
                        e["si_email"] = "Please fill in your email."
                    if not pw:
                        e["si_pw"] = "Please fill in your password."
                    if e:
                        set_errs(e)
                    if check_login(email, pw):
                        st.session_state.pop("errs", None)
                        st.session_state.email = email.strip().lower()
                        st.session_state.stage = "app" if user()["children"] else "profile"
                        st.rerun()
                    else:
                        show_errs({"si_pw": "bad_login"})
                if st.button("New here? Create account", key="to_create", type="tertiary"):
                    st.session_state.auth_mode = "create"
                    st.session_state.pop("errs", None)
                    st.rerun()
    import streamlit.components.v1 as _ca
    _ca.html(AUTOFILL_SYNC, height=0)


def screen_profile() -> None:
    adding = st.session_state.get("adding_child", False)
    # widget state does not survive unmounting on the camera step, so restore the
    # saved draft into the fields when the user comes back; otherwise the form is
    # empty and Continue fails validation
    _d = st.session_state.get("draft_child")
    if _d:
        st.session_state.setdefault("pf_name", _d["name"])
        st.session_state.setdefault("pf_age", _d["age"])
        st.session_state.setdefault("unit", _d["unit"])
        st.session_state.setdefault("pf_allergy", _d["allergy_note"])
        st.session_state.setdefault("pf_gender", _d["gender"])
    gender = st.session_state.setdefault("pf_gender", "boy")
    p = palette(gender)
    inject_css(p, shell=False, pick=gender)
    _, mid, _ = st.columns([1, 1.45, 1])
    with mid:
        setup_brand()
        with st.container(key="setup_profile"):
            st.markdown(steps_html(2, p["acc"]) + '<div class="setup-h">Child profile</div><div class="setup-s">Tell the app about your child.</div>', unsafe_allow_html=True)
            name = st.text_input("Child's name", placeholder="e.g. Omar", key="pf_name")
            fld_err("pf_name", name)
            c1, c2 = st.columns([1, 1.6])
            age = c1.number_input("Age", min_value=0, max_value=60, value=8, step=1, key="pf_age")
            with c2:
                st.markdown('<div class="agesp" style="height:29px"></div>', unsafe_allow_html=True)
                unit = st.radio("Unit", ["months", "years"], horizontal=True, label_visibility="collapsed", key="unit")
            st.markdown('<div style="font-size:12.5px;font-weight:650;color:#3C4655;margin:4px 0 6px">Boy or girl</div>', unsafe_allow_html=True)
            b1, b2 = st.columns(2)
            if b1.button("**Boy**", key="pick_boy", use_container_width=True):
                st.session_state.pf_gender = "boy"
                st.rerun()
            if b2.button("**Girl**", key="pick_girl", use_container_width=True):
                st.session_state.pf_gender = "girl"
                st.rerun()
            allergy = st.text_area("Allergy note (optional)", placeholder="e.g. Egg allergy, per the doctor", height=90, key="pf_allergy")
            snote("info", "Written note only, the app does not detect allergies.")
            k1, k2 = st.columns([1, 2.6])
            if k1.button("Back", key="pf_back", use_container_width=True):
                if adding:
                    st.session_state.adding_child = False
                    st.session_state.stage = "app"
                else:
                    st.session_state.clear()
                st.rerun()
            if k2.button("Continue", type="primary", use_container_width=True, key="pf_go"):
                if not name.strip():
                    set_errs({"pf_name": "Please fill in the child's name."})
                else:
                    st.session_state.pop("errs", None)
                    st.session_state.draft_child = {"id": secrets.token_hex(4), "name": name.strip(), "age": int(age), "unit": unit,
                                                    "gender": gender, "allergy_note": allergy.strip(), "source": None}
                    st.session_state.stage = "camera"
                    st.rerun()


def _test_cctv(url: str):
    """Try to read one frame from an RTSP/MJPEG stream. Returns (ok, frame_rgb)."""
    try:
        import cv2
    except Exception:
        return False, None
    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "timeout;4000000"
    cap = None
    try:
        cap = cv2.VideoCapture(url, cv2.CAP_FFMPEG)
        if not cap.isOpened():
            return False, None
        okf, frame = cap.read()
        if not okf or frame is None:
            return False, None
        return True, cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    except Exception:
        return False, None
    finally:
        try:
            if cap is not None:
                cap.release()
        except Exception:
            pass


def _cctv_test_ui(key: str) -> None:
    url = st.text_input("Camera stream address", placeholder="rtsp://192.168.1.50:554/stream1", key=f"{key}_cctv_url")
    snote("info", "Most home cameras share their picture as an RTSP or MJPEG stream address. You can usually find it in the camera's own app or manual (look for 'stream', 'RTSP' or 'ONVIF'). The app must run on the same network as the camera, so this works when the app is self-hosted at home. The hosted demo cannot reach a camera behind your home router.")
    if url.strip() and st.button("Test connection", key=f"{key}_cctv_test"):
        with st.spinner("Trying to reach the camera..."):
            okc, frame = _test_cctv(url.strip())
        if okc:
            st.image(frame, caption="Connected. One frame from the camera.")
        else:
            st.error("Could not reach a camera at that address. Check the address, and that this app is running on the camera's network.")


def screen_camera() -> None:
    d = st.session_state.draft_child
    p = palette(d["gender"])
    src = st.session_state.setdefault("cam_src", "webcam")
    inject_css(p, shell=False, src=src)
    _, mid, _ = st.columns([1, 1.5, 1])
    with mid:
        setup_brand()
        with st.container(key="setup_camera"):
            st.markdown(steps_html(3, p["acc"]) + '<div class="setup-h">Connect camera</div><div class="setup-s">Pick where the picture comes from, then test it.</div>', unsafe_allow_html=True)
            for key, label in (("webcam", "**Laptop webcam**  \nUses this laptop's camera"),
                               ("phone", "**Phone as camera**  \nUse a phone on the same Wi-Fi"),
                               ("cctv", "**Home camera (CCTV/IP)**  \nCamera's stream address"),
                               ("file", "**Video file**  \nUse a recorded clip")):
                if st.button(label, key=f"src_{key}", use_container_width=True):
                    st.session_state.cam_src = key
                    st.rerun()
                if key == "webcam" and src == "webcam":
                    snote("shield-check", "Your browser will ask to allow the camera. Choose Allow.")
            st.markdown('<div style="font-size:12.5px;font-weight:650;color:#3C4655;margin:10px 0 6px">Test preview</div>', unsafe_allow_html=True)
            ok, up = True, None
            if src == "webcam":
                st.camera_input("Camera test", label_visibility="collapsed")
                st.caption("Optional in stage 1: take a test picture, or just continue.")
            elif src == "phone":
                st.camera_input("Phone camera test", label_visibility="collapsed", key="cam_phone")
                st.caption("Open this app on your phone with the same link and sign in: the test then uses the phone's camera. On a laptop it uses the laptop camera. Stage 1 takes a test picture; monitoring replays analysed clips.")
            elif src == "cctv":
                _cctv_test_ui("cam")
            else:
                up = st.file_uploader("Video file", type=VIDEO_TYPES, label_visibility="collapsed")
                sample = ROOT / "sample" / "test_clip.mp4"
                if up:
                    st.video(up.getvalue())
                elif sample.exists():
                    st.video(str(sample))
                    st.caption("Generated test clip. Use a public or test video, not private footage.")
            k1, k2 = st.columns([1, 1])
            if k1.button("Back", key="cam_back", use_container_width=True):
                st.session_state.stage = "profile"
                st.rerun()
            if k2.button("Continue", type="primary", use_container_width=True, key="cam_go"):
                u = user()
                d["source"] = src
                u["children"].append(d)
                save_user(u)
                st.session_state.child_idx = len(u["children"]) - 1
                for k in ("draft_child", "pf_gender", "pf_name", "pf_age", "pf_allergy", "cam_src"):
                    st.session_state.pop(k, None)
                st.session_state.adding_child = False
                if src == "file" and up:
                    save_upload(d["id"], up.name, up.getvalue())
                st.session_state.page = "live"
                st.session_state.stage = "app"
                st.rerun()


# ---------------------------------------------------------------- main app
DEMO_UPLOADS = [
    ("crib_saturday_morning.mp4", "28 Nov 2026 · 06:15 · 00:19 · 16 MB · 2 events", "analysed", "warn"),
    ("crib_friday_night.mp4", "27 Nov 2026 · 22:40 · 00:28 · 24 MB · 4 events", "analysed", "cry"),
    ("crib_thursday.mp4", "26 Nov 2026 · 23:05 · 00:31 · 27 MB · 3 events", "analysed", "cry"),
    ("nap_afternoon.mp4", "27 Nov 2026 · 14:20 · 01:04 · 58 MB · analysing, 64%", "analysing", "calm"),
    ("test_clip_living_room.mov", "25 Nov 2026 · 18:02 · 00:12 · 9 MB · not analysed yet", "waiting", "calm"),
]
DEMO_DAYS = [("FRI", "27 Nov", "2 clips · 4 events", "crib_friday_night.mp4 + 1 more · 00:47 of video", ["cry", "warn", "warn", "warn"], [("2 cry", "cry"), ("2 movement", "warn")]),
             ("THU", "26 Nov", "1 clip · 3 events", "crib_thursday.mp4 · 00:31 of video", ["cry", "warn", "warn"], [("1 cry", "cry"), ("2 movement", "warn")]),
             ("WED", "25 Nov", "3 clips · 7 events", "crib_wednesday_a.mp4 + 2 more · 01:12 of video", ["warn", "cry", "warn", "warn"], [("2 cry", "cry"), ("5 movement", "warn")]),
             ("TUE", "24 Nov", "1 clip · 2 events", "crib_tuesday.mp4 · 00:22 of video", ["warn", "warn"], [("2 movement", "warn")])]
DEMO_EVENTS = [("03:10", "Cry", "0:42 · confidence 0.91 · crib_friday_night.mp4", "cry", ""),
               ("04:20", "Stood up", "0:11 · confidence 0.78 · crib_friday_night.mp4", "warn", "corrected"),
               ("05:02", "Near the edge", "0:08 · confidence 0.66 · crib_friday_night.mp4", "warn", ""),
               ("06:40", "Left the crib", "0:15 · confidence 0.83 · crib_friday_night.mp4", "warn", "")]


def demo_badge() -> str:
    return '<span class="demo-badge">Demo data</span>' if demo_on() else ""


@st.dialog("Add child")
def add_child_dialog() -> None:
    step = st.session_state.get("ac_step", 1)
    # same restore as the onboarding wizard: field widget state is lost while the
    # camera step is mounted, so refill from the saved draft on Back
    _d = st.session_state.get("ac_draft")
    if step == 1 and _d:
        st.session_state.setdefault("ac_name", _d["name"])
        st.session_state.setdefault("ac_age", _d["age"])
        st.session_state.setdefault("unit", _d["unit"])
        st.session_state.setdefault("ac_allergy", _d["allergy_note"])
        st.session_state.setdefault("ac_gender", _d["gender"])
    g = st.session_state.setdefault("ac_gender", "boy")
    acc = palette(g)["acc"]
    dlg_css = ""
    for _k in ("boy", "girl"):
        _pp = palette(_k)
        _on = g == _k
        dlg_css += (f'.st-key-pick_ac{_k} button{{border:{"2px" if _on else "1.5px"} solid {_pp["acc"] if _on else "#DDE1E8"};background:{_pp["tint"] if _on else "#fff"}}}'
                    f'.st-key-pick_ac{_k} button::before{{background:{_pp["acc"]} {uri("baby", "#fff")} center/20px no-repeat}}'
                    f'.st-key-pick_ac{_k} button::after{{{"background:" + _pp["acc"] + " " + uri("check", "#fff", 3) + " center/13px no-repeat;border:none" if _on else "border:1.5px solid #C3CBD6;background:#fff"}}}')
    _sbg = '#E3EAF2' if acc == NAVY else '#F6E1EA'
    _sfg = '#2B4560' if acc == NAVY else palette(g)['dark']
    st.markdown(f'<style>{dlg_css}[data-testid=stDialog] [data-testid=stBaseButton-primary],[data-testid=stDialog] [data-testid=stBaseButton-primary]:hover{{background:{acc};border-color:{acc}}}.st-key-ac_cancel button{{background:{_sbg}!important;border-color:{_sbg}!important;color:{_sfg}!important}}</style>', unsafe_allow_html=True)
    bars = "".join(f'<i style="background:{acc if i < step else "#E1E5EB"}"></i>' for i in range(2))
    st.markdown(f'<div class="steps">{bars}</div><div class="stepl">Step {step} of 2</div>', unsafe_allow_html=True)
    if step == 1:
        st.markdown('<div class="setup-h">Child profile</div><div class="setup-s">Tell the app about your child.</div>', unsafe_allow_html=True)
        name = st.text_input("Child's name", placeholder="e.g. Omar", key="ac_name")
        fld_err("ac_name", name)
        c1, c2 = st.columns([1, 1.6])
        age = c1.number_input("Age", min_value=0, max_value=60, value=8, step=1, key="ac_age")
        with c2:
            st.markdown('<div class="agesp" style="height:29px"></div>', unsafe_allow_html=True)
            unit = st.radio("Unit", ["months", "years"], horizontal=True, label_visibility="collapsed", key="unit")
        st.markdown('<div style="font-size:12.5px;font-weight:650;color:#3C4655;margin:4px 0 6px">Boy or girl</div>', unsafe_allow_html=True)
        b1, b2 = st.columns(2)
        if b1.button("**Boy**", key="pick_acboy", use_container_width=True):
            st.session_state.ac_gender = "boy"; st.rerun(scope="fragment")
        if b2.button("**Girl**", key="pick_acgirl", use_container_width=True):
            st.session_state.ac_gender = "girl"; st.rerun(scope="fragment")
        allergy = st.text_area("Allergy note (optional)", placeholder="e.g. Egg allergy, per the doctor", height=80, key="ac_allergy")
        snote("info", "Written note only, the app does not detect allergies.")
        k1, k2 = st.columns([1, 1])
        if k1.button("Cancel", key="ac_cancel", use_container_width=True):
            st.session_state.pop("errs", None); st.rerun()
        if k2.button("Continue", type="primary", use_container_width=True, key="ac_go"):
            if not name.strip():
                st.session_state["errs"] = {"ac_name": "Please fill in the child's name."}
                st.rerun(scope="fragment")
            st.session_state.pop("errs", None)
            st.session_state.ac_draft = {"id": secrets.token_hex(4), "name": name.strip(), "age": int(age), "unit": unit,
                                         "gender": g, "allergy_note": allergy.strip(), "source": None}
            st.session_state.ac_step = 2
            st.rerun(scope="fragment")
    else:
        d = st.session_state.ac_draft
        src = st.session_state.setdefault("ac_src", "webcam")
        st.markdown('<div class="setup-h">Connect camera</div><div class="setup-s">Pick where the picture comes from, then test it.</div>', unsafe_allow_html=True)
        for key, label in (("webcam", "Laptop webcam · uses this laptop's camera"), ("phone", "Phone as camera · same Wi-Fi"), ("cctv", "Home camera (CCTV/IP) · camera's stream address"), ("file", "Video file · use a recorded clip")):
            if st.button(("✓ " if src == key else "") + label, key=f"ac_src_{key}", use_container_width=True, type="primary" if src == key else "secondary"):
                st.session_state.ac_src = key; st.rerun(scope="fragment")
        ok, up = True, None
        if src == "webcam":
            snote("shield-check", "Your browser will ask to allow the camera. Choose Allow.")
            ok = st.camera_input("Camera test", label_visibility="collapsed", key="ac_cam") is not None
            if not ok:
                st.caption("Take a test picture to continue.")
        elif src == "phone":
            st.camera_input("Phone camera test", label_visibility="collapsed", key="ac_phone")
            st.caption("Optional: open this app on your phone with the same link and sign in, and the test uses the phone's camera. On a laptop it uses the laptop camera.")
        elif src == "cctv":
            _cctv_test_ui("ac")
        else:
            up = st.file_uploader("Video file", type=VIDEO_TYPES, label_visibility="collapsed", key="ac_file")
            sample = ROOT / "sample" / "test_clip.mp4"
            if up:
                st.video(up.getvalue())
            elif sample.exists():
                st.video(str(sample))
                st.caption("Generated test clip. Use a public or test video, not private footage.")
        k1, k2 = st.columns([1, 1])
        if k1.button("Back", key="ac_back", use_container_width=True):
            st.session_state.ac_step = 1; st.rerun(scope="fragment")
        if k2.button("Add child", type="primary", use_container_width=True, key="ac_done", disabled=not ok):
            u = user()
            d["source"] = src
            u["children"].append(d)
            save_user(u)
            st.session_state.child_idx = len(u["children"]) - 1
            if src == "file" and up:
                save_upload(d["id"], up.name, up.getvalue())
            for k in ("ac_draft", "ac_step", "ac_gender", "ac_src", "ac_name", "ac_age", "ac_allergy"):
                st.session_state.pop(k, None)
            st.session_state.page = "live"
            st.rerun()


def sidebar(u: dict, child: dict, page: str) -> None:
    ch = u["children"]
    idx = st.session_state.get("child_idx", 0)
    pc = palette(child["gender"])
    with st.sidebar:
        st.markdown(f'<div class="sb-logo"><img src="data:image/png;base64,{logo_b64()}"><div><div class="nm">Smart Baby Monitor</div><div class="nv">Student prototype</div></div></div>', unsafe_allow_html=True)
        with st.container(key="kidwrap"):
            st.markdown(f'<div class="kid"><span class="dotc" style="background:{pc["tint"]}">{icon("baby", 18, pc["acc"])}</span>'
                        f'<div><div class="t1">{child["name"]}</div><div class="t2">{child["gender"].title()} · Child {idx + 1} of {len(ch)}</div></div>'
                        f'<span class="chev">{icon("chevrons-up-down", 16, "#6B7585")}</span></div>', unsafe_allow_html=True)
            with st.popover(" ", use_container_width=True):
                for i, c in enumerate(ch):
                    g = "g" if c["gender"] == "girl" else "b"
                    sel = "sel" if i == idx else "opt"
                    if st.button(f"**{c['name']}**  \n{c['gender'].title()}", key=f"kid{sel}_{g}_{i}", use_container_width=True):
                        st.session_state.child_idx = i
                        st.rerun()
                if st.button("Add child", key="kidadd_x", use_container_width=True):
                    for k in ("ac_draft", "ac_gender", "ac_src", "ac_name", "ac_age", "ac_allergy", "errs"):
                        st.session_state.pop(k, None)
                    st.session_state.ac_step = 1
                    import streamlit.components.v1 as _c2
                    _c2.html("<script>const d=parent.document;d.body.dispatchEvent(new MouseEvent('mousedown',{bubbles:true}));d.body.click();d.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',keyCode:27,bubbles:true}));</script>", height=0)
                    add_child_dialog()
        for key, label, _ in NAV:
            if st.button(label, key=f"nav_{key}", use_container_width=True):
                go(key)
        st.markdown('<div style="height:10px"></div>', unsafe_allow_html=True)
        _ms = st.session_state.get("mon")
        _mon = bool(_ms) and not _ms.get("ended")
        st.markdown(f'<div class="sb-foot"><div class="sb-status"><i style="background:{"#2F8F5B" if _mon else "#D64545"}"></i><span>{"Monitoring" if _mon else "Monitoring stopped"}</span></div></div>', unsafe_allow_html=True)
        if st.button("Settings", key="nav_settings", use_container_width=True):
            go("settings")


def live_events(child: dict) -> list[dict]:
    """Every analysed event for this child, newest first, with its wall-clock time.

    Events are stored per clip relative to the clip start, so the clip's upload
    time is the anchor that puts them on the clock.
    """
    ana = load_analysis(child["id"])
    out: list[dict] = []
    for u in list_uploads(child["id"]):
        res = ana.get(u["name"]) or {}
        try:
            base = datetime.fromisoformat(str(u.get("uploaded")))
        except Exception:
            base = datetime.fromtimestamp(u["path"].stat().st_mtime)
        for ev in res.get("events", []):
            try:
                t = base + timedelta(seconds=float(ev.get("start") or 0))
            except Exception:
                continue
            out.append({"t": t, "type": ev.get("type") or "", "start": ev.get("start"),
                        "end": ev.get("end"), "clip": u["name"], "snapshot": ev.get("snapshot")})
    out.sort(key=lambda e: e["t"], reverse=True)
    return out


def mon_session(child: dict) -> dict | None:
    return st.session_state.get("mon")


def start_monitoring(child: dict) -> None:
    """Open a monitoring session on the most recent analysed clip."""
    ups = list_uploads(child["id"])
    if not ups:
        st.session_state["mon_note"] = "Add a clip in Uploads first, then monitoring can run on it."
        return
    clip = ups[0]
    res = (load_analysis(child["id"]) or {}).get(clip["name"]) or {}
    if not res:
        with st.spinner("Analysing the clip first..."):
            res = analyze_new_upload(child["id"], clip["name"]) or {}
    try:
        base = datetime.fromisoformat(str(clip.get("uploaded")))
    except Exception:
        base = datetime.fromtimestamp(clip["path"].stat().st_mtime)
    evs = sorted(res.get("events", []), key=lambda e: float(e.get("start") or 0))
    dur = float(res.get("duration") or 0) or 12.0
    st.session_state["mon"] = {"clip": clip["name"], "path": str(clip["path"]), "base": base,
                               "t0": time.time(), "duration": dur, "events": evs, "ended": False}
    st.session_state.pop("mon_note", None)


def stop_monitoring() -> None:
    st.session_state.pop("mon", None)


def mon_elapsed(mon: dict) -> float:
    return max(0.0, min(time.time() - mon["t0"], float(mon.get("duration") or 12.0)))


def mon_rows(child: dict, mon: dict | None) -> list[dict]:
    """Events the session has reached so far, newest first."""
    if not mon:
        return live_events(child)
    el = mon_elapsed(mon)
    rows = []
    for e in mon.get("events", []):
        if float(e.get("start") or 0) <= el:
            rows.append({"t": mon["base"] + timedelta(seconds=float(e.get("start") or 0)),
                         "type": e.get("type") or "", "clip": mon["clip"]})
    rows.sort(key=lambda r: r["t"], reverse=True)
    return rows


def kpi_html(child: dict, rows: list[dict], mon: dict | None) -> str:
    now = datetime.now()
    # Counters cover every analysed clip for this child (uploads and live replays),
    # not only the rows the current session has reached, so an analysed cry always counts.
    all_rows = live_events(child)
    cries_today = sum(1 for e in all_rows if e["type"] == "cry" and e["t"].date() == now.date())
    last24 = [e for e in all_rows if now - e["t"] <= timedelta(hours=24)]
    last = rows[0] if rows else (all_rows[0] if all_rows else None)
    if last:
        last_val = f'{last["t"].strftime("%H:%M")} <small>{_h.escape(ev_label(last["type"]).lower())}</small>'
        last_note = _h.escape(last["clip"])
    else:
        last_val, last_note = "— <small>none yet</small>", "Live and recorded"
    if mon and not mon.get("ended"):
        left = float(mon.get("duration") or 0) - mon_elapsed(mon)
        mon_val = '<span style="color:#2F8F5B">Live</span>'
        mon_note = f'{int(max(0, left))}s left of this clip'
    elif mon:
        mon_val, mon_note = "Finished", "That clip has finished"
    else:
        mon_val, mon_note = "Stopped", "Camera and microphone off"
    cards = [("Cries today", str(cries_today),
              "No crying recorded" if not cries_today else ("1 cry recorded" if cries_today == 1 else f"{cries_today} cries recorded")),
             ("Last event", last_val, last_note),
             ("Monitoring", mon_val, mon_note),
             ("Events in 24 h", str(len(last24)),
              "Nothing to review" if not last24 else ("1 event to review" if len(last24) == 1 else f"{len(last24)} events to review"))]
    out = ""
    for lab, val, note in cards:
        out += f'<div class="card kpi"><div class="lab">{lab}</div><div class="val">{val}</div><div class="note">{note}</div></div>'
    return out


MERGE_GAP_S = 2.0  # same-type events this close belong to one episode


def merge_events(evs: list[dict]) -> list[dict]:
    """Nearby same-type events collapse into one range (start of the first
    to end of the last), keeping the highest confidence, even when another
    event type overlaps the gap. Presentation only; the stored analysis is
    never changed."""
    out: list[dict] = []
    for e in sorted(evs, key=lambda x: x["start"]):
        # merge into the open episode of the same type even when another type
        # overlaps in between (cry 1-3, movement 2-4, cry 4-7 -> cry 1-7)
        tgt = next((o for o in reversed(out) if o["type"] == e["type"]), None)
        if tgt is not None and e["start"] - tgt["end"] <= MERGE_GAP_S:
            tgt["end"] = max(tgt["end"], e["end"])
            tgt["confidence"] = round(max(tgt.get("confidence", 0), e.get("confidence", 0)), 2)
        else:
            out.append(dict(e))
    return out


def events_html(rows: list[dict]) -> str:
    if not rows:
        return ('<div class="sect">Last events <span class="m">newest first</span></div>'
                '<div class="empty" style="padding:22px 20px"><div class="sm">No events yet. When the baby cries or moves in a risky way, the event shows up here with its time and a snapshot.</div></div>')
    body = ""
    for e in rows[:6]:
        body += (f'<div class="tlrow"><div style="flex:1;min-width:0"><div class="nm">{_h.escape(ev_label(e["type"]))}</div>'
                 f'<div class="meta">{e["t"].strftime("%a %d %b, %H:%M")} · {_h.escape(e["clip"])}</div></div></div>')
    return '<div class="sect">Last events <span class="m">newest first</span></div>' + body


def _kpi_body(child: dict) -> None:
    mon = mon_session(child)
    if mon and not mon.get("ended") and mon_elapsed(mon) >= float(mon.get("duration") or 0) - 0.05:
        mon["ended"] = True
        st.session_state["mon"] = mon
    rows = mon_rows(child, mon)
    st.markdown(f'<div class="kpirow">{kpi_html(child, rows, mon)}</div>', unsafe_allow_html=True)


def _events_body(child: dict) -> None:
    rows = mon_rows(child, mon_session(child))
    with st.container(key="card_events"):
        st.markdown(events_html(rows), unsafe_allow_html=True)


@st.fragment(run_every=1.0)
def kpi_ticking(child: dict) -> None:
    """Stat cards, refreshed once a second while monitoring."""
    mon = st.session_state.get("mon")
    was_live = bool(mon) and not mon.get("ended")
    _kpi_body(child)
    if was_live and st.session_state.get("mon", {}).get("ended"):
        st.rerun()  # full rerun so the status card and sidebar switch to Finished


@st.fragment(run_every=1.0)
def events_ticking(child: dict) -> None:
    """Event feed, refreshed once a second while monitoring."""
    _events_body(child)


def page_live(child: dict) -> None:
    mon = mon_session(child)
    ups = list_uploads(child["id"])
    pc = palette(child["gender"])
    kpi_slot = st.container()
    left, right = st.columns([1.62, 1])
    with left:
        with st.container(key="card_cam"):
            st.markdown('<div class="sect">Camera <span class="m">crib camera</span></div>', unsafe_allow_html=True)
            src = child.get("source")
            if src == "webcam":
                st.camera_input("Webcam", label_visibility="collapsed")
                st.caption("Stage 1 webcam gives still pictures. Continuous live video comes with the monitoring stage.")
            elif src == "phone" and not mon:
                st.markdown(f'<div class="camph"><div><div style="width:44px;height:44px;border-radius:12px;background:{pc["tint"]};display:flex;align-items:center;justify-content:center;margin:0 auto">{icon("smartphone", 20, pc["acc"], 1.8)}</div><div style="font-size:13.5px;font-weight:600;margin-top:10px">Phone camera</div>'
                            '<div style="font-size:12px;color:#8A93A3;margin-top:5px">Stage 1 cannot stream the phone into the app. Start monitoring to replay the latest analysed clip.</div></div></div>', unsafe_allow_html=True)
            elif src == "cctv" and not mon:
                st.markdown(f'<div class="camph"><div><div style="width:44px;height:44px;border-radius:12px;background:{pc["tint"]};display:flex;align-items:center;justify-content:center;margin:0 auto">{icon("video", 20, pc["acc"], 1.8)}</div><div style="font-size:13.5px;font-weight:600;margin-top:10px">Home camera (CCTV/IP)</div>'
                            '<div style="font-size:12px;color:#8A93A3;margin-top:5px">Connects when this app runs on the camera\'s network (self-hosted). Start monitoring to replay the latest analysed clip.</div></div></div>', unsafe_allow_html=True)
            elif mon and Path(mon["path"]).exists():
                st.video(play_path(child["id"], mon["clip"], mon["path"]), autoplay=True, muted=True)
            elif ups and src == "file":
                st.video(play_path(child["id"], ups[0]["name"], ups[0]["path"]))
            else:
                st.markdown(f'<div class="camph"><div><div style="width:44px;height:44px;border-radius:12px;background:{pc["tint"]};display:flex;align-items:center;justify-content:center;margin:0 auto">{icon("video", 20, pc["acc"], 1.8)}</div><div style="font-size:13.5px;font-weight:600;margin-top:10px">Camera preview appears here</div>'
                            '<div style="font-size:12px;color:#8A93A3;margin-top:5px">Start monitoring, or analyse a recorded clip instead</div></div></div>', unsafe_allow_html=True)
    with right:
        with st.container(key="card_mon"):
            if mon:
                el = mon_elapsed(mon)
                done = bool(mon.get("ended"))
                head = "Session finished" if done else "Monitoring"
                col = "#5C6675" if done else "#2F8F5B"
                bg = "#EFF1F4" if done else "#E6F4EC"
                ic = "check" if done else "camera"
                note = ("That clip has finished. Counters above are final. Start again to replay it, or add a new clip."
                        if done else "Playing the most recent clip through the detector. A browser cannot stream a camera to the server, so monitoring replays the last analysed clip.")
                st.markdown(f'<div class="empty" style="padding:70px 10px 10px"><div style="width:44px;height:44px;border-radius:12px;background:{bg};display:flex;align-items:center;justify-content:center;margin-bottom:14px">{icon(ic, 20, col, 2.4)}</div>'
                            f'<div class="big" style="color:{col}">{head}</div><div class="sm">{note}</div></div>', unsafe_allow_html=True)
            else:
                st.markdown(f'<div class="empty" style="padding:70px 10px 10px"><div style="width:44px;height:44px;border-radius:12px;background:{pc["tint"]};display:flex;align-items:center;justify-content:center;margin-bottom:14px">{icon("pause", 20, pc["acc"], 2.4)}</div>'
                            '<div class="big">Nothing is being monitored</div><div class="sm">The camera and microphone are off. Start monitoring, or open Recorded to analyse a clip you already have.</div></div>', unsafe_allow_html=True)
            with st.container(horizontal=True, horizontal_alignment="center", gap="small", key="live_btns"):
                if mon and mon.get("ended"):
                    if st.button("Start again", type="primary", key="start_mon"):
                        start_monitoring(child)
                        st.rerun()
                elif mon:
                    if st.button("Stop monitoring", key="stop_mon"):
                        stop_monitoring()
                        st.rerun()
                else:
                    if st.button("Start monitoring", type="primary", key="start_mon"):
                        start_monitoring(child)
                        st.rerun()
                if st.button("Upload a clip", key="live_upload"):
                    go("uploads")
            if st.session_state.get("mon_note"):
                st.markdown(f'<div style="border-top:1px solid #EDEFF3;margin:24px -18px 0;padding:14px 18px;font-size:12px;color:#B5557C">{_h.escape(st.session_state["mon_note"])}</div>', unsafe_allow_html=True)
            elif mon:
                st.markdown(f'<div style="border-top:1px solid #EDEFF3;margin:24px -18px 0;padding:14px 18px;font-size:12px;color:#5C6675">Replaying {_h.escape(mon["clip"])}. Camera streaming arrives in a later stage.</div>', unsafe_allow_html=True)
    events_slot = st.container()
    if mon and not mon.get("ended"):
        with kpi_slot:
            kpi_ticking(child)
        with events_slot:
            events_ticking(child)
    else:
        with kpi_slot:
            _kpi_body(child)
        with events_slot:
            _events_body(child)


def uprow(name: str, meta: str, status: str, kind: str = "calm", intact: bool = True, img: str | None = None, selected: bool = False, del_slot: bool = False) -> str:
    chip = {"analysed": "calm", "analysing": "neutral", "waiting": "neutral", "stored": "neutral"}[status]
    lock = f'<span class="lockchip">{icon("lock", 11, "#7A8496", 2)}{"read-only" if intact else "check file"}</span>'
    thumb = (f'<img src="{img}" style="width:100%;height:100%;object-fit:cover;display:block">' if img
             else thumb_svg(kind))
    sel = "border-left:3px solid #3C5A78;background:#F3F6FA;" if selected else ""
    # reserve room at the row's right end for the delete control, so it sits
    # inside the row after the badges instead of overlapping them
    slot = '<span style="flex:0 0 30px"></span>' if del_slot else ""
    return (f'<div class="uprow" style="{sel}"><div class="thumb">{thumb}</div><div style="flex:1;min-width:0"><div class="nm">{name}</div><div class="mt">{meta}</div></div>'
            f'<span class="chip {chip}">{status}</span>{lock}{slot}</div>')


@st.dialog("Delete clip")
def del_clip_dialog(child: dict, name: str) -> None:
    st.markdown(f"Delete **{name}**? The file and its events are removed. This cannot be undone.")
    c1, c2 = st.columns(2)
    if c1.button("Cancel", key="updel_cancel", use_container_width=True):
        st.session_state.pop("up_del", None)
        st.rerun()
    if c2.button("Delete", type="primary", key="updel_ok", use_container_width=True):
        delete_upload(child["id"], name)
        if st.session_state.get("up_pick") == name:
            st.session_state.pop("up_pick", None)
        st.session_state.pop("up_del", None)
        st.toast("Clip deleted.")
        st.rerun()


def page_uploads(child: dict) -> None:
    if st.session_state.get("up_del"):
        del_clip_dialog(child, st.session_state.up_del)

    uh = st.columns([8, 2.6])
    uh[0].markdown(f'<div class="h1">Uploads{demo_badge()}</div><div class="hsub"></div>', unsafe_allow_html=True)
    with uh[1]:
        with st.container(horizontal=True, horizontal_alignment="right", gap="small", key="up_head_btns"):
            if st.button("Add clips", key="hd_add", type="primary"):
                add_clip_dialog(child)
    left, right = st.columns([1.75, 1])
    ups = list_uploads(child["id"])
    with left:
        with st.container(key="card_uplist"):
            n = len(DEMO_UPLOADS) if demo_on() else len(ups)
            st.markdown(f'<div class="sect">Uploaded videos <span class="m">{n} files</span></div>', unsafe_allow_html=True)
            if demo_on():
                rows = "".join(uprow(*r, del_slot=True) for r in DEMO_UPLOADS)
                st.markdown(f'<div style="margin:10px -18px 0">{rows}</div>', unsafe_allow_html=True)
            elif ups:
                ans = load_analysis(child["id"])
                names = [u["name"] for u in ups]
                pick0 = st.session_state.get("up_pick")
                if pick0 not in names:
                    pick0 = names[0]
                for i, u in enumerate(ups):
                    intact = bool(u["sha"]) and sha256(u["path"]) == u["sha"]
                    an = ans.get(u["name"])
                    if an is not None:
                        evs = merge_events(an.get("events", []))
                        cry = sum(1 for e in evs if e["type"] == "cry")
                        mov = sum(1 for e in evs if e["type"] == "movement")
                        chd = sum(1 for e in evs if e["type"] in ("stood_up", "near_edge", "left_crib", "danger", "fell"))
                        bits = ([f"{cry} cry"] if cry else []) + ([f"{mov} movement"] if mov else []) + ([f"{chd} child position"] if chd else [])
                        dur = f" · {fmt_t(an['duration'])}" if an.get("duration") else ""
                        meta = f"{u['uploaded'].replace('T', ' ')}{dur} · {u['size'] / 1e6:.1f} MB · {len(evs)} events" + (f" ({', '.join(bits)})" if bits else "")
                        row = uprow(u["name"], meta, "analysed", "cry" if cry else "calm", intact,
                                    img=poster_b64(child["id"], u), selected=(u["name"] == pick0), del_slot=True)
                    else:
                        row = uprow(u["name"], f"{u['uploaded'].replace('T', ' ')} · {u['size'] / 1e6:.1f} MB · not analysed yet", "stored", "calm", intact,
                                    img=poster_b64(child["id"], u), selected=(u["name"] == pick0), del_slot=True)
                    with st.container(key=f"upsel_{i}"):
                        st.markdown(row, unsafe_allow_html=True)
                        if st.button(u["name"], key=f"upselbtn_{i}"):
                            st.session_state.up_pick = u["name"]
                            st.rerun()
                        with st.container(key=f"updel_{i}"):
                            if st.button(":material/delete:", key=f"updelbtn_{i}", help="Delete this clip"):
                                st.session_state.up_del = u["name"]
                                st.rerun()
            else:
                st.markdown('<div class="empty"><div class="sm">Nothing here yet. Use Add clips above to add a public or test clip.</div></div>', unsafe_allow_html=True)
    with right:
        if demo_on():
            with st.container(key="card_updemo"):
                st.markdown(f'<div style="margin:-4px -18px 10px;height:130px;background:#EFE9E1;border-radius:12px 12px 0 0;display:flex;align-items:center;justify-content:center">{icon("play", 26, "#8A8274", 1.8)}</div>'
                            '<div style="font-size:14px;font-weight:650">crib_friday_night.mp4 <span class="lockchip" style="float:right">original</span></div>'
                            '<div style="display:grid;grid-template-columns:1fr 1fr;gap:4px 14px;font-size:12px;color:#5C6675;margin:10px 0">'
                            '<div>Size <b style="color:#12161F">24 MB</b></div><div>Length <b style="color:#12161F">00:28</b></div><div>Frame <b style="color:#12161F">1280 × 720</b></div><div>Uploaded <b style="color:#12161F">28 Nov, 22:41</b></div></div>'
                            f'<div style="font-size:12.5px;color:#2C7A52">{icon("check", 13, "#2C7A52", 2.4)} Unchanged since upload</div>'
                            '<div style="font-size:12.5px;font-weight:650;margin-top:12px">4 events read from this clip</div>'
                            '<div style="font-size:11.5px;color:#7A8496;margin-top:4px">00:06 Cry · 00:11 Stood up · 00:17 Cry · 00:21 Near the edge</div>'
                            '<div style="font-size:11.5px;color:#7A8496;margin:4px 0 18px">Demo data. The events are editable. The file is not.</div>', unsafe_allow_html=True)
        if ups and not demo_on():
            with st.container(key="card_uplay"):
                names = [u["name"] for u in ups]
                pick = st.session_state.get("up_pick")
                if pick not in names:
                    pick = names[0]
                u = ups[names.index(pick)]
                st.video(play_path(child["id"], u["name"], u["path"]))
                intact = bool(u["sha"]) and sha256(u["path"]) == u["sha"]
                st.markdown(f'<div style="font-size:12.5px;color:#2C7A52">{icon("check", 14, "#2C7A52", 2.4)} {"Unchanged since upload" if intact else "File changed since upload"}</div>', unsafe_allow_html=True)
                an = load_analysis(child["id"]).get(u["name"])
                if an is not None:
                    evs = merge_events(an.get("events", []))
                    if evs:
                        lines = " · ".join(f"{fmt_t(e['start'])} to {fmt_t(e['end'])} {ev_label(e['type'])}" for e in evs[:8])
                        st.markdown(f'<div style="font-size:12.5px;font-weight:650;margin-top:12px">{len(evs)} events read from this clip</div>'
                                    f'<div style="font-size:11.5px;color:#7A8496;margin-top:4px">{lines}</div>'
                                    '<div style="font-size:11.5px;color:#7A8496;margin:4px 0 18px">Read automatically from the clip. The file is not changed.</div>', unsafe_allow_html=True)
                    else:
                        st.markdown('<div style="font-size:12.5px;color:#7A8496;margin-top:12px">Analysed. No events found in this clip.</div>', unsafe_allow_html=True)
    note_card("upnote", "Nothing is uploaded anywhere: the file stays in this app's data folder on this laptop. Originals are saved read-only and checked against a fingerprint (sha256). Detection can make mistakes.")


def add_clip_ui(child: dict, key: str) -> None:
    rf = st.file_uploader("Drop a clip here, or click to choose", type=VIDEO_TYPES, accept_multiple_files=True, key=key + "_up")
    if rf and st.button("Save to Uploads", type="primary", use_container_width=True, key=key + "_save"):
        saved = [save_upload(child["id"], f.name, f.getvalue()) for f in rf]
        for nm in saved:
            with st.spinner(f"Analysing {nm} for cry, movement and the child in the frame..."):
                analyze_new_upload(child["id"], nm)
        st.toast(f"Saved {len(rf)} clip(s) to Uploads. Originals are read-only.")
        st.rerun()


@st.dialog("Add a clip", width="small")
def add_clip_dialog(child: dict) -> None:
    st.markdown('<style>[data-testid=stDialog] [role=dialog]>div:last-child{padding:8px 20px 20px!important}</style>', unsafe_allow_html=True)
    st.caption("Clips are copied into this app's local data folder. Nothing leaves the laptop.")
    add_clip_ui(child, "dlg")


def day_list(ups: list) -> list:
    if demo_on():
        return [("demo", d) for d in DEMO_DAYS]
    # Recorded is reserved for footage saved from live monitoring, day by day.
    # Stage 1 monitoring replays a clip and records nothing, and uploaded clips
    # live in Uploads only, so a real account has no Recorded days yet.
    return []


def day_nav(n: int, title: str, sub: str, rel: str) -> None:
    i = st.session_state.get("rec_idx", 0)
    # the back button gets its own row so it sits on the page's left content edge
    if st.button("‹ All recordings", key="rec_back"):
        st.session_state.rec_day = None; st.rerun()
    c = st.columns([5.6, 4.4])
    c[0].markdown(f'<div class="h1">{title}</div><div class="hsub">{sub}</div>', unsafe_allow_html=True)
    with c[1]:
        # one tight group with the same gap as every other button row on every page
        with st.container(horizontal=True, horizontal_alignment="right", gap="small", key="daynav"):
            if st.button("‹", key="dn_prev", disabled=i >= n - 1, help="Previous (older) day"):
                st.session_state.rec_idx = i + 1; st.rerun()
            st.markdown(f'<div class="daypill">{rel}</div>', unsafe_allow_html=True)
            if st.button("›", key="dn_next", disabled=i <= 0, help="Next (newer) day"):
                st.session_state.rec_idx = i - 1; st.rerun()
            if st.button("Add a clip", key="dn_add", type="primary"):
                add_clip_dialog(child_g)


def page_recorded(child: dict) -> None:
    global child_g
    child_g = child
    ups = list_uploads(child["id"])
    day = st.session_state.get("rec_day")
    dl = day_list(ups)
    if day and dl:
        i = min(st.session_state.get("rec_idx", 0), len(dl) - 1)
        kind, d = dl[i]
        if kind == "demo":
            dow, dd, h, meta, thumbs, chips = d
            title = f"{dow} {dd}"
        else:
            dt = datetime.fromisoformat(d[0]); title = f"{dt:%a} {dt.day} {dt:%b %Y}"
        if kind == "demo":
            rel = "Today" if i == 0 else ("Yesterday" if i == 1 else f"{dow.title()} {dd}")
        else:
            _dt0 = datetime.fromisoformat(d[0])
            _dd0 = (datetime.now().date() - _dt0.date()).days
            rel = "Today" if _dd0 == 0 else ("Yesterday" if _dd0 == 1 else title)
        day_nav(len(dl), title + demo_badge(), f"{i+1} of {len(dl)} days. Recorded events never mix with Live.", rel)
        left, right = st.columns([1.75, 1])
        # two cards: left lists this day's clips, right shows the selected one
        if kind == "demo":
            clips = [("crib_friday_night.mp4", "00:28 · 22:40 · 4 events", "analysed", "cry"),
                     ("crib_saturday_morning.mp4", "00:19 · 06:15 · 2 events", "analysed", "warn")] if i == 0 else []
            names = [c[0] for c in clips]
        else:
            clips = [(u["name"], None, None, None) for u in d[1]]
            names = [u["name"] for u in d[1]]
        pick = st.session_state.get("rec_pick")
        if pick not in names:
            pick = names[0] if names else None
        with left:
            with st.container(key="card_clips"):
                if (kind == "demo" and i == 0) or kind == "real":
                    st.markdown('<div class="sect">Clips on this day</div>', unsafe_allow_html=True)
                if kind == "demo" and i == 0:
                    for j, (nm, meta, stt, kk) in enumerate(clips):
                        sel = nm == pick
                        with st.container(key=f"recsel_{j}"):
                            st.markdown(uprow(nm, meta, stt, kk, selected=sel), unsafe_allow_html=True)
                            if st.button(nm, key=f"recselbtn_{j}"):
                                st.session_state.rec_pick = nm; st.rerun()
                elif kind == "real":
                    ans2 = load_analysis(child["id"])
                    for j, u in enumerate(d[1]):
                        an = ans2.get(u["name"])
                        if an is not None:
                            evs = an.get("events", [])
                            cry = any(e["type"] == "cry" for e in evs)
                            dur = f"{fmt_t(an['duration'])} · " if an.get("duration") else ""
                            row = uprow(u["name"], f"{dur}{u['size']//1024} KB · {len(evs)} events", "analysed", "cry" if cry else "calm",
                                        img=poster_b64(child["id"], u), selected=(u["name"] == pick))
                        else:
                            row = uprow(u["name"], f'{u["size"]//1024} KB', "stored",
                                        img=poster_b64(child["id"], u), selected=(u["name"] == pick))
                        with st.container(key=f"recsel_{j}"):
                            st.markdown(row, unsafe_allow_html=True)
                            if st.button(u["name"], key=f"recselbtn_{j}"):
                                st.session_state.rec_pick = u["name"]; st.rerun()
                else:
                    st.markdown('<div class="empty"><div class="sm">No recordings for this day</div></div>', unsafe_allow_html=True)
            if kind == "demo" and i == 0:
                with st.container(key="card_hours"):
                    hrs = [0.1,0.1,0.1,0.2,0.2,0.8,0.5,0.3,0.55,0.12,0.1,0.1,0.12,0.15,0.12,0.18,0.1,0.1,0.1,0.1,0.1,0.1,0.1,0.1]
                    col = {5:"#D64545",6:"#E69A2E",7:"#E69A2E",8:"#E69A2E"}
                    bars = "".join(f'<div style="flex:1;height:{int(h*70)}px;background:{col.get(j,"#E5E8EE")};border-radius:3px"></div>' for j, h in enumerate(hrs))
                    st.markdown('<div class="sect">When it happened <span class="m">per hour, this day · demo data</span></div>'
                                f'<div style="display:flex;align-items:flex-end;gap:4px;height:80px;margin-top:12px">{bars}</div>'
                                '<div style="display:flex;justify-content:space-between;font-size:11px;color:#8A93A3;margin-top:6px"><span>00</span><span>06</span><span>12</span><span>18</span><span>23</span></div>', unsafe_allow_html=True)
        with right:
            with st.container(key="card_recplay"):
                if pick is None:
                    st.markdown('<div class="empty" style="padding:16px 4px"><div class="sm">Select a recording to see it here</div></div>', unsafe_allow_html=True)
                elif kind == "demo":
                    st.markdown(f'<div style="margin:-4px -18px 10px;height:130px;background:#EFE9E1;border-radius:12px 12px 0 0;display:flex;align-items:center;justify-content:center">{icon("play", 26, "#8A8274", 1.8)}</div>'
                                f'<div style="font-size:14px;font-weight:650">{pick or ""} <span class="lockchip" style="float:right">original</span></div>', unsafe_allow_html=True)
                    if pick == "crib_friday_night.mp4":
                        erows = ""
                        for t, nm, meta2, k2, tag in DEMO_EVENTS:
                            tg = ' <span class="chip corr">corrected</span>' if tag else ""
                            erows += (f'<div class="tlrow {k2}"><span class="k"></span><span class="time">{t}</span>'
                                      f'<div style="flex:1"><div class="nm">{nm}{tg}</div><div class="meta">{meta2}</div></div></div>')
                        st.markdown(f'<div class="sect">What happened <span class="m">4 events · demo data</span></div><div class="tl" style="margin-top:8px">{erows}</div>', unsafe_allow_html=True)
                    else:
                        st.markdown('<div class="empty" style="padding:16px 4px"><div class="sm">Demo clip details are only filled for the Friday clip.</div></div>', unsafe_allow_html=True)
                elif kind == "real":
                    u0 = next(u for u in d[1] if u["name"] == pick)
                    st.video(play_path(child["id"], u0["name"], u0["path"]))
                    intact = bool(u0["sha"]) and sha256(u0["path"]) == u0["sha"]
                    st.markdown(f'<div style="font-size:12.5px;color:#2C7A52">{icon("check", 14, "#2C7A52", 2.4)} {"Unchanged since upload" if intact else "File changed since upload"}</div>', unsafe_allow_html=True)
                    an = load_analysis(child["id"]).get(pick)
                    revs = [{**e, "file": pick} for e in (an or {}).get("events", [])]
                    revs.sort(key=lambda e: e["start"])
                    if revs:
                        rows = ""
                        for e in revs:
                            k2 = ev_kind(e["type"])
                            nm = ev_label(e["type"])
                            _conf_label = {"cry": "cry probability", "movement": "movement probability", "stood_up": "stand-up probability"}.get(e["type"], "detector score")
                            conf = f" · {_conf_label} {e['confidence']}" if e.get("confidence") else ""
                            meta2 = f"{fmt_t(e['start'])} to {fmt_t(e['end'])}{conf}"
                            tg = ' <span class="chip corr">corrected</span>' if e.get("corrected") else ""
                            rows += (f'<div class="tlrow {k2}"><span class="k"></span><span class="time">{fmt_t(e["start"])}</span>'
                                     f'<div style="flex:1"><div class="nm">{nm}{tg}</div><div class="meta">{meta2}</div></div></div>')
                        st.markdown(f'<div class="sect">What happened <span class="m">{len(revs)} events</span></div><div class="tl" style="margin-top:8px">{rows}</div>', unsafe_allow_html=True)
                        st.markdown('<div class="m" style="font-size:12px;margin-top:4px">Cry probability is a YAMNet classifier output (AudioSet-calibrated, not crib-calibrated). Movement and stand-up probabilities are fitted on 10 open test clips; measured per-frame accuracy about 73% and 84%. Detector score is the YOLOX person score.</div>', unsafe_allow_html=True)
                        labels = [f"{fmt_t(e['start'])} to {fmt_t(e['end'])} {ev_label(e['type'])}" for e in revs]
                        nonce = st.session_state.get("rec_edit_nonce", 0)
                        epick = st.selectbox("Correct an event", [None] + list(range(len(revs))), format_func=lambda i2: "Correct an event..." if i2 is None else labels[i2], key=f"rec_edit_pick_{nonce}", label_visibility="collapsed")
                        if epick is not None:
                            st.session_state.rec_edit = revs[epick]
                        if st.session_state.get("rec_edit"):
                            edit_event_dialog(child["id"], st.session_state.rec_edit)
                    else:
                        st.markdown('<div class="empty" style="padding:16px 4px"><div class="sm">No events read from this clip yet.</div></div>', unsafe_allow_html=True)
        return
    hc = st.columns([6, 3.6])
    hc[0].markdown(f'<div class="h1">Recorded{demo_badge()}</div><div class="hsub"></div>', unsafe_allow_html=True)
    with hc[1]:
        with st.container(horizontal=True, horizontal_alignment="right", gap="small", key="rec_head_btns"):
            _ri = int(st.session_state.get("rec_idx", 0))
            prev_clicked = st.button("‹", key="dn_prev_hd", disabled=not dl or _ri >= len(dl) - 1, help="Older day")
            today_clicked = st.button("Today", key="hd_today")
            next_clicked = st.button("›", key="dn_next_hd", disabled=not dl or _ri <= 0, help="Newer day")
            addclip_clicked = demo_on() and st.button("Add a clip", key="hd_addclip", type="primary")
    if prev_clicked and dl:
        st.session_state.rec_idx = min(_ri + 1, len(dl) - 1); st.session_state.rec_day = True; st.rerun()
    if next_clicked and dl:
        st.session_state.rec_idx = max(_ri - 1, 0); st.session_state.rec_day = True; st.rerun()
    if today_clicked:
        if dl:
            st.session_state.rec_idx = 0; st.session_state.rec_day = True; st.rerun()
        else:
            st.toast("Nothing recorded yet.")
    if addclip_clicked:
        add_clip_dialog(child)
    left, right = st.columns([1.9, 1])
    with left:
        with st.container(key="card_days"):
            if demo_on():
                st.markdown(f'<div class="sect">Days <span class="m">{len(DEMO_DAYS)} days · 7 clips</span></div>', unsafe_allow_html=True)
                for i, (dow, dd, h, meta, thumbs, chips) in enumerate(DEMO_DAYS):
                    c1, c2 = st.columns([9, 1.2])
                    th = "".join(f'<div class="thumb">{thumb_svg(k)}</div>' for k in thumbs)
                    ch = "".join(f'<span class="chip {k}">{t}</span>' for t, k in chips)
                    c1.markdown(f'<div class="dayrow"><div class="dt"><div class="dow">{dow}</div><div class="dd">{dd}</div></div><div class="strip">{th}</div>'
                                f'<div class="info"><div class="nm">{h}</div><div class="meta">{meta}</div></div><div style="display:flex;gap:6px">{ch}</div></div>', unsafe_allow_html=True)
                    if c2.button("Open ›", key=f"open_{i}", type="tertiary"):
                        st.session_state.rec_idx = i; st.session_state.rec_day = True
                        st.rerun()
            else:
                st.markdown('<div class="sect">Recordings</div>', unsafe_allow_html=True)
                st.markdown('<div class="empty" style="padding:16px 4px"><div class="sm">No recordings for this day</div></div>', unsafe_allow_html=True)
    if not demo_on():
        with right:
            with st.container(key="card_recinfo"):
                st.markdown('<div class="empty" style="padding:16px 4px"><div class="sm">Select a recording to see it here</div></div>', unsafe_allow_html=True)
    if demo_on():
        with right:
            with st.container(key="card_recinfo"):
                st.markdown('<div class="sect">Saved on this laptop</div>'
                            f'<div style="font-size:15px;font-weight:650;margin:8px 0">{len(ups)} clip{"s" if len(ups) != 1 else ""}</div>'
                            '<div style="font-size:12px;color:#7A8496;line-height:1.5">Nothing leaves the laptop. Clips stay in this app\'s data folder.</div>', unsafe_allow_html=True)
    note_card("recnote", "Live events are not in this list. They appear on the Live tab while monitoring runs, and stop when it stops. Detection can make mistakes.")


ASK_W = [1, 3, 1]  # every Ask element lives in this column: same left and right edge as the text box


def page_ask(child: dict) -> None:
    import html as _h
    u = user()
    first = _h.escape(str(u.get("name", "")).split()[0] or "there")
    pc = palette(child["gender"])
    page_head("Ask", "Ask about the clips and events saved for " + _h.escape(child["name"]) + ".")
    st.markdown('<style>[class*="st-key-chip_"] button{border-radius:999px!important;border:1px solid #E2E8F0!important;background:#fff!important;color:#3C4655!important;font-size:13px!important;font-weight:600!important;padding:8px 16px!important;white-space:nowrap}'
                '[class*="st-key-chip_"] button p{white-space:nowrap}[class*="st-key-chip_"] button:hover{border-color:#C9D2DE!important;background:#F7F8FA!important}</style>', unsafe_allow_html=True)

    def attach_chip() -> None:
        a = st.session_state.get("ask_attach")
        if not a:
            return
        c1, c2 = st.columns([6, 1])
        c1.markdown(f'<div style="display:inline-flex;align-items:center;gap:8px;background:#fff;border:1px solid #E5E8EE;border-radius:10px;padding:6px 11px;font-size:12.5px;color:#3C4655;margin-bottom:6px">{icon("film", 13, "#8A93A3", 2.2)}<span>{a}</span></div>', unsafe_allow_html=True)
        if c2.button("Remove", key="ask_unattach", type="tertiary"):
            st.session_state.ask_attach = None
            st.rerun()

    def _attach_closed() -> None:
        # closing the dialog without picking a clip must not leave it armed to reopen
        st.session_state["ask_attach_open"] = False

    @st.dialog("Attach a file", on_dismiss=_attach_closed)
    def attach_dialog() -> None:
        st.markdown('<style>[class*="st-key-ask_pick_"] button{justify-content:flex-start!important}[class*="st-key-ask_pick_"] button p{text-align:left!important;width:100%}</style>', unsafe_allow_html=True)
        def pick(nm: str, tab: str) -> None:
            if st.button(nm, key=f"ask_pick_{tab}_{nm}", use_container_width=True):
                st.session_state.ask_attach = _h.escape(nm)
                st.session_state.ask_attach_open = False
                st.rerun()
        live = []
        rec = ["crib_friday_night.mp4", "crib_thursday.mp4", "crib_wednesday_a.mp4", "crib_tuesday.mp4"] if demo_on() else []
        if demo_on():
            ups = [r[0] for r in DEMO_UPLOADS]
        else:
            ups = [u["name"] for u in list_uploads(child["id"])]
        def listing(files, empty, tab):
            files = list(dict.fromkeys(files))
            if not files:
                st.caption(empty)
            for nm in files:
                pick(nm, tab)
        tab_all, tab_live, tab_rec, tab_up = st.tabs(["All", "Live", "Recorded", "Uploaded"])
        with tab_all:
            listing(live + rec + ups, "No files in the app yet. Add one in Uploads.", "all")
        with tab_live:
            listing(live, "No live recordings yet. Live clips arrive in stage 2.", "live")
        with tab_rec:
            listing(rec, "No recorded clips yet.", "rec")
        with tab_up:
            listing(ups, "No uploaded files yet. Add one in Uploads.", "up")

    def history_popover() -> None:
        with st.popover("History", use_container_width=False):
            if st.button("＋  New chat", key="ask_new", type="primary", use_container_width=True):
                log = st.session_state.get("ask_log", [])
                if log:
                    title = (log[0]["q"] if isinstance(log[0], dict) else log[0])[:40]
                    st.session_state.setdefault("ask_chats", []).append({"title": title, "msgs": log, "demo": not st.session_state.get("ask_demo_off")})
                st.session_state.ask_demo_off = True
                st.session_state.ask_log = []
                st.session_state.ask_attach = None
                st.rerun()
            past = st.session_state.get("ask_chats", [])
            if not past:
                st.caption("No past chats yet.")
            for i, c in enumerate(past):
                if st.session_state.get("ask_ren") == i:
                    def _save_ren(i=i):
                        v = (st.session_state.get(f"ask_ren_in_{i}") or "").strip()
                        pl = st.session_state.get("ask_chats", [])
                        if v and i < len(pl):
                            pl[i]["title"] = v[:60]
                        st.session_state.ask_ren = None
                    st.text_input("Rename chat", value=c["title"], key=f"ask_ren_in_{i}", label_visibility="collapsed", placeholder="Chat name", on_change=_save_ren)
                    continue
                hcol, rcol, dcol = st.columns([7, 1, 1])
                with hcol:
                    if st.button(c["title"], key=f"ask_hist_{i}", use_container_width=True):
                        cur = st.session_state.get("ask_log", [])
                        if cur:
                            t = (cur[0]["q"] if isinstance(cur[0], dict) else cur[0])[:40]
                            past.append({"title": t, "msgs": cur, "demo": not st.session_state.get("ask_demo_off")})
                        _sel = past.pop(i)
                        st.session_state.ask_log = _sel["msgs"]
                        st.session_state.ask_demo_off = not _sel.get("demo")
                        st.session_state.ask_attach = None
                        st.rerun()
                with rcol:
                    if st.button("✎", key=f"ask_ren_{i}", type="tertiary", help="Rename this chat", use_container_width=True):
                        st.session_state.ask_ren = i
                        st.session_state.ask_del = None
                        st.rerun()
                with dcol:
                    if st.session_state.get("ask_del") == i:
                        if st.button("Delete", key=f"ask_delok_{i}", type="primary", use_container_width=True):
                            past.pop(i)
                            st.session_state.ask_del = None
                            st.rerun()
                    else:
                        if st.button("✕", key=f"ask_del_{i}", type="tertiary", help="Delete this chat", use_container_width=True):
                            st.session_state.ask_del = i
                            st.session_state.ask_ren = None
                            st.rerun()

    with st.columns(ASK_W)[1]:
        with st.container(horizontal=True, horizontal_alignment="right", gap="small", key="ask_tools"):
            if st.button("Attach a clip", key="ask_attach_btn", icon=":material/attach_file:", type="primary"):
                st.session_state.ask_attach_open = True
            history_popover()
        if st.session_state.get("ask_attach_open"):
            attach_dialog()

    def submit(text: str, files) -> None:
        for f in files or []:
            nm = save_upload(child["id"], f.name, f.getvalue())
            with st.spinner(f"Analysing {nm}..."):
                analyze_new_upload(child["id"], nm)
        entry = {"q": _h.escape(text)}
        attach = st.session_state.pop("ask_attach", None)
        if attach:
            entry["f"] = attach
        entry["a"] = answer_question(text, child["id"], _h.unescape(attach) if attach else None)
        st.session_state.setdefault("ask_log", []).append(entry)
        st.rerun()

    def render_msg(m, mi: int = 0) -> None:
        qtext = m["q"] if isinstance(m, dict) else m
        f = m.get("f") if isinstance(m, dict) else None
        card = ""
        if f:
            card = (f'<div style="display:flex;align-items:center;gap:10px;background:#fff;border:1px solid #E5E8EE;border-radius:14px;padding:8px 12px;margin-bottom:6px">'
                    f'<div style="width:46px;height:32px;border-radius:7px;overflow:hidden">{thumb_svg("calm")}</div>'
                    f'<div><div style="font-size:13px;font-weight:650">{f}</div><div style="font-size:11.5px;color:#8A93A3">attached file</div></div></div>')
        st.markdown(f'<div style="display:flex;flex-direction:column;align-items:flex-end;margin:10px 0">{card}'
                    f'<div style="background:#F4F4F4;border-radius:16px;padding:10px 15px;font-size:14.5px">{qtext}</div></div>', unsafe_allow_html=True)
        a = m.get("a") if isinstance(m, dict) else None
        if a:
            st.markdown(f'<div style="font-size:15px;font-weight:500;margin:8px 0 2px">{a["text"]}</div>', unsafe_allow_html=True)
            chps = a.get("chips") or []
            if chps:
                st.markdown('<style>'
                            '[class*="st-key-ask_play_"] button{background:transparent!important;border:0!important;'
                            'padding:0 14px 0 0!important;min-height:0!important;height:auto!important;'
                            'color:#3C5A78!important;font-weight:650!important;text-decoration:underline;'
                            'text-underline-offset:3px;justify-content:flex-start!important}'
                            '[class*="st-key-ask_play_"] button:hover{color:#B5557C!important;background:transparent!important}'
                            '[class*="st-key-ask_play_"] button p{font-size:14px!important;font-weight:650!important}'
                            '</style>', unsafe_allow_html=True)
                cols = st.columns(min(3, len(chps)))
                for ci, chp in enumerate(chps):
                    if cols[ci % len(cols)].button(chp["label"], key=f"ask_play_{mi}_{ci}", use_container_width=False):
                        st.session_state.ask_play = chp
                        st.rerun()
                st.markdown('<div style="font-size:12px;color:#8A93A3;margin:2px 0 12px">answer from the analysed events · the underlined time jumps to that part</div>', unsafe_allow_html=True)
        else:
            st.markdown('<div style="font-size:14.5px;margin:8px 0 12px">There is nothing recorded to search yet. Ask works on detected events, and event detection arrives in stage 2.</div>', unsafe_allow_html=True)

    msgs = st.session_state.get("ask_log", [])
    q = None
    if not msgs:
        st.markdown('<div style="height:6vh"></div>', unsafe_allow_html=True)
        with st.columns(ASK_W)[1]:
            st.markdown(f'<div style="display:flex;flex-direction:column;align-items:center;gap:8px;margin:6px 0 16px">'
                        f'<img src="data:image/png;base64,{cat_listen_b64()}" style="height:100px;width:auto">'
                        f'<div style="font-size:27px;font-weight:750;color:#22304A">Hello, {first}</div>'
                        f'<div style="font-size:14px;color:#7A8496;text-align:center">Ask about what was recorded, or attach a file and ask about that.</div></div>', unsafe_allow_html=True)
            attach_chip()
            q = st.chat_input("Ask about what was recorded", accept_file=True)
            with st.container(key="ask_sug"):
                for si, s in enumerate(("When did he cry?", "What happened at 2:30?", "Was there any movement?")):
                    if st.button(s, key=f"chip_{si}"):
                        submit(s, None)
    else:
        with st.columns(ASK_W)[1]:
            st.markdown('<div style="text-align:center;font-size:11px;font-weight:650;letter-spacing:.08em;color:#8A93A3;margin:18px 0">TODAY</div>', unsafe_allow_html=True)
            if demo_on() and not st.session_state.get('ask_demo_off'):
                PRL = 'she' if child.get('gender') == 'girl' else 'he'
                PR = PRL.capitalize()
                chips = "".join(f'<div style="display:flex;align-items:center;gap:10px;margin-top:8px"><span style="display:inline-flex;align-items:center;gap:7px;background:{pc["tint"]};border:1px solid {pc["line"]};color:{pc["dark"]};border-radius:999px;padding:8px 13px;font-size:13px;font-weight:650">{icon("play", 11, pc["dark"], 2.6)}{t}</span><span style="font-size:13px;color:#5C6675">{d}</span></div>'
                                for t, d in (("00:06 to 00:14", "8 s"), ("00:17 to 00:20", "3 s")))
                st.markdown(f'<div style="display:flex;flex-direction:column;align-items:flex-end;gap:6px"><div style="display:flex;align-items:center;gap:10px;background:#fff;border:1px solid #E5E8EE;border-radius:14px;padding:8px 12px"><div style="width:46px;height:32px;border-radius:7px;overflow:hidden">{thumb_svg("cry")}</div><div><div style="font-size:13px;font-weight:650">crib_friday_night.mp4</div><div style="font-size:11.5px;color:#8A93A3">00:28 · 24 MB</div></div></div>'
                            f'<div style="background:#F4F4F4;border-radius:16px;padding:10px 15px;font-size:14.5px">when did {PRL} cry in this</div></div>'
                            f'<div style="margin-top:14px"><div style="font-size:15px;font-weight:500">{PR} cried twice in this video.</div>{chips}'
                            '<div style="font-size:12px;color:#8A93A3;margin-top:10px">demo answer · tap a time to play that part</div></div>', unsafe_allow_html=True)
            for mi, m in enumerate(msgs):
                render_msg(m, mi)
            play = st.session_state.get("ask_play")
            if play:
                pth = child_dir(child["id"]) / play["file"]
                with st.container(horizontal=True, horizontal_alignment="right", gap="small", key="ask_play_bar"):
                    if st.button("Close player", key="ask_play_close"):
                        st.session_state.ask_play = None
                        st.rerun()
                if pth.exists():
                    st.video(str(pth), start_time=int(play["start"]))
        with st.bottom:
            with st.columns(ASK_W)[1]:
                attach_chip()
                q = st.chat_input("Ask about what was recorded", accept_file=True)
    
    files = None
    if q is not None and hasattr(q, "files"):
        files = q.files
        q = q.text or None
    if q:
        submit(q, files)


SET_SECS = [("child", "Child data", "card_set_child"), ("people", "People", "card_set_people"), ("sounds", "Sounds", "card_set_sounds"),
            ("ntf", "Notifications", "card_set_ntf"), ("proto", "Prototype & account", "card_set")]


def page_settings(u: dict, child: dict) -> None:
    """Settings. Open with ?settings=sections to preview the side-list layout (the default page is unchanged)."""
    if st.query_params.get("settings") != "sections":
        _settings_body(u, child, True)
        return
    import html as _h
    sec = st.session_state.setdefault("set_sec", "child")
    css = "".join(f'.st-key-{k}{{display:none!important}}[data-testid=stLayoutWrapper]:has(> .st-key-{k}){{display:none!important}}' for sid, _, k in SET_SECS if sid != sec)
    css += "".join(f'.st-key-secnav_{sid} button{{background:{"var(--tint)" if sid == sec else "transparent"}!important;font-weight:{650 if sid == sec else 500}!important;color:#3C4655!important}}' for sid, _, _ in SET_SECS)
    css += ('[class*="st-key-secnav_"]{display:block!important;width:100%!important;margin:0!important}'
            '[class*="st-key-secnav_"] button{width:100%!important;justify-content:flex-start!important;border:none!important;border-radius:10px!important;padding:10px 14px!important;min-height:40px}'
            '.st-key-secwrap{background:#fff;border:1px solid #E5E8EE;border-radius:var(--ds-r-card);padding:8px!important;gap:2px!important}'
            '.st-key-secwrap [data-testid=stElementContainer]{width:100%}'
            '[class*="st-key-secnav_"] button>div,[class*="st-key-secnav_"] button p{justify-content:flex-start!important;text-align:left!important;width:100%}')
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)
    lc, rc = st.columns([1, 3.2])
    with lc:
        with st.container(key="secwrap"):
            for sid, label, _ in SET_SECS:
                if st.button(label, key=f"secnav_{sid}"):
                    st.session_state.set_sec = sid
                    st.rerun()
    with rc:
        _settings_body(u, child, False)


def _settings_body(u: dict, child: dict, head: bool = True) -> None:
    import html as _h
    if head:
        page_head("Settings", f"Prototype options. Editing child: {_h.escape(child['name'])}.")
    prefs = u.setdefault("prefs", {})
    members = u.setdefault("members", [])
    if "set_gender" not in st.session_state:
        st.session_state.set_gender = child["gender"]

    with st.container(key="card_set_child"):
        st.markdown('<div class="sect">Child data</div>', unsafe_allow_html=True)
        nm = st.text_input("Child's name", value=child["name"], key="set_name")
        c1, c2 = st.columns([1, 1.6])
        age = c1.number_input("Age", min_value=0, max_value=60, value=int(child.get("age", 0)), step=1, key="set_age")
        with c2:
            st.markdown('<div class="agesp" style="height:29px"></div>', unsafe_allow_html=True)
            unit = st.radio("Unit", ["months", "years"], horizontal=True, label_visibility="collapsed", key="set_unit")
        st.markdown('<div style="font-size:12.5px;font-weight:650;color:#3C4655;margin:4px 0 6px">Boy or girl</div>', unsafe_allow_html=True)
        b1, b2 = st.columns(2)
        if b1.button("**Boy**", key="pick_boy", use_container_width=True):
            st.session_state.set_gender = "boy"
            st.rerun()
        if b2.button("**Girl**", key="pick_girl", use_container_width=True):
            st.session_state.set_gender = "girl"
            st.rerun()
        _dirty = (nm.strip() != child["name"] or int(age) != int(child.get("age", 0)) or unit != child.get("unit", unit)
                  or st.session_state.get("set_gender") != child["gender"])
        if _dirty:
            st.markdown('<div class="hsub" style="color:#B5557C;font-weight:600">Unsaved changes</div>', unsafe_allow_html=True)
        elif st.session_state.get("set_child_saved"):
            _sv = st.session_state["set_child_saved"]
            st.markdown(f'<div class="hsub" style="color:#2F8F5B;font-weight:600">Saved at {_sv}</div>', unsafe_allow_html=True)
        if st.button("Save child details", type="primary", key="set_child_save"):
            child["name"] = nm.strip() or child["name"]
            child["age"] = int(age)
            child["unit"] = unit
            child["gender"] = st.session_state.pop("set_gender")
            save_user(u)
            st.session_state["set_child_saved"] = datetime.now().strftime("%H:%M")
            st.toast("Child details saved.")
            st.rerun()

    with st.container(key="card_set_people"):
        st.markdown('<div class="sect">People</div><div class="hsub" style="margin-bottom:10px">Who shares this account with you. Invite emails are not sent in stage 1.</div>', unsafe_allow_html=True)
        rel = u.get("relation")
        st.markdown(f'<div class="memrow"><b>{_h.escape(u["name"])}</b> (you){(" · " + rel) if rel else ""}</div>', unsafe_allow_html=True)
        for mi, m in enumerate(list(members)):
            r1, r2 = st.columns([5, 1.4], vertical_alignment="center")
            r1.markdown(f'<div class="memrow"><b>{_h.escape(m["name"])}</b> · {m.get("relation", "")}</div>', unsafe_allow_html=True)
            if r2.button("Remove", key=f"mem_rm_{mi}", type="tertiary"):
                members.pop(mi)
                save_user(u)
                st.toast("Person removed.")
                st.rerun()
        with st.form("set_add_member", border=False):
            f1, f2 = st.columns(2)
            nm2 = f1.text_input("Name", placeholder="e.g. Grandma", key="set_m_name")
            rl2 = f2.selectbox("Who are they to the child?", ["Mom", "Dad", "Other"], index=None, placeholder="Choose one", key="set_m_rel")
            _add_go = st.form_submit_button("Add person", type="primary", use_container_width=True)
            if _add_go:
                if nm2.strip() and rl2:
                    members.append({"name": nm2.strip(), "relation": rl2})
                    save_user(u)
                    st.toast("Person added.")
                    st.rerun()
                else:
                    st.markdown('<div class="ferr">Fill in the name and choose who they are to the child.</div>', unsafe_allow_html=True)

    with st.container(key="card_set_sounds"):
        st.markdown('<div class="sect">Sounds</div><div class="hsub" style="margin-bottom:10px">Alert sounds play once monitoring exists (stage 2). Choices are saved now.</div>', unsafe_allow_html=True)
        s1 = st.toggle("Cry alert sound", value=bool(prefs.get("snd_cry", True)), key="set_snd_cry")
        s2 = st.toggle("Movement alert sound", value=bool(prefs.get("snd_move", True)), key="set_snd_move")
        s3 = st.toggle("Mute all sounds", value=bool(prefs.get("muted")), key="set_muted")
        _chg = (s1, s2, s3) != (bool(prefs.get("snd_cry", True)), bool(prefs.get("snd_move", True)), bool(prefs.get("muted")))
        if _chg:
            prefs["snd_cry"], prefs["snd_move"], prefs["muted"] = s1, s2, s3
            save_user(u)
            st.toast("Sound settings saved.")
            st.rerun()

    with st.container(key="card_set_ntf"):
        st.markdown('<div class="sect">Notifications</div><div class="hsub" style="margin-bottom:10px">Delivered in stage 2. The bell in the top bar lists them; demo items appear while demo mode is on.</div>', unsafe_allow_html=True)
        n1 = st.toggle("Cry alerts", value=bool(prefs.get("ntf_cry", True)), key="set_ntf_cry")
        n2 = st.toggle("Movement alerts", value=bool(prefs.get("ntf_move", True)), key="set_ntf_move")
        n3 = st.toggle("Daily summary", value=bool(prefs.get("ntf_daily")), key="set_ntf_daily")
        _nchg = (n1, n2, n3) != (bool(prefs.get("ntf_cry", True)), bool(prefs.get("ntf_move", True)), bool(prefs.get("ntf_daily")))
        if _nchg:
            prefs["ntf_cry"], prefs["ntf_move"], prefs["ntf_daily"] = n1, n2, n3
            save_user(u)
            st.toast("Notification settings saved.")
            st.rerun()

    with st.container(key="card_set"):
        st.markdown('<div class="sect">Prototype &amp; account</div>', unsafe_allow_html=True)
        st.toggle("Show demo data (clearly labelled, for comparing screens)", value=bool(st.session_state.get("demo_p")), key="demo_w", on_change=lambda: st.session_state.__setitem__("demo_p", st.session_state.get("demo_w")))
        st.markdown('<div style="font-size:12px;color:#7A8496;margin:4px 0 10px">Demo data is made up. No detection runs in stage 1.</div>', unsafe_allow_html=True)
        d1 = st.toggle("Dark mode", value=bool(prefs.get("dark")), key="set_dark")
        if d1 != bool(prefs.get("dark")):
            prefs["dark"] = d1
            save_user(u)
            st.rerun()
        st.markdown(f'<div style="font-size:13px;color:#3C4655;margin:10px 0 12px">Signed in as <b>{_h.escape(u["name"])}</b> ({st.session_state.email})</div>', unsafe_allow_html=True)
        if st.button("Sign out", key="signout"):
            st.session_state.clear()
            st.rerun()


def screen_app() -> None:
    u = user()
    child = current_child()
    page = st.session_state.get("page", "live")
    st.session_state["pref_dark"] = bool(u.get("prefs", {}).get("dark"))
    pick = None
    if st.session_state.get("ac_step"):
        pick = st.session_state.get("ac_gender")
    elif page == "settings":
        pick = st.session_state.get("set_gender") or child["gender"]
    inject_css(palette(child["gender"]), page=page, pick=pick)
    sidebar(u, child, page)
    topbar({"live": "Live", "recorded": "Recorded", "uploads": "Uploads", "ask": "Ask", "settings": "Settings"}[page])
    # the scroll reset runs after the top bar, so a page change cannot shift the bar's element slot
    # and leave a stale copy of the previous page's bar in the DOM
    _pk = (page, st.session_state.get("rec_day"))
    _changed = st.session_state.get("_lastpage") != _pk
    st.session_state["_lastpage"] = _pk
    import streamlit.components.v1 as _c
    # runs on every rerun (stable element slot): scroll to top on a page change, and drop the empty
    # zero-height element containers so the space under the top bar is the same 28px on every page
    _c.html("<script>const d=parent.document;" + ("const m=d.querySelector('[data-testid=stMain]');if(m)m.scrollTo(0,0);" if _changed else "") +
            "const hide=()=>{d.querySelectorAll('[data-testid=stMainBlockContainer] [data-testid=stElementContainer]').forEach(e=>{if(e.dataset.sbmh){e.style.display='';delete e.dataset.sbmh;}});d.querySelectorAll('[data-testid=stMainBlockContainer] [data-testid=stElementContainer]').forEach(e=>{if(e.offsetParent!==null&&e.getBoundingClientRect().height<1&&e.innerText.trim()===''){e.style.display='none';e.dataset.sbmh='1';}});};"
            "if(!parent.__sbmsel){parent.__sbmsel=1;parent.eval(\"document.addEventListener('focusin',function(e){var t=e.target;if(t&&t.tagName==='INPUT'&&t.getAttribute('aria-label')==='Rename chat'){setTimeout(function(){t.select();},0);}});\");}"
            "hide();let n=0;const iv=setInterval(()=>{hide();if(++n>12)clearInterval(iv);},250);</script>", height=0)
    {"live": page_live, "recorded": page_recorded, "uploads": page_uploads, "ask": page_ask}.get(page, lambda c: page_settings(u, c))(child)


# ---------------------------------------------------------------- router
st.session_state.setdefault("stage", "auth")
if not st.session_state.get("email"):
    st.session_state.stage = "auth"
if st.session_state.stage != "app":
    st.session_state["_lastpage"] = None
{"auth": screen_auth, "profile": screen_profile, "camera": screen_camera, "app": screen_app}[st.session_state.stage]()
