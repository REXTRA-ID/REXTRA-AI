# app/api/v1/dependencies/token.py
import json
import uuid
from datetime import datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.db.models.token import TokenLedger, TokenWallet

# Unlocking the Ikigai phase of Tes Profil Karier. RIASEC itself is free.
IKIGAI_TOKEN_COST = 3


def insufficient_tokens(balance: int, required: int) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_402_PAYMENT_REQUIRED,
        detail={
            "error": "insufficient_tokens",
            "message": f"Token belum cukup. Butuh {required} token, saldomu {balance}.",
            "balance": balance,
            "required": required,
        },
    )


def charge_tokens(
    db: Session,
    user_id: uuid.UUID,
    amount: int,
    description: str,
    metadata: dict,
) -> TokenWallet:
    """Take `amount` tokens from the user's wallet and record it in the ledger.

    Locks the wallet row; does not commit. A user without a wallet has a
    balance of 0. Raises 402 when the balance is too low.
    """
    wallet = (
        db.query(TokenWallet)
        .filter(TokenWallet.user_id == user_id)
        .with_for_update()
        .first()
    )
    balance = wallet.balance if wallet else 0
    if wallet is None or balance < amount:
        raise insufficient_tokens(balance, amount)

    now = datetime.now(timezone.utc)
    wallet.balance = balance - amount
    wallet.updated_at = now
    db.add(TokenLedger(
        id=uuid.uuid4(),
        occurred_at=now,
        wallet_id=wallet.id,
        direction="OUT",
        amount=amount,
        balance_before=balance,
        balance_after=balance - amount,
        # The Go backend validates source_type against TOPUP | MEMBERSHIP |
        # USAGE | ADJUSTMENT | REFUND | EXPIRED.
        source_type="USAGE",
        source_id=None,
        description=description,
        metadata_=json.dumps(metadata),
        created_at=now,
    ))
    return wallet
