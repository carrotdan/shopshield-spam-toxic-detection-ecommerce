from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from app.db.session import SessionLocal
from app.worker.claim import claim_batch
from tests.conftest import bearer
from tests.test_events import event_payload


def test_two_workers_never_claim_the_same_event(client, tenant):
    for index in range(10):
        response = client.post(
            "/v1/events", headers=bearer(tenant.api_key), json=event_payload(f"claim_{index}")
        )
        assert response.status_code == 202

    barrier = Barrier(2)

    def claim(worker: str) -> set[str]:
        with SessionLocal() as db:
            barrier.wait(timeout=5)
            return {str(event.id) for event in claim_batch(db, worker, 10)}

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(claim, "worker-1")
        second = pool.submit(claim, "worker-2")
        claimed = first.result() | second.result()
        overlap = first.result() & second.result()

    assert not overlap
    assert len(claimed) == 10
