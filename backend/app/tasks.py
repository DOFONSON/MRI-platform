import logging
import os
import time

from celery import Celery
from celery.signals import heartbeat_sent
from redis import Redis

from .config import REDIS_URL
from .worker import queue_ids, run_job

app = Celery("mri", broker=REDIS_URL)
app.conf.update(task_ignore_result=True, task_acks_late=True,
                task_reject_on_worker_lost=True, worker_prefetch_multiplier=1,
                broker_connection_retry_on_startup=True,
                broker_transport_options={"visibility_timeout": 86400},
                broker_connection_timeout=5, accept_content=["json"], task_serializer="json")


@heartbeat_sent.connect
def report_worker_health(**_):
    try:
        Redis.from_url(REDIS_URL, socket_timeout=2, socket_connect_timeout=2).set(
            "mri:worker:alive", "1", ex=30
        )
    except Exception:
        logging.warning("Could not report worker heartbeat")


@app.task(name="mri.process")
def process(job_id):
    run_job(job_id)


def dispatch():
    redis = Redis.from_url(REDIS_URL, socket_timeout=5, socket_connect_timeout=5)
    while True:
        try:
            for job_id in queue_ids():
                key = f"mri:dispatched:{job_id}"
                if redis.set(key, "1", nx=True, ex=120):
                    try:
                        process.apply_async(args=[job_id], expires=120, retry=False)
                    except Exception:
                        redis.delete(key)
                        raise
        except Exception:
            logging.exception("MRI dispatch failed")
        time.sleep(3)


if __name__ == "__main__":
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
    dispatch()

