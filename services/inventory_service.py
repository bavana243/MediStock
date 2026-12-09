from datetime import date


def inventory_summary(medicines):
    return {
        "total_medicines": len(medicines),
        "total_stock": sum(medicine.available_quantity for medicine in medicines),
        "low_stock": sum(
            1 for medicine in medicines
            if medicine.available_quantity <= medicine.reorder_level
        ),
        "total_batches": sum(len(medicine.batches) for medicine in medicines),
    }
