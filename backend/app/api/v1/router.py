from fastapi import APIRouter

from app.api.v1.endpoints import (
    accounts,
    admin,
    ai,
    ai_chat,
    analytics,
    anomaly,
    auth,
    bills,
    budgets,
    categories,
    categorization,
    finance,
    forecast,
    goals,
    health,
    notifications,
    portability,
    receipts,
    savings_recs,
    schedules,
    tags,
    tasks,
    transactions,
    transfers,
    users,
)

router = APIRouter(prefix="/v1")
router.include_router(auth.router)
router.include_router(admin.router)
router.include_router(users.router)
router.include_router(finance.router)
router.include_router(accounts.router)
router.include_router(categories.router)
router.include_router(tags.router)
router.include_router(transactions.router)
router.include_router(transfers.router)
router.include_router(budgets.router)
router.include_router(goals.router)
router.include_router(schedules.router)
router.include_router(bills.router)
router.include_router(analytics.router)
router.include_router(portability.router)
router.include_router(portability.downloads)
router.include_router(receipts.router)
router.include_router(ai_chat.router)
router.include_router(categorization.router)
router.include_router(ai.router)
router.include_router(anomaly.router)
router.include_router(savings_recs.router)
router.include_router(forecast.router)
router.include_router(notifications.router)
router.include_router(health.router)
router.include_router(tasks.router)
