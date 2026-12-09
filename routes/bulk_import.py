from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for
from sqlalchemy.exc import SQLAlchemyError

from models.database import Batch, Medicine, StockMovement, db
from services.csv_import_service import (
    load_staged_import,
    prepare_import,
    purge_expired_stages,
    read_csv_upload,
    remove_staged_import,
    store_staged_import,
)


bulk_import_bp = Blueprint("bulk_import", __name__, url_prefix="/imports")


@bulk_import_bp.route("/", methods=["GET"])
def index():
    purge_expired_stages()
    _discard_current_stage()
    return render_template("bulk_import.html")


@bulk_import_bp.route("/preview", methods=["POST"])
def preview():
    import_type = request.form.get("import_type", "")
    upload = request.files.get("csv_file")
    try:
        columns, raw_rows = read_csv_upload(upload, import_type)
        records = prepare_import(import_type, raw_rows)
        token = store_staged_import(import_type, raw_rows, session["user_id"])
    except (OSError, ValueError) as error:
        flash(str(error), "danger")
        return redirect(url_for("bulk_import.index"))
    except SQLAlchemyError:
        current_app.logger.exception("CSV import preview validation failed")
        flash("The CSV could not be validated. No records were saved.", "danger")
        return redirect(url_for("bulk_import.index"))

    _discard_current_stage()
    session["bulk_import_stage"] = {
        "token": token,
        "import_type": import_type,
        "user_id": session["user_id"],
    }
    return render_template(
        "bulk_import.html",
        import_type=import_type,
        columns=columns,
        records=records,
        valid_count=sum(1 for record in records if not record["errors"]),
        failed_count=sum(1 for record in records if record["errors"]),
        stage_token=token,
        preview=True,
    )


@bulk_import_bp.route("/confirm", methods=["POST"])
def confirm():
    stage = session.get("bulk_import_stage", {})
    token = request.form.get("stage_token", "")
    if (
        not isinstance(stage, dict)
        or stage.get("token") != token
        or stage.get("user_id") != session.get("user_id")
        or stage.get("import_type") not in ("medicines", "batches")
    ):
        flash("This preview is invalid or has expired. Upload the CSV again.", "danger")
        return redirect(url_for("bulk_import.index"))

    try:
        payload = load_staged_import(token, session["user_id"])
    except (OSError, ValueError):
        _discard_current_stage()
        flash("This preview is invalid or has expired. Upload the CSV again.", "danger")
        return redirect(url_for("bulk_import.index"))

    import_type = payload["import_type"]
    prepared = []
    try:
        with db.session.begin():
            prepared = prepare_import(import_type, payload["rows"])
            accepted = [record for record in prepared if not record["errors"]]
            if import_type == "medicines":
                for record in accepted:
                    db.session.add(Medicine(**record["values"]))
            else:
                imported_batches = []
                for record in accepted:
                    values = record["values"]
                    batch = Batch(
                        medicine_id=values["medicine_id"],
                        batch_number=values["batch_number"],
                        manufacturing_date=values["manufacturing_date"],
                        expiry_date=values["expiry_date"],
                        quantity_received=values["quantity_received"],
                        available_quantity=values["quantity_received"],
                        purchase_price=values["purchase_price"],
                    )
                    db.session.add(batch)
                    imported_batches.append((batch, values["medicine_name"]))

                db.session.flush()
                for batch, medicine_name in imported_batches:
                    db.session.add(StockMovement(
                        medicine_id=batch.medicine_id,
                        batch_id=batch.id,
                        movement_type="IN",
                        quantity=batch.quantity_received,
                        reference=batch.batch_number,
                        notes="Batch imported from CSV",
                    ))
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("CSV import transaction failed")
        result_rows = _results_after_database_failure(prepared, payload["rows"])
        _discard_current_stage(token)
        return render_template(
            "bulk_import.html",
            result_rows=result_rows,
            import_type=import_type,
            result=True,
        )

    result_rows = [
        {
            "row_number": record["row_number"],
            "label": record["label"] or _record_label(import_type, record["raw"]),
            "status": "Imported" if not record["errors"] else "Failed",
            "message": "Imported successfully."
            if not record["errors"]
            else "; ".join(record["errors"]),
        }
        for record in prepared
    ]
    _discard_current_stage(token)
    return render_template(
        "bulk_import.html",
        result_rows=result_rows,
        import_type=import_type,
        result=True,
    )


def _record_label(import_type, raw):
    if import_type == "medicines":
        return raw.get("name", "") or "(unnamed medicine)"
    return raw.get("batch_number", "") or "(unnumbered batch)"


def _results_after_database_failure(prepared, raw_rows):
    if prepared:
        records = prepared
    else:
        records = [
            {
                "row_number": item["row_number"],
                "raw": item["values"],
                "label": "",
                "errors": [],
            }
            for item in raw_rows
        ]
    result_rows = []
    for record in records:
        message = "; ".join(record["errors"])
        if not message:
            message = "Import rolled back because saving the file failed."
        result_rows.append({
            "row_number": record["row_number"],
            "label": record["label"] or "(record)",
            "status": "Failed",
            "message": message,
        })
    return result_rows


def _discard_current_stage(token=None):
    stage = session.pop("bulk_import_stage", None)
    if token is None and isinstance(stage, dict):
        token = stage.get("token")
    if token:
        try:
            remove_staged_import(token)
        except OSError:
            current_app.logger.exception("Failed to remove staged CSV preview")
