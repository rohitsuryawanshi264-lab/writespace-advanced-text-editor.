import streamlit as st
import sqlite3
import hashlib
import secrets
import re
from datetime import datetime
from pathlib import Path

# -------------------- APP CONFIG --------------------
st.set_page_config(
    page_title="WriteSpace | Advanced Text Editor",
    page_icon="✍️",
    layout="wide",
    initial_sidebar_state="expanded"
)

DB_PATH = Path(__file__).with_name("writespace.db")

# -------------------- DATABASE --------------------
def get_connection():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL UNIQUE,
                salt TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)

def hash_password(password, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), bytes.fromhex(salt), 200_000
    ).hex()
    return salt, digest

def create_user(username, email, password):
    salt, digest = hash_password(password)
    try:
        with get_connection() as conn:
            conn.execute(
                "INSERT INTO users (username,email,salt,password_hash,created_at) VALUES (?,?,?,?,?)",
                (username, email.lower(), salt, digest, datetime.now().isoformat(timespec="seconds"))
            )
        return True, "Account created. Please sign in."
    except sqlite3.IntegrityError:
        return False, "That username or email is already registered."

def authenticate(email, password):
    with get_connection() as conn:
        user = conn.execute("SELECT * FROM users WHERE email=?", (email.lower(),)).fetchone()
    if not user:
        return None
    _, digest = hash_password(password, user["salt"])
    return user if secrets.compare_digest(digest, user["password_hash"]) else None

def get_documents(user_id):
    with get_connection() as conn:
        return conn.execute(
            "SELECT id,title,content,updated_at FROM documents WHERE user_id=? ORDER BY updated_at DESC",
            (user_id,)
        ).fetchall()

def save_document(user_id, title, content, doc_id=None):
    title = title.strip() or "Untitled document"
    now = datetime.now().isoformat(timespec="seconds")
    with get_connection() as conn:
        if doc_id:
            result = conn.execute(
                "UPDATE documents SET title=?,content=?,updated_at=? WHERE id=? AND user_id=?",
                (title, content, now, doc_id, user_id)
            )
            if result.rowcount:
                return doc_id
        cur = conn.execute(
            "INSERT INTO documents (user_id,title,content,updated_at) VALUES (?,?,?,?)",
            (user_id, title, content, now)
        )
        return cur.lastrowid

def delete_document(user_id, doc_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM documents WHERE id=? AND user_id=?", (doc_id, user_id))

init_db()

# -------------------- SESSION STATE --------------------
defaults = {
    "authenticated": False,
    "user_id": None,
    "username": "",
    "page": "Dashboard",
    "editor_content": "",
    "editor_title": "Untitled document",
    "current_doc_id": None,
    "undo_stack": [],
    "redo_stack": [],
    "previous_editor_value": "",
    "editor_initialized": False,
    "auth_mode": "Login",
    "flash_message": "",
"saved_editor_title": "Untitled document",
"saved_editor_content": "",
"show_new_document_warning": False,
}
for key, value in defaults.items():
    if key not in st.session_state:
        st.session_state[key] = value

# -------------------- STYLING --------------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@500;600;700;800&display=swap');
:root { --ink:#202744; --muted:#7c849c; --purple:#6658e8; }
html, body, [class*="css"] { font-family:'DM Sans',sans-serif; }
.stApp { background:#f7f8fc; color:var(--ink); }
[data-testid="stSidebar"] { background:linear-gradient(165deg,#17254d,#111b3b); }
[data-testid="stSidebar"] * { color:#eef0ff !important; }
[data-testid="stSidebar"] .stRadio label { padding:8px 10px; border-radius:9px; }
.block-container { padding-top:2rem; padding-bottom:3rem; max-width:1450px; }
h1,h2,h3 { font-family:'Manrope',sans-serif !important; letter-spacing:-.5px; color:#202744; }
.eyebrow { color:#6658e8; font-size:10px; font-weight:800; letter-spacing:1.7px; margin-bottom:8px; }
.muted { color:#7c849c; font-size:13px; }
.brand { font-family:'Manrope',sans-serif; font-size:23px; font-weight:800; letter-spacing:-1px; }
.brand-mark { display:inline-flex; width:34px; height:34px; border-radius:11px; background:linear-gradient(145deg,#8c7cff,#4b59d9); color:white; align-items:center; justify-content:center; margin-right:9px; }
div.stButton > button, div.stDownloadButton > button { border-radius:9px; border:1px solid #e2e4ef; min-height:40px; font-weight:700; }
div.stButton > button[kind="primary"] { background:linear-gradient(110deg,#6558e8,#4c6bea); border:0; color:white; }
div.stButton > button:hover { border-color:#8b80f1; color:#5549cf; }
div.stButton > button[kind="primary"]:hover { color:white; }
div[data-testid="stTextArea"] textarea, div[data-testid="stTextInput"] input, div[data-testid="stSelectbox"] > div { border-radius:9px; }
div[data-testid="stMetric"] { background:white; border:1px solid #e8eaf2; border-radius:13px; padding:15px 17px; }
div[data-testid="stMetricLabel"] { color:#858ba0; }
div[data-testid="stMetricValue"] { color:#202744; font-family:'Manrope',sans-serif; }
.panel { background:white; border:1px solid #e8eaf2; border-radius:15px; padding:20px; }
.hero { background:linear-gradient(115deg,#27396e,#554bd0 75%,#7668eb); border-radius:17px; padding:26px 29px; color:white; }
.hero h2 { color:white !important; font-size:25px; }
.hero p { color:#d6d9fa; }
div[data-testid="stAlert"] { border-radius:10px; }
hr { border-color:#e8eaf2; }
.small-note { color:#9298aa; font-size:11px; }

/* Fix radio button readability */
div[data-testid="stRadio"] label,
div[data-testid="stRadio"] label p,
div[data-testid="stRadio"] label span {
    color: #202744 !important;
    font-weight: 600 !important;
}

/* Radio button selection color */
div[data-testid="stRadio"] input {
    accent-color: #6658e8 !important;
}

/* Radio button layout */
div[data-testid="stRadio"] [role="radiogroup"] {
    gap: 20px;
}


/* Make form labels readable */
.stTextInput label,
.stTextInput label p,
.stTextInput label span {
    color: #202744 !important;
    font-weight: 600 !important;
    font-size: 14px !important;
}

/* Make input text readable */
.stTextInput input {
    color: #202744 !important;
    background-color: #ffffff !important;
    border: 1px solid #d9ddec !important;
}

/* Make placeholder text visible */
.stTextInput input::placeholder {
    color: #9298aa !important;
    opacity: 1 !important;
}

/* Improve form button text */
.stFormSubmitButton button {
    color: #ffffff !important;
    font-weight: 700 !important;
}


/* SIDEBAR NAVIGATION READABILITY */
[data-testid="stSidebar"] [data-testid="stRadio"] label,
[data-testid="stSidebar"] [data-testid="stRadio"] label p,
[data-testid="stSidebar"] [data-testid="stRadio"] label span {
    color: #ffffff !important;
    font-weight: 600 !important;
    opacity: 1 !important;
}

/* Sidebar navigation spacing */
[data-testid="stSidebar"] [data-testid="stRadio"] [role="radiogroup"] {
    gap: 10px;
}

/* DASHBOARD METRIC CARDS */
div[data-testid="stMetric"] {
    background-color: #ffffff !important;
    border: 1px solid #e2e5f0 !important;
    border-radius: 13px !important;
    padding: 18px !important;
}

/* Saved documents and Workspace labels */
div[data-testid="stMetricLabel"],
div[data-testid="stMetricLabel"] p,
div[data-testid="stMetricLabel"] label {
    color: #424b68 !important;
    font-size: 14px !important;
    font-weight: 700 !important;
    opacity: 1 !important;
}

/* Metric values */
div[data-testid="stMetricValue"],
div[data-testid="stMetricValue"] div {
    color: #202744 !important;
    font-weight: 800 !important;
}


/* FORCE DASHBOARD METRICS READABILITY */
div[data-testid="stMetric"] {
    background: #ffffff !important;
    border: 1px solid #e2e5f0 !important;
    border-radius: 13px !important;
    padding: 18px !important;
}

/* Metric labels: Saved documents, Workspace */
div[data-testid="stMetric"] [data-testid="stMetricLabel"],
div[data-testid="stMetric"] [data-testid="stMetricLabel"] *,
div[data-testid="stMetric"] label,
div[data-testid="stMetric"] label * {
    color: #303957 !important;
    opacity: 1 !important;
    font-weight: 700 !important;
}

/* Metric values: 0, Personal */
div[data-testid="stMetric"] [data-testid="stMetricValue"],
div[data-testid="stMetric"] [data-testid="stMetricValue"] *,
div[data-testid="stMetric"] [data-testid="stMetricDelta"] {
    color: #202744 !important;
    opacity: 1 !important;
    font-weight: 800 !important;
}


/* TEXT EDITOR - BUTTON READABILITY */
div.stButton > button,
div.stDownloadButton > button {
    background-color: #ffffff !important;
    color: #202744 !important;
    border: 1px solid #d9ddec !important;
    font-weight: 700 !important;
    opacity: 1 !important;
}

/* Primary buttons */
div.stButton > button[kind="primary"],
div.stFormSubmitButton > button {
    background: #6658e8 !important;
    color: #ffffff !important;
    border: none !important;
}

/* Button hover */
div.stButton > button:hover,
div.stDownloadButton > button:hover {
    background-color: #eeeaff !important;
    color: #4035b5 !important;
}

/* Document title input */
div[data-testid="stTextInput"] input {
    background-color: #ffffff !important;
    color: #202744 !important;
    border: 1px solid #d9ddec !important;
}

/* Main writing area */
div[data-testid="stTextArea"] textarea {
    background-color: #ffffff !important;
    color: #202744 !important;
    border: 1px solid #d9ddec !important;
    font-size: 15px !important;
}

/* Placeholder text */
div[data-testid="stTextArea"] textarea::placeholder,
div[data-testid="stTextInput"] input::placeholder {
    color: #9298aa !important;
    opacity: 1 !important;
}

/* Logout button readability */
[data-testid="stSidebar"] div.stButton > button {
    background-color: #ffffff !important;
    color: #202744 !important;
    border: 1px solid #d9ddec !important;
    font-weight: 700 !important;
    opacity: 1 !important;
}

[data-testid="stSidebar"] div.stButton > button:hover {
    background-color: #eeeaff !important;
    color: #4035b5 !important;
}
/* Logout button */
[data-testid="stSidebar"] button[kind="secondary"] {
    background-color: #ffffff !important;
    color: #202744 !important;
    border: 1px solid #d9ddec !important;
    font-weight: 700 !important;
    opacity: 1 !important;
}

[data-testid="stSidebar"] button[kind="secondary"]:hover {
    background-color: #eeeaff !important;
    color: #4035b5 !important;
}
/* Force Logout button readability */
[data-testid="stSidebar"] div.stButton button {
    background: #ffffff !important;
    color: #202744 !important;
    border: 2px solid #ffffff !important;
    opacity: 1 !important;
}

[data-testid="stSidebar"] div.stButton button p,
[data-testid="stSidebar"] div.stButton button span,
[data-testid="stSidebar"] div.stButton button div {
    color: #202744 !important;
    -webkit-text-fill-color: #202744 !important;
    opacity: 1 !important;
    font-weight: 700 !important;
}
</style>
""", unsafe_allow_html=True)

def page_header(eyebrow, title, subtitle=""):
    st.markdown(f'<div class="eyebrow">{eyebrow}</div>', unsafe_allow_html=True)
    st.title(title)
    if subtitle:
        st.markdown(f'<p class="muted">{subtitle}</p>', unsafe_allow_html=True)

# -------------------- AUTH PAGES --------------------

def auth_page():
    left, right = st.columns([1.05, 1], gap="large")

    with left:
        st.markdown("""
        <div style="background:linear-gradient(145deg,#17264f,#252c68 65%,#403b91);
        padding:42px 34px;border-radius:20px;color:white;min-height:510px;">
          <div style="font-family:Manrope;font-size:22px;font-weight:800;">✍️ WriteSpace</div>
          <div style="margin-top:105px;color:#aaa0ff;font-size:10px;font-weight:800;letter-spacing:2px;">A CLEAR SPACE FOR YOUR IDEAS</div>
          <div style="font-family:Manrope;font-size:42px;font-weight:800;line-height:1.15;margin-top:16px;">
            Make room<br>for <span style="color:#a69cff;">great</span> thoughts.
          </div>
          <p style="color:#c1c8e4;line-height:1.8;max-width:340px;margin-top:18px;">
            A calm, simple space to write, edit and keep your ideas organised.
          </p>
          <div style="margin-top:45px;color:#d9dcf2;font-size:12px;">✦ &nbsp;Write freely. Think clearly.</div>
        </div>
        """, unsafe_allow_html=True)

    with right:
        st.write("")
        st.write("")

        mode = st.radio(
            "Select an option",
            ["Login", "Create account"],
            horizontal=True,
            key="auth_mode_selector"
        )

        if mode == "Login":
            st.markdown('<div class="eyebrow">WELCOME BACK</div>', unsafe_allow_html=True)
            st.header("Sign in to your space")
            st.markdown('<p class="muted">Pick up where your ideas left off.</p>', unsafe_allow_html=True)

            with st.form("login_form"):
                email = st.text_input("Email address", placeholder="you@example.com")
                password = st.text_input("Password", type="password", placeholder="Enter your password")
                submitted = st.form_submit_button("Sign in →", type="primary", use_container_width=True)

            if submitted:
                user = authenticate(email.strip(), password)
                if user:
                    st.session_state.authenticated = True
                    st.session_state.user_id = user["id"]
                    st.session_state.username = user["username"]
                    st.session_state.page = "Dashboard"
                    st.rerun()
                else:
                    st.error("Incorrect email or password.")

        else:
            st.markdown('<div class="eyebrow">GET STARTED</div>', unsafe_allow_html=True)
            st.header("Create your account")
            st.markdown('<p class="muted">A few details and you are ready to write.</p>', unsafe_allow_html=True)

            with st.form("register_form"):
                username = st.text_input("Your name", placeholder="e.g. Alex Morgan")
                email = st.text_input("Email address", placeholder="you@example.com")
                password = st.text_input("Password", type="password", placeholder="At least 8 characters")
                confirm = st.text_input("Confirm password", type="password")
                submitted = st.form_submit_button("Create account →", type="primary", use_container_width=True)

            if submitted:
                if not username.strip() or not email.strip() or not password:
                    st.error("Please complete all fields.")
                elif len(password) < 8:
                    st.error("Use a password with at least 8 characters.")
                elif password != confirm:
                    st.error("Passwords do not match.")
                elif "@" not in email or "." not in email.split("@")[-1]:
                    st.error("Enter a valid email address.")
                else:
                    ok, message = create_user(username.strip(), email.strip(), password)
                    if ok:
                        st.success(message)
                        st.rerun()
                    else:
                        st.error(message)

        st.markdown(
            '<p class="small-note" style="text-align:center;margin-top:25px;">Your documents are saved to your account.</p>',
            unsafe_allow_html=True
        )


# -------------------- EDITOR STATE / DSA STACKS --------------------
def record_editor_change():
    new_value = st.session_state.editor_widget
    old_value = st.session_state.previous_editor_value
    if new_value != old_value:
        st.session_state.undo_stack.append(old_value)
        if len(st.session_state.undo_stack) > 100:
            st.session_state.undo_stack.pop(0)
        st.session_state.redo_stack.clear()
        st.session_state.previous_editor_value = new_value
        st.session_state.editor_content = new_value

def load_editor_document(doc):
    st.session_state.current_doc_id = doc["id"]
    st.session_state.editor_title = doc["title"]
    st.session_state.editor_content = doc["content"]
    st.session_state.saved_editor_title = doc["title"]
    st.session_state.saved_editor_content = doc["content"]
    st.session_state.show_new_document_warning = False
    st.session_state.previous_editor_value = doc["content"]
    st.session_state.undo_stack = []
    st.session_state.redo_stack = []
    st.session_state.editor_initialized = True
    st.session_state.page = "Text Editor"



def create_new_document():
    st.session_state.current_doc_id = None
    st.session_state.editor_title = "Untitled document"
    st.session_state.editor_content = ""
    st.session_state.editor_widget = ""
    st.session_state.previous_editor_value = ""
    st.session_state.undo_stack = []
    st.session_state.redo_stack = []
    st.session_state.editor_initialized = True
    st.session_state.show_find = False
    st.session_state.show_replace = False
    st.session_state.saved_editor_title = "Untitled document"
    st.session_state.saved_editor_content = ""
    st.session_state.show_new_document_warning = False


def request_new_document():
    current_title = st.session_state.get(
        "editor_title", "Untitled document"
    )
    current_content = st.session_state.get("editor_widget", "")

    saved_title = st.session_state.get(
        "saved_editor_title", "Untitled document"
    )
    saved_content = st.session_state.get("saved_editor_content", "")

    if current_title != saved_title or current_content != saved_content:
        st.session_state.show_new_document_warning = True
    else:
        create_new_document()


def cancel_new_document():
    st.session_state.show_new_document_warning = False


def editor_page():
    page_header("YOUR WRITING SPACE", "Text Editor", "Keep it simple. Let the words do the work.")

    if not st.session_state.editor_initialized:
        st.session_state.editor_widget = st.session_state.editor_content
        st.session_state.editor_initialized = True

    top1, top2 = st.columns([3, 1])

    with top1:
        title = st.text_input(
            "Document title",
            key="editor_title",
            label_visibility="collapsed",
            placeholder="Untitled document"
        )

    with top2:
        st.button(
            "＋ New document",
            use_container_width=True,
            on_click=request_new_document
        )

    # Unsaved changes warning
    if st.session_state.show_new_document_warning:
        st.warning(
            "You have unsaved changes. "
            "Creating a new document will discard them."
        )

        warning_col1, warning_col2 = st.columns(2)

        with warning_col1:
            st.button(
                "Discard changes",
                type="primary",
                use_container_width=True,
                on_click=create_new_document
            )

        with warning_col2:
            st.button(
                "Keep editing",
                use_container_width=True,
                on_click=cancel_new_document
            )

    # Editor panel - always visible
    st.markdown('<div class="panel">', unsafe_allow_html=True)

    tool1, tool2, tool3, tool4, tool5, tool6 = st.columns(6)

    with tool1:
        if st.button("↶ Undo", use_container_width=True, disabled=not st.session_state.undo_stack):
            current = st.session_state.editor_widget
            previous = st.session_state.undo_stack.pop()
            st.session_state.redo_stack.append(current)
            st.session_state.editor_content = previous
            st.session_state.previous_editor_value = previous
            st.session_state.editor_widget = previous
            st.rerun()

    with tool2:
        if st.button("↷ Redo", use_container_width=True, disabled=not st.session_state.redo_stack):
            current = st.session_state.editor_widget
            following = st.session_state.redo_stack.pop()
            st.session_state.undo_stack.append(current)
            st.session_state.editor_content = following
            st.session_state.previous_editor_value = following
            st.session_state.editor_widget = following
            st.rerun()

    with tool3:
        if st.button("⌕ Find", use_container_width=True):
            st.session_state.show_find = not st.session_state.get("show_find", False)
            st.session_state.show_replace = False

    with tool4:
        if st.button("⇄ Replace", use_container_width=True):
            st.session_state.show_replace = not st.session_state.get("show_replace", False)
            st.session_state.show_find = True

    with tool5:
        content_for_download = st.session_state.get(
            "editor_widget", st.session_state.editor_content
        )
        st.download_button(
            "↓ Download",
            content_for_download,
            file_name=(title or "document") + ".txt",
            mime="text/plain",
            use_container_width=True
        )

    with tool6:
        if st.button("⌫ Clear", use_container_width=True):
            st.session_state.undo_stack.append(st.session_state.editor_widget)
            st.session_state.redo_stack.clear()
            st.session_state.editor_widget = ""
            st.session_state.editor_content = ""
            st.session_state.previous_editor_value = ""
            st.rerun()

    # Find functionality
    if st.session_state.get("show_find", False):
        f1, f2 = st.columns([3, 1])

        with f1:
            st.text_input(
                "Find text",
                key="find_query",
                placeholder="Enter text to find"
            )

        with f2:
            st.write("")
            if st.button("Find next", use_container_width=True):
                q = st.session_state.get("find_query", "")
                content = st.session_state.get("editor_widget", "")

                if q:
                    start = st.session_state.get("find_position", 0)
                    pos = content.lower().find(q.lower(), start)

                    if pos == -1:
                        pos = content.lower().find(q.lower(), 0)

                    if pos >= 0:
                        st.session_state.find_position = pos + len(q)
                        st.success(f"Found match at character {pos + 1}.")
                    else:
                        st.warning("No matching text found.")

        # Replace functionality
        if st.session_state.get("show_replace", False):
            r1, r2, r3 = st.columns([2, 2, 1])

            with r1:
                st.text_input(
                    "Replace with",
                    key="replace_value",
                    placeholder="Replacement text"
                )

            with r2:
                st.write("")
                st.caption("Replace selected term throughout the document")

            with r3:
                st.write("")
                if st.button("Replace all", use_container_width=True):
                    q = st.session_state.get("find_query", "")
                    replacement = st.session_state.get("replace_value", "")

                    if q:
                        old = st.session_state.editor_widget
                        new = re.sub(
                            re.escape(q),
                            lambda _: replacement,
                            old,
                            flags=re.IGNORECASE
                        )

                        if new != old:
                            st.session_state.undo_stack.append(old)
                            st.session_state.redo_stack.clear()
                            st.session_state.editor_widget = new
                            st.session_state.editor_content = new
                            st.session_state.previous_editor_value = new

                            st.success(
                                f"Replaced {len(re.findall(re.escape(q), old, flags=re.IGNORECASE))} occurrence(s)."
                            )
                            st.rerun()
                        else:
                            st.warning("No matching text found.")

    # Main writing area
    st.text_area(
        "Document content",
        key="editor_widget",
        height=430,
        placeholder="Start writing your thoughts here...",
        label_visibility="collapsed",
        on_change=record_editor_change
    )

    current_text = st.session_state.editor_widget

    words = len(current_text.split()) if current_text.strip() else 0
    chars = len(current_text)
    lines = len(current_text.splitlines()) if current_text else 1

    st.markdown('</div>', unsafe_allow_html=True)

    # Document statistics
    st.write("")
    m1, m2, m3 = st.columns(3)
    m1.metric("Words", words)
    m2.metric("Characters", chars)
    m3.metric("Lines", lines)

    # Save document
    save_col, info_col = st.columns([1, 3])

    with save_col:
        if st.button("Save document", type="primary", use_container_width=True):
            doc_id = save_document(
                st.session_state.user_id,
                title,
                current_text,
                st.session_state.current_doc_id
            )

            st.session_state.current_doc_id = doc_id
            st.session_state.editor_content = current_text
            st.session_state.previous_editor_value = current_text
            st.session_state.saved_editor_title = title
            st.session_state.saved_editor_content = current_text

            st.success("Document saved successfully.")

    with info_col:
        st.caption("Tip: Use Ctrl/Cmd + Z for Undo and Ctrl/Cmd + Y for Redo after editing.")

 

# -------------------- MAIN PAGES --------------------
def dashboard_page():
    page_header("YOUR WORKSPACE", f"Good to see you, {st.session_state.username}.",
                "A fresh page is always a good place to start.")
    st.markdown("""
    <div class="hero">
      <div style="font-size:10px;letter-spacing:1.7px;font-weight:800;color:#c6c6ff;">READY WHEN YOU ARE</div>
      <h2 style="margin-top:10px;">Start writing something great.</h2>
      <p>Open a clean page and let your ideas flow.</p>
    </div>
    """, unsafe_allow_html=True)
    docs = get_documents(st.session_state.user_id)
    st.write("")
    c1, c2 = st.columns(2)
    c1.metric("Saved documents", len(docs))
    c2.metric("Workspace", "Personal")
    st.subheader("Recent documents")
    if docs:
        for doc in docs[:5]:
            with st.container(border=True):
                c1, c2 = st.columns([4, 1])
                c1.markdown(f"**📄 {doc['title']}**")
                c1.caption(f"Last updated: {doc['updated_at']}")
                if c2.button("Open", key=f"open_dash_{doc['id']}", use_container_width=True):
                    load_editor_document(doc)
                    st.rerun()
    else:
        st.info("Your saved documents will appear here. Create your first document from the Text Editor page.")

def documents_page():
    page_header("YOUR LIBRARY", "My Documents", "All your saved writing, together.")
    docs = get_documents(st.session_state.user_id)
    if not docs:
        st.info("No documents yet. Open Text Editor to create your first document.")
        return
    for doc in docs:
        with st.container(border=True):
            a, b, c = st.columns([4, 1, 1])
            a.markdown(f"**📄 {doc['title']}**")
            a.caption(f"Updated: {doc['updated_at']} · {len(doc['content'])} characters")
            if b.button("Open", key=f"open_doc_{doc['id']}", use_container_width=True):
                load_editor_document(doc)
                st.rerun()
            if c.button("Delete", key=f"delete_doc_{doc['id']}", use_container_width=True):
                delete_document(st.session_state.user_id, doc["id"])
                st.success("Document deleted.")
                st.rerun()

def profile_page():
    page_header("ACCOUNT", "Your Profile", "Your WriteSpace account details.")
    st.markdown('<div class="panel">', unsafe_allow_html=True)
    st.subheader(st.session_state.username)
    st.write("Personal WriteSpace account")
    st.caption("Your documents are associated with your account.")
    st.markdown('</div>', unsafe_allow_html=True)

# -------------------- APP ROUTER --------------------
if not st.session_state.authenticated:
    auth_page()
else:
    with st.sidebar:
        st.markdown('<div class="brand"><span class="brand-mark">W</span>WriteSpace</div>', unsafe_allow_html=True)
        st.caption("YOUR PERSONAL WRITING SPACE")
        page = st.radio(
            "NAVIGATION",
            ["Dashboard", "Text Editor", "My Documents", "Profile"],
            index=["Dashboard", "Text Editor", "My Documents", "Profile"].index(st.session_state.page)
            if st.session_state.page in ["Dashboard", "Text Editor", "My Documents", "Profile"] else 0
        )
        st.session_state.page = page
        st.divider()
        st.markdown(f"**{st.session_state.username}**")
        if st.button("Log out", use_container_width=True, type="secondary"):
            for key in list(st.session_state.keys()):
                del st.session_state[key]
            st.rerun()

    if st.session_state.page == "Dashboard":
        dashboard_page()
    elif st.session_state.page == "Text Editor":
        editor_page()
    elif st.session_state.page == "My Documents":
        documents_page()
    elif st.session_state.page == "Profile":
        profile_page()
