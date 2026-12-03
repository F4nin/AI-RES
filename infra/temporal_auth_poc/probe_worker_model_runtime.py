"""Start the assigned Worker in the protected, DB-free Compose probe."""

import asyncio
import socket
from datetime import timedelta
from pathlib import Path

from ai_res.platform.config import Settings
from ai_res.runtime.assigned_worker import compose_assigned_worker
from temporalio.service import TLSConfig

CONFIG = Path("/model-worker")


async def main() -> None:
    try:
        socket.getaddrinfo("postgres", 5432)
    except socket.gaierror:
        pass
    else:
        raise RuntimeError("The Worker must be isolated from the PostgreSQL network")
    if Path("/run/secrets").exists() and list(Path("/run/secrets").iterdir()):
        raise RuntimeError("The Worker must have no database secret mounts")
    async with asyncio.timeout(90):
        while not (CONFIG / "ready").exists():
            await asyncio.sleep(0.1)
    port = int((CONFIG / "temporal-port").read_text())
    settings = Settings(
        environment="test", temporal_address=f"temporal-workflow:{port}", temporal_namespace="auth-poc",
        platform_api_url="https://platform-api:9444", worker_contract_schema_file=Path("/contracts/worker.schema.json"),
        service_signing_key_file=CONFIG / "worker.signing", service_token_max_ttl_seconds=30,
        platform_request_max_bytes=16384, platform_credential_max_bytes=4096,
    )
    tls = TLSConfig(
        domain="temporal-auth-poc", server_root_ca_cert=(CONFIG / "temporal-ca.pem").read_bytes(),
        client_cert=(CONFIG / "worker.pem").read_bytes(), client_private_key=(CONFIG / "worker.key").read_bytes(),
    )
    async with compose_assigned_worker(
        settings, temporal_tls=tls, platform_ca_file=CONFIG / "platform-ca.pem", gateway=None, enable_model_call=True,
        credential_ttl=timedelta(seconds=30), max_response_bytes=16384, checkpoint_page_size=4, checkpoint_write_wait_seconds=5,
    ) as worker:
        await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
