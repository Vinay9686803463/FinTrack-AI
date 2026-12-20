from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db.base import money
from app.models import Account, Transfer
from app.repositories.ownership import ResourceNotFound, owned
from app.services.financial_calculations import available_funds


def transfer_funds(
    session: Session,
    *,
    user_id: UUID,
    source_account_id: UUID,
    destination_account_id: UUID,
    amount: Decimal,
    transfer_date: date,
    idempotency_key: str,
    description: str | None = None,
    reference_number: str | None = None,
) -> Transfer:
    """One row represents both legs. A pre-existing caller transaction keeps commit control."""
    amount = money(amount)
    if source_account_id == destination_account_id:
        raise ValueError("Choose different accounts")
    if amount <= 0 or not idempotency_key.strip() or len(idempotency_key) > 128:
        raise ValueError("Invalid transfer amount or request key")
    values = dict(
        user_id=user_id,
        source_account_id=source_account_id,
        destination_account_id=destination_account_id,
        amount=amount,
        transfer_date=transfer_date,
        idempotency_key=idempotency_key,
        description=description,
        reference_number=reference_number,
    )
    with session.begin_nested() if session.in_transaction() else session.begin():
        # Both directions acquire locks in exactly the same UUID order.
        accounts = session.scalars(
            owned(Account, user_id)
            .where(Account.id.in_([source_account_id, destination_account_id]))
            .order_by(Account.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
        if len(accounts) != 2:
            raise ResourceNotFound("Account not found")
        if accounts[0].currency != accounts[1].currency:
            raise ValueError("Cross-currency transfers are not supported")
        request = owned(Transfer, user_id).where(Transfer.idempotency_key == idempotency_key)
        result = session.scalar(request)
        if result is None:
            if not all(account.is_active for account in accounts):
                raise ValueError("Cannot transfer using an archived account")
            # Replays must succeed even after the original consumed the entire balance.
            source = next(a for a in accounts if a.id == source_account_id)
            if available_funds(session, source) < amount:
                raise ValueError("Insufficient funds in the source account")
            result = session.scalar(
                insert(Transfer)
                .values(**values)
                .on_conflict_do_nothing(index_elements=["user_id", "idempotency_key"])
                .returning(Transfer)
            )
            # Concurrent requests using the same key with different accounts.
            if result is None:
                result = session.scalars(request).one()
        if any(getattr(result, name) != value for name, value in values.items()):
            raise ValueError("Request key was already used for a different transfer")
        return result
