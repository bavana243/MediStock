from decimal import InvalidOperation

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from sqlalchemy import asc
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from models.database import Medicine, db
from services.csv_import_service import parse_medicine_values


medicines_bp = Blueprint("medicines", __name__)


@medicines_bp.before_request
def require_login():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))


@medicines_bp.route("/medicines")
def index():
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "").strip()
    sort = request.args.get("sort", "name")

    query = Medicine.query
    if search:
        query = query.filter(Medicine.name.ilike(f"%{search}%"))
    if category:
        query = query.filter(Medicine.category == category)

    sort_column = {
        "name": Medicine.name,
        "stock": Medicine.id,
        "created": Medicine.created_at,
    }.get(sort, Medicine.name)
    query = query.order_by(asc(sort_column))
    items = query.all()
    categories = [
        row[0] for row in db.session.query(Medicine.category).distinct().order_by(Medicine.category)
    ]
    return render_template(
        "inventory.html",
        medicines=items,
        categories=categories,
        search=search,
        category=category,
    )


@medicines_bp.route("/medicines/add", methods=["GET", "POST"])
def add():
    if request.method == "POST":
        try:
            values = parse_medicine_values(request.form)
            duplicate = Medicine.query.filter(
                db.func.lower(Medicine.name) == values["name"].lower()
            ).first()
            if duplicate:
                raise ValueError("duplicate")
            medicine = Medicine(**values)
            db.session.add(medicine)
            db.session.commit()
            flash("Medicine added successfully.", "success")
            return redirect(url_for("medicines.index"))
        except (KeyError, ValueError, OverflowError, InvalidOperation) as error:
            db.session.rollback()
            if str(error) == "duplicate":
                flash("A medicine with this name already exists.", "danger")
            else:
                flash("Please enter valid medicine details.", "danger")
        except IntegrityError:
            db.session.rollback()
            flash("A medicine with this name already exists.", "danger")
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Medicine creation failed")
            flash("The medicine could not be saved. No changes were made.", "danger")

    return render_template("add_medicine.html")


@medicines_bp.route("/medicines/<int:medicine_id>")
def detail(medicine_id):
    medicine = db.get_or_404(Medicine, medicine_id)
    return render_template("medicine_details.html", medicine=medicine)


@medicines_bp.route("/medicines/<int:medicine_id>/edit", methods=["GET", "POST"])
def edit(medicine_id):
    medicine = db.get_or_404(Medicine, medicine_id)
    if request.method == "POST":
        try:
            values = parse_medicine_values(request.form)
            duplicate = Medicine.query.filter(
                db.func.lower(Medicine.name) == values["name"].lower(),
                Medicine.id != medicine.id,
            ).first()
            if duplicate:
                raise ValueError("duplicate")

            for field, value in values.items():
                setattr(medicine, field, value)
            db.session.commit()
        except (KeyError, ValueError, OverflowError, InvalidOperation) as error:
            db.session.rollback()
            if str(error) == "duplicate":
                flash("A medicine with this name already exists.", "danger")
            else:
                flash("Please enter valid medicine details.", "danger")
        except IntegrityError:
            db.session.rollback()
            flash("A medicine with this name already exists.", "danger")
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Medicine update failed")
            flash("The medicine could not be updated. No changes were saved.", "danger")
        else:
            flash("Medicine updated successfully.", "success")
            return redirect(url_for("medicines.detail", medicine_id=medicine.id))
    return render_template("edit_medicine.html", medicine=medicine)


@medicines_bp.route("/medicines/<int:medicine_id>/delete", methods=["POST"])
def delete(medicine_id):
    medicine = db.get_or_404(Medicine, medicine_id)
    if medicine.batches or medicine.sales:
        flash("Cannot delete: related batches or sales exist.", "danger")
        return redirect(url_for("medicines.detail", medicine_id=medicine_id))
    try:
        db.session.delete(medicine)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Medicine deletion failed")
        flash("The medicine could not be deleted. No changes were made.", "danger")
        return redirect(url_for("medicines.detail", medicine_id=medicine_id))
    flash("Medicine deleted.", "success")
    return redirect(url_for("medicines.index"))
