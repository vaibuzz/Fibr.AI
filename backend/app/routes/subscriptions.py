"""
Step 6: Subscriptions Route
============================
CRUD endpoints for webhook subscriptions.

Endpoints:
  POST   /api/subscriptions        → Create subscription
  GET    /api/subscriptions        → List all (limit 50, active + inactive)
  GET    /api/subscriptions/{id}   → Get one by ID
  DELETE /api/subscriptions/{id}   → Soft-delete (is_active=False, NOT hard delete)

Soft-delete rationale: hard DELETE orphans delivery_attempts rows (FK violation).
is_active=False preserves history and FK integrity while hiding from fan-out queries.
Step 7 (ingest.py) filters WHERE is_active=True for fan-out.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models import Subscription
from app.schemas import SubscriptionCreate, SubscriptionResponse

router = APIRouter()


@router.post(
    "/subscriptions",
    response_model=SubscriptionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_subscription(
    body: SubscriptionCreate,
    session: AsyncSession = Depends(get_session),
) -> SubscriptionResponse:
    """Create a new webhook subscription."""
    sub = Subscription(
        client_name=body.client_name,
        target_url=body.target_url,
        secret=body.secret,
        event_filter=body.event_filter,
    )
    session.add(sub)
    await session.flush()   # flush so sub.id is populated before returning
    return SubscriptionResponse.model_validate(sub)


@router.get(
    "/subscriptions",
    response_model=list[SubscriptionResponse],
)
async def list_subscriptions(
    session: AsyncSession = Depends(get_session),
) -> list[SubscriptionResponse]:
    """Return all subscriptions (active and inactive), newest first, max 50."""
    result = await session.execute(
        select(Subscription)
        .order_by(Subscription.created_at.desc())
        .limit(50)
    )
    subs = result.scalars().all()
    return [SubscriptionResponse.model_validate(s) for s in subs]


@router.get(
    "/subscriptions/{subscription_id}",
    response_model=SubscriptionResponse,
)
async def get_subscription(
    subscription_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> SubscriptionResponse:
    """Return one subscription by ID."""
    sub = await session.get(Subscription, subscription_id)
    if sub is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Subscription {subscription_id} not found",
        )
    return SubscriptionResponse.model_validate(sub)


@router.delete(
    "/subscriptions/{subscription_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_subscription(
    subscription_id: uuid.UUID,
    session: AsyncSession = Depends(get_session),
) -> None:
    """
    Soft-delete: set is_active=False.
    Does NOT remove the row — preserves FK integrity with delivery_attempts.
    Step 7 fan-out filters WHERE is_active=True, so this subscription stops
    receiving new events immediately.
    """
    sub = await session.get(Subscription, subscription_id)
    if sub is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Subscription {subscription_id} not found",
        )
    sub.is_active = False
