from pathlib import Path

from locust import HttpUser, between, task


FIXTURE = (
    Path(__file__).resolve().parent
    / 'test/fixtures/regression_normal.edf'
)
EDF_BYTES = FIXTURE.read_bytes()


class EEGUser(HttpUser):
    wait_time = between(1, 2)

    def on_start(self) -> None:
        self.task_ids: list[int] = []

    @task(3)
    def health(self) -> None:
        self.client.get('/health', name='/health')

    @task(2)
    def rules(self) -> None:
        self.client.get('/rules', name='/rules')

    @task(2)
    def upload_single(self) -> None:
        response = self.client.post(
            '/tasks',
            files={
                'file': (
                    'regression_normal.edf',
                    EDF_BYTES,
                    'application/octet-stream',
                )
            },
            name='/tasks',
        )

        if response.status_code != 201:
            return

        task_id = response.json()['task_id']
        self.task_ids.append(task_id)
        if len(self.task_ids) > 20:
            self.task_ids.pop(0)

        self.client.get(
            f'/tasks/{task_id}',
            name='/tasks/{id}',
        )

    @task(1)
    def upload_batch(self) -> None:
        response = self.client.post(
            '/tasks/batch',
            files=[
                (
                    'files',
                    (
                        'normal1.edf',
                        EDF_BYTES,
                        'application/octet-stream',
                    ),
                ),
                (
                    'files',
                    (
                        'normal2.edf',
                        EDF_BYTES,
                        'application/octet-stream',
                    ),
                ),
            ],
            name='/tasks/batch',
        )

        if response.status_code != 201:
            return

        for task in response.json()['tasks']:
            task_id = task['task_id']
            self.task_ids.append(task_id)
            if len(self.task_ids) > 20:
                self.task_ids.pop(0)
            self.client.get(
                f'/tasks/{task_id}',
                name='/tasks/{id}',
            )

    @task(2)
    def query_task(self) -> None:
        if not self.task_ids:
            return

        task_id = self.task_ids[-1]
        self.client.get(
            f'/tasks/{task_id}',
            name='/tasks/{id}',
        )
