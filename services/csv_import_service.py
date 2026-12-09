import csv
import io
import json
import os
import re
import secrets
import tempfile
import time
from datetime import date
from decimal import Decimal, InvalidOperation

from flask import current_app

from models.database import Batch, Medicine, db


MAX_CSV_BYTES = 1024 * 1024
MAX_CSV_ROWS = 500
PREVIEW_TTL_SECONDS = 15 * 60
MAX_PRICE = Decimal("99999999.99")
MAX_REORDER_LEVEL = 2147483647
MAX_QUANTITY = 2147483647

MEDICINE_COLUMNS = (
    "name",
    "category",
    "manufacturer",
    "unit",
    "purchase_price",
    "selling_price",
    "reorder_level",
    "description",
)
MEDICINE_REQUIRED_COLUMNS = MEDICINE_COLUMNS[:-1]
BATCH_COLUMNS = (
    "medicine_name",
    "batch_number",
    "manufacturing_date",
    "expiry_date",
    "quantity_received",
    "purchase_price",
)


def parse_medicine_values(form):
    name = form["name"].strip()
    category = form["category"].strip()
    manufacturer = form["manufacturer"].strip()
    unit = form["unit"].strip()
    description = form.get("description", "").strip()
    purchase_price = Decimal(form["purchase_price"])
    selling_price = Decimal(form["selling_price"])
    reorder_level = int(form["reorder_level"])

    if (
        not name
        or len(name) > 160
        or not category
        or len(category) > 80
        or not manufacturer
        or len(manufacturer) > 160
        or not unit
        or len(unit) > 30
        or not _valid_price(purchase_price)
        or not _valid_price(selling_price)
        or not 0 <= reorder_level <= MAX_REORDER_LEVEL
    ):
        raise ValueError("Invalid medicine details.")

    return {
        "name": name,
        "category": category,
        "manufacturer": manufacturer,
        "description": description,
        "unit": unit,
        "purchase_price": purchase_price,
        "selling_price": selling_price,
        "reorder_level": reorder_level,
    }


def parse_batch_values(form):
    manufacturing_text = form["manufacturing_date"].strip()
    expiry_text = form["expiry_date"].strip()
    manufacturing_date = date.fromisoformat(manufacturing_text)
    expiry_date = date.fromisoformat(expiry_text)
    quantity_received = int(form["quantity_received"])
    purchase_price = Decimal(form["purchase_price"])
    batch_number = form["batch_number"].strip()

    if (
        manufacturing_date.isoformat() != manufacturing_text
        or expiry_date.isoformat() != expiry_text
        or manufacturing_date >= expiry_date
        or quantity_received <= 0
        or quantity_received > MAX_QUANTITY
        or not batch_number
        or len(batch_number) > 80
        or not _valid_price(purchase_price)
    ):
        raise ValueError("Invalid batch details.")

    return {
        "batch_number": batch_number,
        "manufacturing_date": manufacturing_date,
        "expiry_date": expiry_date,
        "quantity_received": quantity_received,
        "purchase_price": purchase_price,
    }


def _valid_price(price):
    return (
        price.is_finite()
        and Decimal("0") <= price <= MAX_PRICE
        and price.quantize(Decimal("0.01")) == price
    )


def read_csv_upload(upload, import_type):
    if import_type not in ("medicines", "batches"):
        raise ValueError("Choose a medicine or batch CSV.")
    if not upload or not upload.filename or not upload.filename.lower().endswith(".csv"):
        raise ValueError("Select a CSV file.")

    content = upload.stream.read(MAX_CSV_BYTES + 1)
    if len(content) > MAX_CSV_BYTES:
        raise ValueError("CSV files must be 1 MB or smaller.")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError("CSV files must use UTF-8 encoding.") from error

    reader = csv.DictReader(io.StringIO(text, newline=""))
    if not reader.fieldnames:
        raise ValueError("The CSV must include a header row.")

    columns = [column.strip().lower() for column in reader.fieldnames if column]
    allowed = set(MEDICINE_COLUMNS if import_type == "medicines" else BATCH_COLUMNS)
    required = set(MEDICINE_REQUIRED_COLUMNS if import_type == "medicines" else BATCH_COLUMNS)
    if len(columns) != len(reader.fieldnames) or len(set(columns)) != len(columns):
        raise ValueError("The CSV header contains an empty or duplicate column.")
    missing = sorted(required.difference(columns))
    unsupported = sorted(set(columns).difference(allowed))
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing) + ".")
    if unsupported:
        raise ValueError("Unsupported columns: " + ", ".join(unsupported) + ".")

    reader.fieldnames = columns
    rows = []
    for row_number, row in enumerate(reader, start=2):
        if row_number - 1 > MAX_CSV_ROWS:
            raise ValueError("CSV files may contain at most 500 data rows.")
        values = {
            key: (value or "").strip()
            for key, value in row.items()
            if key is not None
        }
        if not any(values.values()) and not row.get(None):
            continue
        values["_extra_columns"] = bool(row.get(None))
        rows.append({"row_number": row_number, "values": values})

    if not rows:
        raise ValueError("The CSV contains no data rows.")
    return columns, rows


def prepare_import(import_type, raw_rows):
    if import_type not in ("medicines", "batches"):
        raise ValueError("Unknown import type.")

    prepared = []
    for item in raw_rows:
        raw = item["values"]
        record = {
            "row_number": item["row_number"],
            "raw": raw,
            "label": "",
            "errors": [],
            "values": None,
        }
        if raw.get("_extra_columns"):
            record["errors"].append("Row contains more values than the header.")
        try:
            if import_type == "medicines":
                record["values"] = parse_medicine_values(raw)
                record["label"] = record["values"]["name"]
            else:
                record["values"] = parse_batch_values(raw)
                record["label"] = record["values"]["batch_number"]
                record["values"]["medicine_name"] = raw.get("medicine_name", "").strip()
                if not record["values"]["medicine_name"]:
                    record["errors"].append("Medicine name is required for matching.")
        except KeyError as error:
            record["errors"].append("Missing value for " + str(error.args[0]) + ".")
        except (ValueError, InvalidOperation, OverflowError):
            record["errors"].append(
                "Medicine values are invalid."
                if import_type == "medicines"
                else "Batch values are invalid."
            )
        prepared.append(record)

    valid_records = [record for record in prepared if record["values"] is not None]
    if import_type == "medicines":
        _check_medicine_duplicates(valid_records)
    else:
        _check_batch_duplicates_and_matches(valid_records)
    return prepared


def _check_medicine_duplicates(records):
    existing_names = {
        name.casefold()
        for (name,) in db.session.query(Medicine.name).all()
    }
    counts = {}
    for record in records:
        name_key = record["values"]["name"].casefold()
        counts[name_key] = counts.get(name_key, 0) + 1

    for record in records:
        name_key = record["values"]["name"].casefold()
        if name_key in existing_names:
            record["errors"].append("A medicine with this name already exists.")
        if counts[name_key] > 1:
            record["errors"].append("This medicine name appears more than once in the CSV.")


def _check_batch_duplicates_and_matches(records):
    existing_numbers = {
        number
        for (number,) in db.session.query(Batch.batch_number).all()
    }
    medicines = db.session.query(Medicine.id, Medicine.name).all()
    medicine_ids = {name.casefold(): medicine_id for medicine_id, name in medicines}
    counts = {}
    for record in records:
        number = record["values"]["batch_number"]
        counts[number] = counts.get(number, 0) + 1

    for record in records:
        values = record["values"]
        number = values["batch_number"]
        if number in existing_numbers:
            record["errors"].append("A batch with this number already exists.")
        if counts[number] > 1:
            record["errors"].append("This batch number appears more than once in the CSV.")

        medicine_key = values["medicine_name"].casefold()
        medicine_id = medicine_ids.get(medicine_key)
        if medicine_id is None:
            record["errors"].append("No existing medicine matches this medicine name.")
        else:
            values["medicine_id"] = medicine_id


def store_staged_import(import_type, raw_rows, user_id):
    purge_expired_stages()
    token = secrets.token_urlsafe(32)
    path = _stage_path(token)
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    payload = {
        "import_type": import_type,
        "user_id": user_id,
        "created_at": time.time(),
        "rows": raw_rows,
    }
    with open(path, "x", encoding="utf-8") as staged_file:
        json.dump(payload, staged_file, ensure_ascii=False)
    return token


def load_staged_import(token, user_id):
    if not _valid_token(token):
        raise ValueError("This preview is invalid or has expired. Upload the CSV again.")
    path = _stage_path(token)
    with open(path, "r", encoding="utf-8") as staged_file:
        payload = json.load(staged_file)
    if (
        payload.get("user_id") != user_id
        or time.time() - payload.get("created_at", 0) > PREVIEW_TTL_SECONDS
        or payload.get("import_type") not in ("medicines", "batches")
    ):
        remove_staged_import(token)
        raise ValueError("This preview is invalid or has expired. Upload the CSV again.")
    return payload


def remove_staged_import(token):
    if not _valid_token(token):
        return
    path = _stage_path(token)
    try:
        os.remove(path)
    except FileNotFoundError:
        pass


def purge_expired_stages():
    directory = _staging_directory()
    if not os.path.isdir(directory):
        return
    cutoff = time.time() - PREVIEW_TTL_SECONDS
    for entry in os.scandir(directory):
        token = entry.name[:-5] if entry.name.endswith(".json") else ""
        if entry.is_file() and _valid_token(token):
            if entry.stat().st_mtime < cutoff:
                os.remove(entry.path)


def _staging_directory():
    return current_app.config.get(
        "BULK_IMPORT_STAGING_DIR",
        os.path.join(tempfile.gettempdir(), "medistock-csv-imports"),
    )


def _valid_token(token):
    return isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{40,50}", token) is not None


def _stage_path(token):
    if not _valid_token(token):
        raise ValueError("Invalid preview token.")
    return os.path.join(_staging_directory(), token + ".json")
