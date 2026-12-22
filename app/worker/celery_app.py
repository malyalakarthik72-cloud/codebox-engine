from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "mini_online_judge",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.worker.tasks"],
)

celery_app.conf.update(
    result_expires=86400,
    task_track_started=True,
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    task_soft_time_limit=25,
    task_time_limit=30,
)
