from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import sqlite3
from pathlib import Path

app = Flask(__name__)
app.config["SECRET_KEY"] = "change-this-secret-key-before-deployment"
DB_PATH = Path(__file__).with_name("editor.db")


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with get_db() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL
            )
        """)
        db.execute("""
            CREATE TABLE IF NOT EXISTS documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY(user_id) REFERENCES users(id)
            )
        """)


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            return redirect(url_for("login"))
        return view(*args, **kwargs)
    return wrapped


@app.route("/")
def index():
    return redirect(url_for("dashboard") if "user_id" in session else url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")

        if not username or not email or not password:
            flash("Please complete all fields.", "error")
        elif len(password) < 8:
            flash("Use a password with at least 8 characters.", "error")
        elif password != confirm:
            flash("Passwords do not match.", "error")
        else:
            try:
                with get_db() as db:
                    cur = db.execute(
                        "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                        (username, email, generate_password_hash(password))
                    )
                    session["user_id"] = cur.lastrowid
                    session["username"] = username
                return redirect(url_for("dashboard"))
            except sqlite3.IntegrityError:
                flash("That username or email is already registered.", "error")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        with get_db() as db:
            user = db.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session["user_id"] = user["id"]
            session["username"] = user["username"]
            return redirect(url_for("dashboard"))
        flash("Incorrect email or password.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))


@app.route("/dashboard")
@login_required
def dashboard():
    with get_db() as db:
        docs = db.execute(
            "SELECT id, title, updated_at FROM documents WHERE user_id = ? ORDER BY updated_at DESC LIMIT 6",
            (session["user_id"],)
        ).fetchall()
        total = db.execute(
            "SELECT COUNT(*) AS count FROM documents WHERE user_id = ?",
            (session["user_id"],)
        ).fetchone()["count"]
    return render_template("dashboard.html", docs=docs, total=total)


@app.route("/editor")
@login_required
def editor():
    doc_id = request.args.get("doc", type=int)
    document = None
    if doc_id:
        with get_db() as db:
            document = db.execute(
                "SELECT * FROM documents WHERE id = ? AND user_id = ?",
                (doc_id, session["user_id"])
            ).fetchone()
        if not document:
            flash("Document not found.", "error")
            return redirect(url_for("dashboard"))
    return render_template("editor.html", document=document)


@app.route("/api/documents", methods=["POST"])
@login_required
def save_document():
    data = request.get_json(silent=True) or {}
    title = (data.get("title") or "Untitled document").strip()[:120]
    content = data.get("content") or ""
    if len(content) > 1_000_000:
        return jsonify({"ok": False, "message": "Document is too large."}), 413

    doc_id = data.get("id")
    with get_db() as db:
        if doc_id:
            result = db.execute(
                "UPDATE documents SET title = ?, content = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ? AND user_id = ?",
                (title or "Untitled document", content, doc_id, session["user_id"])
            )
            if result.rowcount == 0:
                return jsonify({"ok": False, "message": "Document not found."}), 404
        else:
            cur = db.execute(
                "INSERT INTO documents (user_id, title, content) VALUES (?, ?, ?)",
                (session["user_id"], title or "Untitled document", content)
            )
            doc_id = cur.lastrowid
    return jsonify({"ok": True, "id": doc_id, "message": "Saved successfully."})


@app.route("/documents")
@login_required
def documents():
    with get_db() as db:
        docs = db.execute(
            "SELECT id, title, updated_at FROM documents WHERE user_id = ? ORDER BY updated_at DESC",
            (session["user_id"],)
        ).fetchall()
    return render_template("documents.html", docs=docs)


@app.route("/api/documents/<int:doc_id>", methods=["DELETE"])
@login_required
def delete_document(doc_id):
    with get_db() as db:
        result = db.execute(
            "DELETE FROM documents WHERE id = ? AND user_id = ?",
            (doc_id, session["user_id"])
        )
    if result.rowcount == 0:
        return jsonify({"ok": False, "message": "Document not found."}), 404
    return jsonify({"ok": True})


@app.route("/profile")
@login_required
def profile():
    with get_db() as db:
        user = db.execute("SELECT username, email FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    return render_template("profile.html", user=user)


if __name__ == "__main__":
    init_db()
    app.run(debug=True)
