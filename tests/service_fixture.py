"""Controlled spawned worker used only by protocol regression, never real acceptance."""

import os
import sys
from time import sleep


def controlled_worker(connection, config):
    while True:
        message = connection.recv()
        if message["operation"] == "model_embed":
            os._exit(17)
        sleep(8 if message["payload"].get("targets") == ["embedding"] else 3)
        connection.send(
            dict(ok=True, result={"controlled": True}, diagnostics={"pid": os.getpid()})
        )


if __name__ == "__main__":
    from paco.service_http import run_service
    from paco.service_worker import WorkerConfig

    run_service(
        sys.argv[1],
        port=0,
        ready_file=sys.argv[2],
        worker_target=controlled_worker,
        worker_config=WorkerConfig(timeout_seconds=6),
    )
