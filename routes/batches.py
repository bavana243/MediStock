from datetime import date
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, session, url_for
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from models.database import Batch, Medicine, Sale, StockMovement, db
from services.csv_import_service import parse_batch_values


batches_bp = Blueprint("batches", __name__)


@batches_bp.before_request
def require_login():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))


@batches_bp.route("/batches", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        try:
            medicine = db.get_or_404(Medicine, int(request.form["medicine_id"]))
            values = parse_batch_values(request.form)
            batch_number = values["batch_number"]
            if Batch.query.filter_by(batch_number=batch_number).first():
                raise ValueError("duplicate")

            batch = Batch(
                medicine_id=medicine.id,
                available_quantity=values["quantity_received"],
                **values,
            )
            db.session.add(batch)
            db.session.flush()
            db.session.add(StockMovement(
                medicine_id=medicine.id,
                batch_id=batch.id,
                movement_type="IN",
                quantity=values["quantity_received"],
                reference=batch.batch_number,
                notes="Batch received",
            ))
            db.session.commit()
            flash("Batch created successfully.", "success")
        except (ValueError, InvalidOperation, OverflowError):
            db.session.rollback()
            flash("Invalid batch details or duplicate batch number.", "danger")
        except KeyError:
            db.session.rollback()
            flash("Please complete all required fields.", "danger")
        except IntegrityError:
            db.session.rollback()
            flash("Invalid batch details or duplicate batch number.", "danger")
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Batch creation failed")
            flash("The batch could not be saved. No changes were made.", "danger")

    batches = Batch.query.join(Medicine).order_by(Batch.expiry_date).all()
    return render_template(
        "batches.html",
        batches=batches,
        medicines=Medicine.query.order_by(Medicine.name).all(),
    )


@batches_bp.route("/batches/<int:batch_id>/edit", methods=["GET", "POST"])
def edit(batch_id):
    batch = db.get_or_404(Batch, batch_id)
    if request.method == "POST":
        try:
            batch_number = request.form.get("batch_number", "").strip()
            manufacturing_text = request.form.get("manufacturing_date", "").strip()
            expiry_text = request.form.get("expiry_date", "").strip()
            price_text = request.form.get("purchase_price", "").strip()

            if not batch_number or len(batch_number) > 80:
                raise ValueError

            manufacturing = date.fromisoformat(manufacturing_text)
            expiry = date.fromisoformat(expiry_text)
            if (
                manufacturing.isoformat() != manufacturing_text
                or expiry.isoformat() != expiry_text
                or manufacturing >= expiry
            ):
                raise ValueError

            price = Decimal(price_text)
            if (
                not price.is_finite()
                or price < 0
                or price > Decimal("99999999.99")
                or price.quantize(Decimal("0.01")) != price
            ):
                raise ValueError

            duplicate = Batch.query.filter(
                Batch.batch_number == batch_number,
                Batch.id != batch.id,
            ).first()
            if duplicate:
                raise ValueError("duplicate")

            batch.batch_number = batch_number
            batch.manufacturing_date = manufacturing
            batch.expiry_date = expiry
            batch.purchase_price = price
            db.session.commit()
        except ValueError as error:
            db.session.rollback()
            if str(error) == "duplicate":
                flash("A batch with this number already exists.", "danger")
            else:
                flash("Please enter valid batch details.", "danger")
        except InvalidOperation:
            db.session.rollback()
            flash("Please enter a valid purchase price.", "danger")
        except IntegrityError:
            db.session.rollback()
            current_app.logger.exception("Batch update violated a database constraint")
            flash("A batch with this number already exists.", "danger")
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Batch update failed")
            flash("The batch could not be updated. No changes were saved.", "danger")
        else:
            flash("Batch updated successfully.", "success")
            return redirect(url_for("batches.index"))

    return render_template("edit_batch.html", batch=batch)


@batches_bp.route("/batches/<int:batch_id>/delete", methods=["POST"])
def delete(batch_id):
    blocked_message = None
    try:
        with db.session.begin():
            batch = (
                Batch.query.filter_by(id=batch_id)
                .with_for_update()
                .first()
            )
            if batch is None:
                abort(404)

            has_sales = db.session.query(Sale.id).filter_by(batch_id=batch.id).first()
            has_movements = (
                db.session.query(StockMovement.id)
                .filter_by(batch_id=batch.id)
                .first()
            )
            if has_sales and has_movements:
                blocked_message = (
                    "Cannot delete this batch because it has sales and "
                    "stock movement history."
                )
            elif has_sales:
                blocked_message = (
                    "Cannot delete this batch because it has sales history."
                )
            elif has_movements:
                blocked_message = (
                    "Cannot delete this batch because it has stock movement history."
                )
            else:
                db.session.delete(batch)
    except IntegrityError:
        db.session.rollback()
        current_app.logger.exception("Batch deletion was blocked by a database constraint")
        flash(
            "The batch could not be deleted because related history exists.",
            "danger",
        )
        return redirect(url_for("batches.index"))
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Batch deletion failed")
        flash("The batch could not be deleted. No changes were saved.", "danger")
        return redirect(url_for("batches.index"))

    if blocked_message:
        flash(blocked_message, "danger")
    else:
        flash("Batch deleted successfully.", "success")
    return redirect(url_for("batches.index"))
