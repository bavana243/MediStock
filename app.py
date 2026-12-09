import os

from dotenv import load_dotenv
from flask import Flask, redirect, url_for

load_dotenv()

from config import Config
from models.database import User, db


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_object(Config)

    if test_config:
        app.config.update(test_config)
    app.config.setdefault("BULK_IMPORT_MAX_REQUEST_BYTES", 1200000)

    db.init_app(app)

    import secrets
    from flask import abort, request, session

    @app.before_request
    def ensure_csrf_token():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_hex(32)
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            if (
                request.endpoint
                and request.endpoint.startswith("bulk_import.")
                and request.content_length is not None
                and request.content_length > app.config["BULK_IMPORT_MAX_REQUEST_BYTES"]
            ):
                abort(413, description="CSV upload exceeds the allowed size.")
            supplied = request.form.get("csrf_token") or request.headers.get("X-CSRFToken")
            if supplied != session["csrf_token"]:
                abort(400, description="Invalid or missing CSRF token.")

    @app.before_request
    def require_active_administrator():
        if request.endpoint in (None, "auth.login", "static"):
            return

        user_id = session.get("user_id")
        user = db.session.get(User, user_id) if user_id is not None else None
        if user is None or not user.is_active or user.role != "administrator":
            session.clear()
            db.session.rollback()
            return redirect(url_for("auth.login"))
        db.session.rollback()

    from routes.auth import auth_bp
    from routes.dashboard import dashboard_bp
    from routes.medicines import medicines_bp
    from routes.batches import batches_bp
    from routes.sales import sales_bp
    from routes.expiry import expiry_bp
    from routes.predictions import predictions_bp
    from routes.reports import reports_bp
    from routes.bulk_import import bulk_import_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(medicines_bp)
    app.register_blueprint(batches_bp)
    app.register_blueprint(sales_bp)
    app.register_blueprint(expiry_bp)
    app.register_blueprint(predictions_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(bulk_import_bp)

    with app.app_context():
        db.create_all()
        from models.database import seed_demo_admin_if_empty
        seed_demo_admin_if_empty(app)

    @app.context_processor
    def utility_processor():
        return {"app_name": "MediStock"}

    @app.errorhandler(404)
    def page_not_found(error):
        from flask import render_template
        return render_template("404.html"), 404

    @app.cli.command("create-admin")
    def create_admin_command():
        """Create an administrator without storing a password in source code."""
        import getpass
        from werkzeug.security import generate_password_hash
        from models.database import User

        username = input("Username: ").strip()
        full_name = input("Full name: ").strip()
        password = getpass.getpass("Password: ")
        if not username or not password:
            print("Username and password are required.")
            return
        if User.query.filter_by(username=username).first():
            print("That username already exists.")
            return
        db.session.add(
            User(
                username=username,
                full_name=full_name or username,
                password_hash=generate_password_hash(password),
                role="administrator",
            )
        )
        db.session.commit()
        print("Administrator created.")

    return app


app = create_app()

if __name__ == "__main__":
    app.run(debug=os.getenv("FLASK_DEBUG", "0") == "1")
