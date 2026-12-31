from fastapi_lifespan_manager import LifespanManager

from app.configure.dynamodb import manager as db_manager
# from app.configure.prometheus import manager as prometheus_manager

manager = LifespanManager()

manager.include(db_manager)
# manager.extend(prometheus_manager)
