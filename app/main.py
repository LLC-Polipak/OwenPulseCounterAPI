"""Точка входа и инициализация FastAPI-приложения."""

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import settings
from app.api.handlers.health_check import router as health_check_router
from app.api.handlers.routers_v1 import router as routers_v1
from app.api.handlers.routers_v2 import router as routers_v2
from app.dependencies import verify_api_key
from app.owen_poller.poller import SensorsPoller

logger = logging.getLogger(__name__)

poller = SensorsPoller(settings)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Управлять жизненным циклом приложения и фоновой задачей опроса."""
    app.state.sensor_poller = poller

    poller_task = asyncio.create_task(poller.poll())

    yield

    poller.stop()
    poller_task.cancel()
    try:
        await asyncio.wait_for(poller_task, timeout=2)
    except asyncio.CancelledError:
        logger.info('Poller stopped cleanly')
    except TimeoutError:
        logger.critical('Poller did not stop in time')


application = FastAPI(
    lifespan=lifespan,
)

application.add_middleware(
    CORSMiddleware,
    allow_origins=['*'],
    allow_credentials=True,
    allow_methods=['*'],
    allow_headers=['*'],
)

application.include_router(health_check_router)
application.include_router(
    routers_v1,
    dependencies=[Depends(verify_api_key)],
)
application.include_router(
    routers_v2,
    prefix='/api/v2',
    dependencies=[Depends(verify_api_key)],
)
