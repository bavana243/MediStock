from datetime import date
from decimal import Decimal
import secrets

from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from models.database import Batch, Medicine, Sale, SaleRequest, StockMovement, db


sales_bp = Blueprint("sales", __name__)


@sales_bp.before_request
def require_login():
    if "user_id" not in session:
        return redirect(url_for("auth.login"))


@sales_bp.route("/sales", methods=["GET", "POST"])
def index():
    if request.method == "POST":
        request_token = request.form.get("request_token", "").strip()
        if not request_token:
            flash("This sale form has expired. Please try again.", "danger")
            return redirect(url_for("sales.index"))

        try:
            medicine_id = int(request.form["medicine_id"])
            quantity = int(request.form["quantity"])
            sale_date = date.fromisoformat(request.form.get("sale_date") or date.today().isoformat())
            if quantity <= 0:
                raise ValueError

            db.session.rollback()
            with db.session.begin():
                sale_request = SaleRequest(
                    request_token=request_token,
                    user_id=session["user_id"],
                )
                db.session.add(sale_request)
                db.session.flush()

                medicine = db.session.get(Medicine, medicine_id)
                if medicine is None:
                    raise ValueError("medicine")

                batch_query = Batch.query.filter(
                    Batch.medicine_id == medicine_id,
                    Batch.available_quantity > 0,
                    Batch.expiry_date >= sale_date,
                )
                batches = (
                    batch_query.order_by(Batch.expiry_date, Batch.id)
                    .with_for_update()
                    .all()
                )

                remaining = quantity
                allocated = []
                for batch in batches:
                    if remaining <= 0:
                        break
                    take = min(remaining, batch.available_quantity)
                    allocated.append((batch, take))
                    remaining -= take

                if remaining:
                    raise ValueError("insufficient")

                unit_price = Decimal(str(medicine.selling_price))
                total = unit_price * quantity
                for batch, take in allocated:
                    batch.available_quantity -= take
                    sale = Sale(
                        user_id=session["user_id"],
                        sale_request_id=sale_request.id,
                        medicine_id=medicine.id,
                        batch_id=batch.id,
                        quantity=take,
                        unit_price=unit_price,
                        total_amount=unit_price * take,
                        sale_date=sale_date,
                    )
                    db.session.add(sale)
                    db.session.add(StockMovement(
                        medicine_id=medicine.id,
                        batch_id=batch.id,
                        movement_type="OUT",
                        quantity=take,
                        reference=f"SALE-{sale_date}",
                        notes="FEFO sale allocation",
                    ))

            flash(f"Sale recorded for {quantity} units (total {total:.2f}).", "success")
            return redirect(url_for("sales.index"))
        except IntegrityError:
            db.session.rollback()
            flash("This sale has already been submitted.", "warning")
        except ValueError as error:
            db.session.rollback()
            messages = {
                "insufficient": "Insufficient available stock.",
                "medicine": "The selected medicine does not exist.",
                "batch": "The selected batch is invalid.",
            }
            message = messages.get(str(error), "Invalid sale details.")
            flash(message, "danger")
        except SQLAlchemyError:
            db.session.rollback()
            current_app.logger.exception("Sale transaction failed")
            flash("The sale could not be recorded. No stock was changed.", "danger")

    sales = Sale.query.order_by(Sale.sale_date.desc(), Sale.id.desc()).all()
    medicines = Medicine.query.order_by(Medicine.name).all()
    return render_template(
        "sales.html",
        sales=sales,
        medicines=medicines,
        today=date.today().isoformat(),
        request_token=secrets.token_urlsafe(32),
    )
