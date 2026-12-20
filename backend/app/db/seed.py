"""Seed global defaults only: python -m app.db.seed."""

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import Database
from app.models import Category

EXPENSE = (
    ("Food and Dining", "Utensils", "#F97316"),
    ("Groceries", "ShoppingBasket", "#22C55E"),
    ("Transportation", "Bus", "#3B82F6"),
    ("Shopping", "ShoppingBag", "#EC4899"),
    ("Entertainment", "Clapperboard", "#8B5CF6"),
    ("Healthcare", "HeartPulse", "#EF4444"),
    ("Education", "GraduationCap", "#6366F1"),
    ("Rent", "House", "#14B8A6"),
    ("Utilities", "Wrench", "#64748B"),
    ("Electricity", "Zap", "#F59E0B"),
    ("Internet", "Wifi", "#06B6D4"),
    ("Mobile Recharge", "Smartphone", "#0EA5E9"),
    ("Travel", "Plane", "#2563EB"),
    ("Clothing", "Shirt", "#A855F7"),
    ("Personal Care", "Scissors", "#DB2777"),
    ("Insurance", "ShieldCheck", "#0D9488"),
    ("Loan EMI", "Landmark", "#DC2626"),
    ("Subscriptions", "CalendarSync", "#7C3AED"),
    ("Gifts", "Gift", "#F43F5E"),
    ("Other Expenses", "Ellipsis", "#94A3B8"),
)
INCOME = (
    ("Salary", "BriefcaseBusiness", "#10B981"),
    ("Freelancing", "Laptop", "#0EA5E9"),
    ("Business", "Building2", "#6366F1"),
    ("Investments", "ChartNoAxesCombined", "#16A34A"),
    ("Interest", "Percent", "#14B8A6"),
    ("Scholarship", "GraduationCap", "#8B5CF6"),
    ("Pocket Money", "Wallet", "#84CC16"),
    ("Rental Income", "House", "#F59E0B"),
    ("Gifts", "Gift", "#EC4899"),
    ("Other Income", "CirclePlus", "#059669"),
)


def seed_categories(session: Session) -> int:
    rows = [
        dict(name=name, icon=icon, color=color, category_type=kind, is_default=True)
        for kind, categories in (("EXPENSE", EXPENSE), ("INCOME", INCOME))
        for name, icon, color in categories
    ]
    inserted = session.scalars(
        insert(Category).values(rows).on_conflict_do_nothing().returning(Category.id)
    ).all()
    return len(inserted)


def main() -> None:
    database = Database(Settings())
    try:
        with database.session() as session, session.begin():
            inserted = seed_categories(session)
            total = session.scalar(select(func.count()).where(Category.is_default))
        print(f"Inserted {inserted} default categories; total {total}.")
    except Exception:
        raise SystemExit("Seed failed. Check runtime connectivity and migration status.") from None
    finally:
        database.dispose()


if __name__ == "__main__":
    main()
